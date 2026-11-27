from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING, List, Optional
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    event,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base

if TYPE_CHECKING:
    from app.models.batch import Batch
    from app.models.inventory_transaction import InventoryTransaction
    from app.models.medicine import Medicine


class SalesImportStatus(str, Enum):
    """Lifecycle status of an imported POS sales invoice."""

    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class SalesInvoice(Base):
    """
    SQLAlchemy model representing an imported retail POS / billing sales invoice.
    Preserves full audit history including cancellation and compensating reversal state.
    """

    __tablename__ = "sales_invoices"

    __table_args__ = (
        CheckConstraint("total_amount >= 0", name="chk_sales_invoices_total_non_negative"),
        CheckConstraint("tax_amount >= 0", name="chk_sales_invoices_tax_non_negative"),
        CheckConstraint("discount_amount >= 0", name="chk_sales_invoices_discount_non_negative"),
        CheckConstraint(
            "import_status IN ('COMPLETED', 'CANCELLED')",
            name="chk_sales_invoices_status",
        ),
        Index("ix_sales_invoices_datetime", "invoice_datetime"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, index=True)
    invoice_number: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    canonical_invoice_key: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        unique=True,
        index=True,
    )
    invoice_datetime: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    customer_reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
    )

    import_source: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        default="CSV_IMPORT",
    )
    import_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=SalesImportStatus.COMPLETED.value,
        index=True,
    )

    idempotency_key: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        unique=True,
        index=True,
    )
    file_checksum: Mapped[Optional[str]] = mapped_column(
        String(64),
        nullable=True,
        index=True,
    )
    source_filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    cancelled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    cancellation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reversal_idempotency_key: Mapped[Optional[str]] = mapped_column(
        String(128),
        nullable=True,
        unique=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    lines: Mapped[List["SalesInvoiceLine"]] = relationship(
        "SalesInvoiceLine",
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="SalesInvoiceLine.line_number.asc()",
    )

    @staticmethod
    def compute_canonical_invoice_key(invoice_number: str) -> str:
        return (invoice_number or "").strip().lower()

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if not getattr(self, "canonical_invoice_key", None):
            self.canonical_invoice_key = self.compute_canonical_invoice_key(self.invoice_number)

    def __repr__(self) -> str:
        return (
            f"<SalesInvoice(id={self.id}, invoice_number='{self.invoice_number}', "
            f"status='{self.import_status}', total={self.total_amount})>"
        )


@event.listens_for(SalesInvoice, "before_insert")
def set_sales_canonical_key_before_insert(mapper, connection, target: SalesInvoice) -> None:
    target.canonical_invoice_key = SalesInvoice.compute_canonical_invoice_key(target.invoice_number)


class SalesInvoiceLine(Base):
    """
    SQLAlchemy model representing a billed medicine line on a SalesInvoice.
    Fulfillment across one or more FEFO batches is recorded in SalesBatchAllocation.
    """

    __tablename__ = "sales_invoice_lines"

    __table_args__ = (
        CheckConstraint("quantity_sold > 0", name="chk_sil_quantity_sold_positive"),
        CheckConstraint("unit_selling_price >= 0", name="chk_sil_selling_price_non_negative"),
        CheckConstraint("discount >= 0", name="chk_sil_discount_non_negative"),
        CheckConstraint("gst_percent >= 0 AND gst_percent <= 100", name="chk_sil_gst_percent_range"),
        CheckConstraint("tax_amount >= 0", name="chk_sil_tax_amount_non_negative"),
        CheckConstraint("total_line_amount >= 0", name="chk_sil_total_line_non_negative"),
        Index("ix_sil_invoice_line", "sales_invoice_id", "line_number", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, index=True)
    sales_invoice_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sales_invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    medicine_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("medicines.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    quantity_sold: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_selling_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    discount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00"),
    )
    gst_percent: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=Decimal("0.00"),
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
    )
    total_line_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    invoice: Mapped["SalesInvoice"] = relationship("SalesInvoice", back_populates="lines")
    medicine: Mapped["Medicine"] = relationship("Medicine")
    batch_allocations: Mapped[List["SalesBatchAllocation"]] = relationship(
        "SalesBatchAllocation",
        back_populates="line",
        cascade="all, delete-orphan",
        order_by="SalesBatchAllocation.id.asc()",
    )


class SalesBatchAllocation(Base):
    """
    Records the exact FEFO batch(es) and ledger transaction(s) that fulfilled a SalesInvoiceLine.
    """

    __tablename__ = "sales_batch_allocations"

    __table_args__ = (
        CheckConstraint("quantity_allocated > 0", name="chk_sba_quantity_allocated_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, index=True)
    sales_invoice_line_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sales_invoice_lines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    batch_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    inventory_transaction_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("inventory_transactions.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    quantity_allocated: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    line: Mapped["SalesInvoiceLine"] = relationship("SalesInvoiceLine", back_populates="batch_allocations")
    batch: Mapped["Batch"] = relationship("Batch")
    inventory_transaction: Mapped[Optional["InventoryTransaction"]] = relationship(
        "InventoryTransaction"
    )
