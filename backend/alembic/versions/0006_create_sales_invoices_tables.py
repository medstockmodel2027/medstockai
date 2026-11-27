"""Create sales_invoices, sales_invoice_lines, and sales_batch_allocations tables

Revision ID: 0006_sales_invoices
Revises: 0005_purchase_invoices
Create Date: 2026-11-27 18:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "0006_sales_invoices"
down_revision: Union[str, None] = "0005_purchase_invoices"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    if "sales_invoices" not in existing_tables:
        op.create_table(
            "sales_invoices",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("invoice_number", sa.String(length=100), nullable=False),
            sa.Column("canonical_invoice_key", sa.String(length=150), nullable=False),
            sa.Column("invoice_datetime", sa.DateTime(timezone=True), nullable=False),
            sa.Column("customer_reference", sa.String(length=255), nullable=True),
            sa.Column("total_amount", sa.Numeric(precision=12, scale=2), nullable=False),
            sa.Column("tax_amount", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0.00"),
            sa.Column("discount_amount", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0.00"),
            sa.Column("import_source", sa.String(length=100), nullable=False, server_default="CSV_IMPORT"),
            sa.Column("import_status", sa.String(length=30), nullable=False, server_default="COMPLETED"),
            sa.Column("idempotency_key", sa.String(length=128), nullable=False),
            sa.Column("file_checksum", sa.String(length=64), nullable=True),
            sa.Column("source_filename", sa.String(length=255), nullable=True),
            sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("cancellation_reason", sa.Text(), nullable=True),
            sa.Column("reversal_idempotency_key", sa.String(length=128), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.CheckConstraint("total_amount >= 0", name="chk_sales_invoices_total_non_negative"),
            sa.CheckConstraint("tax_amount >= 0", name="chk_sales_invoices_tax_non_negative"),
            sa.CheckConstraint("discount_amount >= 0", name="chk_sales_invoices_discount_non_negative"),
            sa.CheckConstraint("import_status IN ('COMPLETED', 'CANCELLED')", name="chk_sales_invoices_status"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_sales_invoices_id"), "sales_invoices", ["id"], unique=False)
        op.create_index(op.f("ix_sales_invoices_invoice_number"), "sales_invoices", ["invoice_number"], unique=False)
        op.create_index(
            op.f("ix_sales_invoices_canonical_invoice_key"),
            "sales_invoices",
            ["canonical_invoice_key"],
            unique=True,
        )
        op.create_index(op.f("ix_sales_invoices_invoice_datetime"), "sales_invoices", ["invoice_datetime"], unique=False)
        op.create_index(op.f("ix_sales_invoices_import_status"), "sales_invoices", ["import_status"], unique=False)
        op.create_index(op.f("ix_sales_invoices_idempotency_key"), "sales_invoices", ["idempotency_key"], unique=True)
        op.create_index(op.f("ix_sales_invoices_file_checksum"), "sales_invoices", ["file_checksum"], unique=False)
        op.create_index(
            "ix_sales_invoices_reversal_idempotency_key",
            "sales_invoices",
            ["reversal_idempotency_key"],
            unique=True,
        )
        op.create_index(op.f("ix_sales_invoices_created_at"), "sales_invoices", ["created_at"], unique=False)
        op.create_index("ix_sales_invoices_datetime", "sales_invoices", ["invoice_datetime"], unique=False)

    if "sales_invoice_lines" not in existing_tables:
        op.create_table(
            "sales_invoice_lines",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("sales_invoice_id", sa.Integer(), nullable=False),
            sa.Column("line_number", sa.Integer(), nullable=False),
            sa.Column("medicine_id", sa.Integer(), nullable=False),
            sa.Column("quantity_sold", sa.Integer(), nullable=False),
            sa.Column("unit_selling_price", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column("discount", sa.Numeric(precision=10, scale=2), nullable=False, server_default="0.00"),
            sa.Column("gst_percent", sa.Numeric(precision=5, scale=2), nullable=False, server_default="0.00"),
            sa.Column("tax_amount", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0.00"),
            sa.Column("total_line_amount", sa.Numeric(precision=12, scale=2), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.CheckConstraint("quantity_sold > 0", name="chk_sil_quantity_sold_positive"),
            sa.CheckConstraint("unit_selling_price >= 0", name="chk_sil_selling_price_non_negative"),
            sa.CheckConstraint("discount >= 0", name="chk_sil_discount_non_negative"),
            sa.CheckConstraint("gst_percent >= 0 AND gst_percent <= 100", name="chk_sil_gst_percent_range"),
            sa.CheckConstraint("tax_amount >= 0", name="chk_sil_tax_amount_non_negative"),
            sa.CheckConstraint("total_line_amount >= 0", name="chk_sil_total_line_non_negative"),
            sa.ForeignKeyConstraint(["sales_invoice_id"], ["sales_invoices.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["medicine_id"], ["medicines.id"], ondelete="RESTRICT"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_sales_invoice_lines_id"), "sales_invoice_lines", ["id"], unique=False)
        op.create_index(
            op.f("ix_sales_invoice_lines_sales_invoice_id"),
            "sales_invoice_lines",
            ["sales_invoice_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_sales_invoice_lines_medicine_id"),
            "sales_invoice_lines",
            ["medicine_id"],
            unique=False,
        )
        op.create_index(
            "ix_sil_invoice_line",
            "sales_invoice_lines",
            ["sales_invoice_id", "line_number"],
            unique=True,
        )

    if "sales_batch_allocations" not in existing_tables:
        op.create_table(
            "sales_batch_allocations",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("sales_invoice_line_id", sa.Integer(), nullable=False),
            sa.Column("batch_id", sa.Integer(), nullable=False),
            sa.Column("inventory_transaction_id", sa.Integer(), nullable=True),
            sa.Column("quantity_allocated", sa.Integer(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.CheckConstraint("quantity_allocated > 0", name="chk_sba_quantity_allocated_positive"),
            sa.ForeignKeyConstraint(["sales_invoice_line_id"], ["sales_invoice_lines.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["batch_id"], ["batches.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["inventory_transaction_id"], ["inventory_transactions.id"], ondelete="RESTRICT"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_sales_batch_allocations_id"), "sales_batch_allocations", ["id"], unique=False)
        op.create_index(
            op.f("ix_sales_batch_allocations_sales_invoice_line_id"),
            "sales_batch_allocations",
            ["sales_invoice_line_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_sales_batch_allocations_batch_id"),
            "sales_batch_allocations",
            ["batch_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_sales_batch_allocations_inventory_transaction_id"),
            "sales_batch_allocations",
            ["inventory_transaction_id"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    if "sales_batch_allocations" in existing_tables:
        op.drop_table("sales_batch_allocations")
    if "sales_invoice_lines" in existing_tables:
        op.drop_table("sales_invoice_lines")
    if "sales_invoices" in existing_tables:
        op.drop_table("sales_invoices")
