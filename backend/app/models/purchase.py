from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING, List, Optional
from sqlalchemy import (
    CheckConstraint,
    Date,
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
    from app.models.medicine import Medicine


class ImportStatus(str, Enum):
    """Lifecycle status of a purchase invoice import."""

    PENDING = "PENDING"
    IMPORTED = "IMPORTED"
    FAILED = "FAILED"


class PurchaseInvoice(Base):
    """
    SQLAlchemy model representing an imported distributor purchase invoice header.
    Enforces duplicate protection via canonical_invoice_key (supplier + invoice number),
    idempotency_key, and optional CSV file_checksum.
    """

    __tablename__ = "purchase_invoices"

    __table_args__ = (
        CheckConstraint(
            "total_invoice_amount >= 0",
            name="chk_purchase_invoices_total_non_negative",
        ),
        CheckConstraint(
            "import_status IN ('PENDING', 'IMPORTED', 'FAILED')",
            name="chk_purchase_invoices_status",
        ),
        Index("ix_purchase_invoices_supplier_date", "supplier_name", "invoice_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, index=True)
    supplier_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    supplier_invoice_number: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    canonical_invoice_key: Mapped[str] = mapped_column(
        String(360),
        nullable=False,
        unique=True,
        index=True,
    )
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    import_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=ImportStatus.IMPORTED.value,
    )
    total_invoice_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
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
        unique=True,
        index=True,
    )
    source_filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    lines: Mapped[List["PurchaseInvoiceLine"]] = relationship(
        "PurchaseInvoiceLine",
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="PurchaseInvoiceLine.line_number.asc()",
    )

    @staticmethod
    def compute_canonical_invoice_key(supplier_name: str, invoice_number: str) -> str:
        clean_supplier = (supplier_name or "").strip().lower()
        clean_invoice = (invoice_number or "").strip().lower()
        return f"{clean_supplier}||{clean_invoice}"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if not getattr(self, "canonical_invoice_key", None):
            self.canonical_invoice_key = self.compute_canonical_invoice_key(
                self.supplier_name,
                self.supplier_invoice_number,
            )

    def __repr__(self) -> str:
        return (
            f"<PurchaseInvoice(id={self.id}, supplier='{self.supplier_name}', "
            f"invoice_no='{self.supplier_invoice_number}', total={self.total_invoice_amount})>"
        )


@event.listens_for(PurchaseInvoice, "before_insert")
def set_canonical_invoice_key_before_insert(mapper, connection, target: PurchaseInvoice) -> None:
    target.canonical_invoice_key = PurchaseInvoice.compute_canonical_invoice_key(
        target.supplier_name,
        target.supplier_invoice_number,
    )


class PurchaseInvoiceLine(Base):
    """
    SQLAlchemy model representing an individual line item within an imported purchase invoice.
    Monetary fields use Decimal/Numeric precision to avoid floating-point drift.
    """

    __tablename__ = "purchase_invoice_lines"

    __table_args__ = (
        CheckConstraint("quantity_purchased > 0", name="chk_pil_quantity_purchased_positive"),
        CheckConstraint("free_quantity >= 0", name="chk_pil_free_quantity_non_negative"),
        CheckConstraint("purchase_price >= 0", name="chk_pil_purchase_price_non_negative"),
        CheckConstraint("mrp >= 0", name="chk_pil_mrp_non_negative"),
        CheckConstraint("gst_percent >= 0 AND gst_percent <= 100", name="chk_pil_gst_percent_range"),
        CheckConstraint("line_amount >= 0", name="chk_pil_line_amount_non_negative"),
        Index("ix_pil_invoice_line", "purchase_invoice_id", "line_number", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, index=True)
    purchase_invoice_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("purchase_invoices.id", ondelete="CASCADE"),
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
    batch_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    batch_number: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    quantity_purchased: Mapped[int] = mapped_column(Integer, nullable=False)
    free_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    mrp: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    gst_percent: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=Decimal("0.00"),
    )
    line_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    invoice: Mapped["PurchaseInvoice"] = relationship("PurchaseInvoice", back_populates="lines")
    medicine: Mapped["Medicine"] = relationship("Medicine")
    batch: Mapped[Optional["Batch"]] = relationship("Batch")

    def __repr__(self) -> str:
        return (
            f"<PurchaseInvoiceLine(id={self.id}, invoice_id={self.purchase_invoice_id}, "
            f"line={self.line_number}, medicine_id={self.medicine_id}, batch='{self.batch_number}')>"
        )
