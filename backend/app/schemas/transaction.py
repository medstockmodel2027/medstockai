from datetime import date, datetime
from typing import Any, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.models.inventory_transaction import InventoryTransaction, TransactionType


class TransactionCreate(BaseModel):
    """Payload for recording an append-only stock movement against an existing batch."""

    medicine_id: Optional[int] = Field(
        None,
        gt=0,
        description="Optional medicine ID; when provided, must match the target batch's medicine_id",
    )
    batch_id: int = Field(..., gt=0, description="Target batch ID for the stock movement")
    transaction_type: TransactionType = Field(
        ...,
        description="Movement type: PURCHASE, SALE, ADJUSTMENT, RETURN, or EXPIRY",
    )
    quantity: int = Field(
        ...,
        description=(
            "Stock movement quantity. Must be strictly positive (> 0) for PURCHASE, SALE, "
            "RETURN, and EXPIRY; signed non-zero (+N or -N) for ADJUSTMENT."
        ),
    )
    reference_type: Optional[str] = Field(
        None,
        max_length=50,
        description="Source document type (e.g., PURCHASE_BILL, POS_INVOICE, AUDIT, RETURN_NOTE)",
    )
    reference_id: Optional[str] = Field(
        None,
        max_length=100,
        description="External or internal reference identifier (e.g., invoice or audit ID)",
    )
    notes: Optional[str] = Field(
        None,
        max_length=1000,
        description="Optional operational remarks or audit explanation",
    )
    idempotency_key: Optional[str] = Field(
        None,
        max_length=128,
        description="Optional unique client key to prevent duplicate transaction submissions",
    )

    @field_validator("transaction_type", mode="before")
    @classmethod
    def normalize_transaction_type(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.strip().upper()
        return v

    @field_validator("reference_type", "reference_id", "notes", mode="before")
    @classmethod
    def clean_optional_strings(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        stripped = str(v).strip()
        return stripped if stripped else None

    @field_validator("idempotency_key", mode="before")
    @classmethod
    def validate_idempotency_key(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        stripped = str(v).strip()
        if not stripped:
            raise ValueError("idempotency_key cannot be empty or blank when provided.")
        return stripped

    @model_validator(mode="after")
    def validate_quantity_for_type(self) -> "TransactionCreate":
        if self.quantity == 0:
            raise ValueError("Quantity cannot be zero.")
        if self.transaction_type != TransactionType.ADJUSTMENT and self.quantity < 0:
            raise ValueError(
                f"Quantity must be positive for {self.transaction_type.value} transactions. "
                "Use ADJUSTMENT for signed stock corrections."
            )
        return self


class TransactionResponse(BaseModel):
    """Read schema for an immutable InventoryTransaction ledger entry."""

    id: int
    medicine_id: int
    medicine_name: Optional[str] = None
    brand_name: Optional[str] = None
    batch_id: int
    batch_number: Optional[str] = None
    transaction_type: TransactionType
    quantity: int
    stock_delta: int
    stock_before: int
    stock_after: int
    reference_type: Optional[str] = None
    reference_id: Optional[str] = None
    notes: Optional[str] = None
    idempotency_key: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_orm_transaction(cls, tx: InventoryTransaction) -> "TransactionResponse":
        med = getattr(tx, "medicine", None)
        batch = getattr(tx, "batch", None)
        return cls(
            id=tx.id,
            medicine_id=tx.medicine_id,
            medicine_name=med.medicine_name if med else None,
            brand_name=med.brand_name if med else None,
            batch_id=tx.batch_id,
            batch_number=batch.batch_number if batch else None,
            transaction_type=TransactionType(tx.transaction_type),
            quantity=tx.quantity,
            stock_delta=tx.stock_after - tx.stock_before,
            stock_before=tx.stock_before,
            stock_after=tx.stock_after,
            reference_type=tx.reference_type,
            reference_id=tx.reference_id,
            notes=tx.notes,
            idempotency_key=tx.idempotency_key,
            created_at=tx.created_at,
        )


class TransactionListResponse(BaseModel):
    """Paginated list envelope for InventoryTransaction ledger entries."""

    items: List[TransactionResponse]
    total: int
    skip: int
    limit: int


class BatchStockSummary(BaseModel):
    """Per-batch current stock breakdown included in medicine stock views."""

    batch_id: int
    batch_number: str
    expiry_date: date
    days_until_expiry: int
    is_expired: bool
    expiry_status: str
    quantity_received: int
    current_stock: int
    storage_location: Optional[str] = None


class BatchStockResponse(BaseModel):
    """Current stock snapshot for a single batch."""

    batch_id: int
    medicine_id: int
    medicine_name: Optional[str] = None
    brand_name: Optional[str] = None
    unit: Optional[str] = None
    batch_number: str
    expiry_date: date
    days_until_expiry: int
    is_expired: bool
    expiry_status: str
    quantity_received: int
    current_stock: int
    last_transaction_at: Optional[datetime] = None


class MedicineStockResponse(BaseModel):
    """Aggregated current stock snapshot across all batches of a medicine."""

    medicine_id: int
    medicine_name: str
    brand_name: Optional[str] = None
    unit: str
    reorder_level: int
    is_active: bool
    total_stock: int
    available_stock: int
    expired_stock: int
    is_low_stock: bool
    batch_count: int
    batches: List[BatchStockSummary]
