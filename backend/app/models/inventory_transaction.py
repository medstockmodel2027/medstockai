from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Optional
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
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


class TransactionType(str, Enum):
    """
    Supported inventory ledger movement types:
    - PURCHASE: Incoming supplier stock (+quantity, strictly > 0)
    - SALE: Dispensed / retail sale stock out (-quantity, strictly > 0)
    - RETURN: Customer return / restock into batch (+quantity, strictly > 0)
    - EXPIRY: Expired or damaged stock write-off (-quantity, strictly > 0)
    - ADJUSTMENT: Signed physical audit reconciliation (+N or -N, non-zero)
    """

    PURCHASE = "PURCHASE"
    SALE = "SALE"
    ADJUSTMENT = "ADJUSTMENT"
    RETURN = "RETURN"
    EXPIRY = "EXPIRY"


class InventoryTransaction(Base):
    """
    Append-only immutable stock movement ledger entry.
    Every stock change on a Batch must produce exactly one InventoryTransaction
    recording stock_before, stock_after, and optional idempotency_key.
    """

    __tablename__ = "inventory_transactions"

    __table_args__ = (
        CheckConstraint(
            "transaction_type IN ('PURCHASE', 'SALE', 'ADJUSTMENT', 'RETURN', 'EXPIRY')",
            name="chk_inv_tx_type",
        ),
        CheckConstraint("quantity != 0", name="chk_inv_tx_quantity_nonzero"),
        CheckConstraint(
            "transaction_type = 'ADJUSTMENT' OR quantity > 0",
            name="chk_inv_tx_non_adj_positive",
        ),
        CheckConstraint("stock_before >= 0", name="chk_inv_tx_stock_before_non_negative"),
        CheckConstraint("stock_after >= 0", name="chk_inv_tx_stock_after_non_negative"),
        Index("ix_inv_tx_medicine_created", "medicine_id", "created_at"),
        Index("ix_inv_tx_batch_created", "batch_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, index=True)

    medicine_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("medicines.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    batch_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    transaction_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    stock_before: Mapped[int] = mapped_column(Integer, nullable=False)
    stock_after: Mapped[int] = mapped_column(Integer, nullable=False)

    reference_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    reference_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    idempotency_key: Mapped[Optional[str]] = mapped_column(
        String(128),
        nullable=True,
        unique=True,
        index=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    medicine: Mapped["Medicine"] = relationship("Medicine", back_populates="transactions")
    batch: Mapped["Batch"] = relationship("Batch", back_populates="transactions")

    @staticmethod
    def compute_stock_delta(transaction_type: "TransactionType | str", quantity: int) -> int:
        """
        Compute the signed stock delta applied to batch.current_stock:
        - PURCHASE, RETURN: +quantity
        - SALE, EXPIRY: -quantity
        - ADJUSTMENT: signed quantity as-is
        """
        tx_type = (
            transaction_type.value
            if isinstance(transaction_type, TransactionType)
            else str(transaction_type).upper()
        )
        if tx_type in (TransactionType.PURCHASE.value, TransactionType.RETURN.value):
            if quantity <= 0:
                raise ValueError(f"Quantity must be positive for {tx_type} transactions.")
            return quantity
        if tx_type in (TransactionType.SALE.value, TransactionType.EXPIRY.value):
            if quantity <= 0:
                raise ValueError(f"Quantity must be positive for {tx_type} transactions.")
            return -quantity
        if tx_type == TransactionType.ADJUSTMENT.value:
            if quantity == 0:
                raise ValueError("Quantity cannot be zero for ADJUSTMENT transactions.")
            return quantity
        raise ValueError(f"Unsupported transaction_type: {transaction_type}")

    def __repr__(self) -> str:
        return (
            f"<InventoryTransaction(id={self.id}, batch_id={self.batch_id}, "
            f"type='{self.transaction_type}', qty={self.quantity}, "
            f"before={self.stock_before}, after={self.stock_after})>"
        )


@event.listens_for(InventoryTransaction, "before_update")
def prevent_ledger_update(mapper, connection, target: InventoryTransaction) -> None:
    """Enforce append-only ledger immutability at the ORM level."""
    raise ValueError("InventoryTransaction records are append-only and cannot be modified.")


@event.listens_for(InventoryTransaction, "before_delete")
def prevent_ledger_delete(mapper, connection, target: InventoryTransaction) -> None:
    """Enforce append-only ledger immutability at the ORM level."""
    raise ValueError("InventoryTransaction records are append-only and cannot be deleted.")
