"""Add replenishment planning columns to medicines table

Revision ID: 0007_medicine_planning_fields
Revises: 0006_sales_invoices
Create Date: 2026-11-27 19:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = "0007_medicine_planning_fields"
down_revision: Union[str, None] = "0006_sales_invoices"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_cols = {c["name"] for c in inspector.get_columns("medicines")}

    with op.batch_alter_table("medicines") as batch_op:
        if "max_stock_level" not in existing_cols:
            batch_op.add_column(sa.Column("max_stock_level", sa.Integer(), nullable=True))
        if "pack_size" not in existing_cols:
            batch_op.add_column(
                sa.Column("pack_size", sa.Integer(), nullable=False, server_default="1")
            )
        if "supplier_lead_time_days" not in existing_cols:
            batch_op.add_column(
                sa.Column("supplier_lead_time_days", sa.Integer(), nullable=True)
            )
        if "preferred_supplier" not in existing_cols:
            batch_op.add_column(
                sa.Column("preferred_supplier", sa.String(length=255), nullable=True)
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_cols = {c["name"] for c in inspector.get_columns("medicines")}

    with op.batch_alter_table("medicines") as batch_op:
        if "preferred_supplier" in existing_cols:
            batch_op.drop_column("preferred_supplier")
        if "supplier_lead_time_days" in existing_cols:
            batch_op.drop_column("supplier_lead_time_days")
        if "pack_size" in existing_cols:
            batch_op.drop_column("pack_size")
        if "max_stock_level" in existing_cols:
            batch_op.drop_column("max_stock_level")
