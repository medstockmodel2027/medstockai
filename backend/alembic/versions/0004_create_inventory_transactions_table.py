"""Create inventory_transactions ledger table and seed legacy batch baselines

Revision ID: 0004_inventory_transactions
Revises: 0003_create_batches
Create Date: 2026-11-27 17:50:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "0004_inventory_transactions"
down_revision: Union[str, None] = "0003_create_batches"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    if "inventory_transactions" not in existing_tables:
        op.create_table(
            "inventory_transactions",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("medicine_id", sa.Integer(), nullable=False),
            sa.Column("batch_id", sa.Integer(), nullable=False),
            sa.Column("transaction_type", sa.String(length=20), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("stock_before", sa.Integer(), nullable=False),
            sa.Column("stock_after", sa.Integer(), nullable=False),
            sa.Column("reference_type", sa.String(length=50), nullable=True),
            sa.Column("reference_id", sa.String(length=100), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("idempotency_key", sa.String(length=128), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.CheckConstraint(
                "transaction_type IN ('PURCHASE', 'SALE', 'ADJUSTMENT', 'RETURN', 'EXPIRY')",
                name="chk_inv_tx_type",
            ),
            sa.CheckConstraint("quantity != 0", name="chk_inv_tx_quantity_nonzero"),
            sa.CheckConstraint(
                "transaction_type = 'ADJUSTMENT' OR quantity > 0",
                name="chk_inv_tx_non_adj_positive",
            ),
            sa.CheckConstraint(
                "stock_before >= 0",
                name="chk_inv_tx_stock_before_non_negative",
            ),
            sa.CheckConstraint(
                "stock_after >= 0",
                name="chk_inv_tx_stock_after_non_negative",
            ),
            sa.ForeignKeyConstraint(["medicine_id"], ["medicines.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["batch_id"], ["batches.id"], ondelete="RESTRICT"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_inventory_transactions_id"), "inventory_transactions", ["id"], unique=False)
        op.create_index(
            op.f("ix_inventory_transactions_medicine_id"),
            "inventory_transactions",
            ["medicine_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_inventory_transactions_batch_id"),
            "inventory_transactions",
            ["batch_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_inventory_transactions_transaction_type"),
            "inventory_transactions",
            ["transaction_type"],
            unique=False,
        )
        op.create_index(
            op.f("ix_inventory_transactions_reference_type"),
            "inventory_transactions",
            ["reference_type"],
            unique=False,
        )
        op.create_index(
            op.f("ix_inventory_transactions_reference_id"),
            "inventory_transactions",
            ["reference_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_inventory_transactions_idempotency_key"),
            "inventory_transactions",
            ["idempotency_key"],
            unique=True,
        )
        op.create_index(
            op.f("ix_inventory_transactions_created_at"),
            "inventory_transactions",
            ["created_at"],
            unique=False,
        )
        op.create_index(
            "ix_inv_tx_medicine_created",
            "inventory_transactions",
            ["medicine_id", "created_at"],
            unique=False,
        )
        op.create_index(
            "ix_inv_tx_batch_created",
            "inventory_transactions",
            ["batch_id", "created_at"],
            unique=False,
        )

    # Preserve pre-existing batches without duplicating or mutating current_stock.
    # Seed a single idempotent baseline ledger entry for existing batches with current_stock > 0.
    if "batches" in existing_tables:
        existing_batches = bind.execute(
            sa.text(
                "SELECT id, medicine_id, batch_number, current_stock "
                "FROM batches WHERE current_stock > 0 ORDER BY id ASC"
            )
        ).fetchall()

        for row in existing_batches:
            batch_id, medicine_id, batch_number, current_stock = row[0], row[1], row[2], row[3]
            idem_key = f"batch-opening-{batch_id}"
            already_seeded = bind.execute(
                sa.text(
                    "SELECT id FROM inventory_transactions "
                    "WHERE idempotency_key = :idem_key OR batch_id = :batch_id LIMIT 1"
                ),
                {"idem_key": idem_key, "batch_id": batch_id},
            ).first()
            if not already_seeded:
                bind.execute(
                    sa.text(
                        "INSERT INTO inventory_transactions "
                        "(medicine_id, batch_id, transaction_type, quantity, stock_before, "
                        "stock_after, reference_type, reference_id, notes, idempotency_key) "
                        "VALUES (:medicine_id, :batch_id, :tx_type, :qty, :stock_before, "
                        ":stock_after, :ref_type, :ref_id, :notes, :idem_key)"
                    ),
                    {
                        "medicine_id": medicine_id,
                        "batch_id": batch_id,
                        "tx_type": "PURCHASE",
                        "qty": current_stock,
                        "stock_before": 0,
                        "stock_after": current_stock,
                        "ref_type": "LEGACY_BATCH_BASELINE",
                        "ref_id": str(batch_id),
                        "notes": f"Baseline opening stock preserved for pre-ledger batch '{batch_number}'",
                        "idem_key": idem_key,
                    },
                )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "inventory_transactions" in inspector.get_table_names():
        op.drop_table("inventory_transactions")
