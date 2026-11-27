from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.schemas.transaction import TransactionResponse


def _quantize_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class SalesImportLineInput(BaseModel):
    """Validated sales line item submitted for confirmation."""

    line_number: Optional[int] = Field(None, ge=1)
    medicine_id: Optional[int] = Field(None, gt=0)
    medicine_name: Optional[str] = Field(None, max_length=255)
    brand_name: Optional[str] = Field(None, max_length=255)
    quantity: int = Field(..., gt=0, description="Quantity sold (strictly > 0)")
    selling_price: Decimal = Field(..., ge=Decimal("0.00"))
    discount: Decimal = Field(Decimal("0.00"), ge=Decimal("0.00"))
    gst_percent: Decimal = Field(Decimal("0.00"), ge=Decimal("0.00"), le=Decimal("100.00"))

    @field_validator("medicine_name", "brand_name", mode="before")
    @classmethod
    def clean_optional_strings(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        stripped = str(v).strip()
        return stripped if stripped else None

    @field_validator("selling_price", "discount", "gst_percent", mode="after")
    @classmethod
    def normalize_decimals(cls, v: Decimal) -> Decimal:
        return _quantize_money(v)

    @model_validator(mode="after")
    def validate_line_constraints(self) -> "SalesImportLineInput":
        if self.medicine_id is None and not self.medicine_name:
            raise ValueError("Either medicine_id or medicine_name must be provided for each line.")
        gross = Decimal(self.quantity) * self.selling_price
        if self.discount > gross:
            raise ValueError(
                f"Line discount ({self.discount}) cannot exceed gross amount ({gross})."
            )
        return self


class SalesImportInvoiceInput(BaseModel):
    """Single sales invoice payload submitted for atomic confirmation."""

    invoice_number: str = Field(..., min_length=1, max_length=100)
    invoice_datetime: datetime
    customer_reference: Optional[str] = Field(None, max_length=255)
    import_source: str = Field("CSV_IMPORT", min_length=1, max_length=100)
    status: str = Field("COMPLETED", max_length=30)
    idempotency_key: Optional[str] = Field(None, max_length=128)
    file_checksum: Optional[str] = Field(None, max_length=64)
    source_filename: Optional[str] = Field(None, max_length=255)
    lines: List[SalesImportLineInput] = Field(..., min_length=1)

    @field_validator("invoice_number", "import_source", mode="before")
    @classmethod
    def validate_required_strings(cls, v: Any) -> str:
        if v is None or not str(v).strip():
            raise ValueError("Field cannot be empty or blank.")
        return str(v).strip()

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, v: Any) -> str:
        if v is None or not str(v).strip():
            return "COMPLETED"
        return str(v).strip().upper()

    @field_validator(
        "customer_reference",
        "idempotency_key",
        "file_checksum",
        "source_filename",
        mode="before",
    )
    @classmethod
    def clean_optional_strings(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        stripped = str(v).strip()
        return stripped if stripped else None


class SalesImportConfirmRequest(BaseModel):
    """Payload to confirm one or more reviewed sales invoices."""

    invoices: List[SalesImportInvoiceInput] = Field(..., min_length=1)
    idempotency_key: Optional[str] = Field(None, max_length=128)
    continue_on_error: bool = Field(
        False,
        description="When true, valid invoices in a multi-invoice batch still commit if another invoice fails.",
    )

    @field_validator("idempotency_key", mode="before")
    @classmethod
    def clean_idem(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        stripped = str(v).strip()
        return stripped if stripped else None


class SalesFefoAllocationPreview(BaseModel):
    """Proposed FEFO batch deduction shown during Stage A preview."""

    batch_id: int
    batch_number: str
    expiry_date: date
    quantity_allocated: int


class SalesImportRowPreview(BaseModel):
    """Per-row preview validation result."""

    row_number: int
    invoice_number: Optional[str] = None
    invoice_datetime: Optional[datetime] = None
    medicine_name: Optional[str] = None
    brand_name: Optional[str] = None
    matched_medicine_id: Optional[int] = None
    matched_medicine_name: Optional[str] = None
    matched_brand_name: Optional[str] = None
    match_status: str
    quantity: Optional[int] = None
    selling_price: Optional[Decimal] = None
    discount: Decimal = Decimal("0.00")
    gst_percent: Decimal = Decimal("0.00")
    tax_amount: Optional[Decimal] = None
    total_line_amount: Optional[Decimal] = None
    available_non_expired_stock: Optional[int] = None
    expired_stock: Optional[int] = None
    proposed_allocations: List[SalesFefoAllocationPreview] = Field(default_factory=list)
    is_cancelled_bill: bool = False
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class SalesInvoicePreviewGroup(BaseModel):
    """Invoice-level summary inside Stage A preview."""

    invoice_number: str
    invoice_datetime: Optional[datetime] = None
    customer_reference: Optional[str] = None
    import_source: str = "CSV_IMPORT"
    is_cancelled_bill: bool = False
    is_duplicate_invoice: bool = False
    can_import: bool
    line_count: int
    total_amount: Decimal
    tax_amount: Decimal
    discount_amount: Decimal
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class SalesUnmatchedMedicineItem(BaseModel):
    """Unmatched medicine detected in uploaded sales CSV."""

    row_number: int
    invoice_number: Optional[str] = None
    medicine_name: str
    brand_name: Optional[str] = None
    reason: str


class SalesImportPreviewResponse(BaseModel):
    """Stage A non-mutating sales CSV preview response."""

    can_import: bool
    source_filename: Optional[str] = None
    file_checksum: str
    is_previously_imported_file: bool = False
    total_rows: int
    valid_rows: int
    error_rows: int
    total_invoices: int
    importable_invoices: int
    cancelled_invoices: List[str] = Field(default_factory=list)
    duplicate_invoices: List[str] = Field(default_factory=list)
    total_quantity: int
    total_amount: Decimal
    total_tax_amount: Decimal
    total_discount_amount: Decimal
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    unmatched_medicines: List[SalesUnmatchedMedicineItem] = Field(default_factory=list)
    invoices: List[SalesInvoicePreviewGroup] = Field(default_factory=list)
    rows: List[SalesImportRowPreview] = Field(default_factory=list)
    confirm_payload: Optional[SalesImportConfirmRequest] = None


class SalesBatchAllocationResponse(BaseModel):
    """Read schema for batch fulfillment details on a sales line."""

    id: int
    batch_id: int
    batch_number: Optional[str] = None
    expiry_date: Optional[date] = None
    quantity_allocated: int
    inventory_transaction_id: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_orm_alloc(cls, alloc: Any) -> "SalesBatchAllocationResponse":
        batch = getattr(alloc, "batch", None)
        return cls(
            id=alloc.id,
            batch_id=alloc.batch_id,
            batch_number=batch.batch_number if batch else None,
            expiry_date=batch.expiry_date if batch else None,
            quantity_allocated=alloc.quantity_allocated,
            inventory_transaction_id=alloc.inventory_transaction_id,
        )


class SalesInvoiceLineResponse(BaseModel):
    """Read schema for an imported SalesInvoiceLine with batch allocations."""

    id: int
    line_number: int
    medicine_id: int
    medicine_name: Optional[str] = None
    brand_name: Optional[str] = None
    quantity_sold: int
    unit_selling_price: Decimal
    discount: Decimal
    gst_percent: Decimal
    tax_amount: Decimal
    total_line_amount: Decimal
    batch_allocations: List[SalesBatchAllocationResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_orm_line(cls, line: Any) -> "SalesInvoiceLineResponse":
        med = getattr(line, "medicine", None)
        return cls(
            id=line.id,
            line_number=line.line_number,
            medicine_id=line.medicine_id,
            medicine_name=med.medicine_name if med else None,
            brand_name=med.brand_name if med else None,
            quantity_sold=line.quantity_sold,
            unit_selling_price=line.unit_selling_price,
            discount=line.discount,
            gst_percent=line.gst_percent,
            tax_amount=line.tax_amount,
            total_line_amount=line.total_line_amount,
            batch_allocations=[
                SalesBatchAllocationResponse.from_orm_alloc(a)
                for a in line.batch_allocations
            ],
        )


class SalesInvoiceResponse(BaseModel):
    """Read schema for a SalesInvoice including line items and audit state."""

    id: int
    invoice_number: str
    invoice_datetime: datetime
    customer_reference: Optional[str] = None
    total_amount: Decimal
    tax_amount: Decimal
    discount_amount: Decimal
    import_source: str
    import_status: str
    idempotency_key: str
    file_checksum: Optional[str] = None
    source_filename: Optional[str] = None
    cancelled_at: Optional[datetime] = None
    cancellation_reason: Optional[str] = None
    created_at: datetime
    lines: List[SalesInvoiceLineResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_orm_invoice(cls, inv: Any) -> "SalesInvoiceResponse":
        return cls(
            id=inv.id,
            invoice_number=inv.invoice_number,
            invoice_datetime=inv.invoice_datetime,
            customer_reference=inv.customer_reference,
            total_amount=inv.total_amount,
            tax_amount=inv.tax_amount,
            discount_amount=inv.discount_amount,
            import_source=inv.import_source,
            import_status=inv.import_status,
            idempotency_key=inv.idempotency_key,
            file_checksum=inv.file_checksum,
            source_filename=inv.source_filename,
            cancelled_at=inv.cancelled_at,
            cancellation_reason=inv.cancellation_reason,
            created_at=inv.created_at,
            lines=[SalesInvoiceLineResponse.from_orm_line(ln) for ln in inv.lines],
        )


class SalesImportConfirmResponse(BaseModel):
    """Response for Stage B sales import confirmation."""

    imported_count: int
    failed_count: int = 0
    invoices: List[SalesInvoiceResponse]
    failed_invoices: List[Dict[str, str]] = Field(default_factory=list)


class SalesInvoiceListResponse(BaseModel):
    """Paginated list envelope for SalesInvoice records."""

    items: List[SalesInvoiceResponse]
    total: int
    skip: int
    limit: int


class SalesCancelRequest(BaseModel):
    """Optional payload when cancelling a previously imported sales invoice."""

    reason: Optional[str] = Field(None, max_length=500)
    idempotency_key: Optional[str] = Field(None, max_length=128)

    @field_validator("reason", "idempotency_key", mode="before")
    @classmethod
    def clean_optional(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        stripped = str(v).strip()
        return stripped if stripped else None


class SalesCancelResponse(BaseModel):
    """Result of cancelling a sales invoice and posting compensating ledger reversals."""

    invoice: SalesInvoiceResponse
    reversal_transactions: List[TransactionResponse]


class SalesReturnRequest(BaseModel):
    """Customer return referencing an original completed sales invoice."""

    medicine_id: int = Field(..., gt=0)
    batch_id: Optional[int] = Field(
        None,
        gt=0,
        description="Optional batch ID from the original sale; auto-resolved if unambiguous",
    )
    quantity: int = Field(..., gt=0)
    notes: Optional[str] = Field(None, max_length=500)
    idempotency_key: Optional[str] = Field(None, max_length=128)

    @field_validator("notes", "idempotency_key", mode="before")
    @classmethod
    def clean_optional(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        stripped = str(v).strip()
        return stripped if stripped else None


class SalesReturnResponse(BaseModel):
    """Result of recording a customer RETURN transaction against an original sale."""

    sales_invoice_id: int
    invoice_number: str
    transaction: TransactionResponse
