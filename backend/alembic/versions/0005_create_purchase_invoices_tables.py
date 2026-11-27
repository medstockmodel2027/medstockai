"""Create purchase_invoices and purchase_invoice_lines tables

Revision ID: 0005_purchase_invoices
Revises: 0004_inventory_transactions
Create Date: 2026-11-27 18:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "0005_purchase_invoices"
down_revision: Union[str, None] = "0004_inventory_transactions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    if "purchase_invoices" not in existing_tables:
        op.create_table(
            "purchase_invoices",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("supplier_name", sa.String(length=255), nullable=False),
            sa.Column("supplier_invoice_number", sa.String(length=100), nullable=False),
            sa.Column("canonical_invoice_key", sa.String(length=360), nullable=False),
            sa.Column("invoice_date", sa.Date(), nullable=False),
            sa.Column("import_status", sa.String(length=30), nullable=False, server_default="IMPORTED"),
            sa.Column("total_invoice_amount", sa.Numeric(precision=12, scale=2), nullable=False),
            sa.Column("idempotency_key", sa.String(length=128), nullable=False),
            sa.Column("file_checksum", sa.String(length=64), nullable=True),
            sa.Column("source_filename", sa.String(length=255), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.CheckConstraint(
                "total_invoice_amount >= 0",
                name="chk_purchase_invoices_total_non_negative",
            ),
            sa.CheckConstraint(
                "import_status IN ('PENDING', 'IMPORTED', 'FAILED')",
                name="chk_purchase_invoices_status",
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_purchase_invoices_id"), "purchase_invoices", ["id"], unique=False)
        op.create_index(
            op.f("ix_purchase_invoices_supplier_name"),
            "purchase_invoices",
            ["supplier_name"],
            unique=False,
        )
        op.create_index(
            op.f("ix_purchase_invoices_supplier_invoice_number"),
            "purchase_invoices",
            ["supplier_invoice_number"],
            unique=False,
        )
        op.create_index(
            op.f("ix_purchase_invoices_canonical_invoice_key"),
            "purchase_invoices",
            ["canonical_invoice_key"],
            unique=True,
        )
        op.create_index(
            op.f("ix_purchase_invoices_invoice_date"),
            "purchase_invoices",
            ["invoice_date"],
            unique=False,
        )
        op.create_index(
            op.f("ix_purchase_invoices_idempotency_key"),
            "purchase_invoices",
            ["idempotency_key"],
            unique=True,
        )
        op.create_index(
            op.f("ix_purchase_invoices_file_checksum"),
            "purchase_invoices",
            ["file_checksum"],
            unique=True,
        )
        op.create_index(
            op.f("ix_purchase_invoices_created_at"),
            "purchase_invoices",
            ["created_at"],
            unique=False,
        )
        op.create_index(
            "ix_purchase_invoices_supplier_date",
            "purchase_invoices",
            ["supplier_name", "invoice_date"],
            unique=False,
        )

    if "purchase_invoice_lines" not in existing_tables:
        op.create_table(
            "purchase_invoice_lines",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("purchase_invoice_id", sa.Integer(), nullable=False),
            sa.Column("line_number", sa.Integer(), nullable=False),
            sa.Column("medicine_id", sa.Integer(), nullable=False),
            sa.Column("batch_id", sa.Integer(), nullable=True),
            sa.Column("batch_number", sa.String(length=100), nullable=False),
            sa.Column("expiry_date", sa.Date(), nullable=False),
            sa.Column("quantity_purchased", sa.Integer(), nullable=False),
            sa.Column("free_quantity", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("purchase_price", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column("mrp", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column("gst_percent", sa.Numeric(precision=5, scale=2), nullable=False, server_default="0.00"),
            sa.Column("line_amount", sa.Numeric(precision=12, scale=2), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.CheckConstraint("quantity_purchased > 0", name="chk_pil_quantity_purchased_positive"),
            sa.CheckConstraint("free_quantity >= 0", name="chk_pil_free_quantity_non_negative"),
            sa.CheckConstraint("purchase_price >= 0", name="chk_pil_purchase_price_non_negative"),
            sa.CheckConstraint("mrp >= 0", name="chk_pil_mrp_non_negative"),
            sa.CheckConstraint(
                "gst_percent >= 0 AND gst_percent <= 100",
                name="chk_pil_gst_percent_range",
            ),
            sa.CheckConstraint("line_amount >= 0", name="chk_pil_line_amount_non_negative"),
            sa.ForeignKeyConstraint(["purchase_invoice_id"], ["purchase_invoices.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["medicine_id"], ["medicines.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["batch_id"], ["batches.id"], ondelete="RESTRICT"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_purchase_invoice_lines_id"),
            "purchase_invoice_lines",
            ["id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_purchase_invoice_lines_purchase_invoice_id"),
            "purchase_invoice_lines",
            ["purchase_invoice_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_purchase_invoice_lines_medicine_id"),
            "purchase_invoice_lines",
            ["medicine_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_purchase_invoice_lines_batch_id"),
            "purchase_invoice_lines",
            ["batch_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_purchase_invoice_lines_batch_number"),
            "purchase_invoice_lines",
            ["batch_number"],
            unique=False,
        )
        op.create_index(
            "ix_pil_invoice_line",
            "purchase_invoice_lines",
            ["purchase_invoice_id", "line_number"],
            unique=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    if "purchase_invoice_lines" in existing_tables:
        op.drop_table("purchase_invoice_lines")
    if "purchase_invoices" in existing_tables:
        op.drop_table("purchase_invoices")
