from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _quantize_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class PurchaseImportLineInput(BaseModel):
    """Validated line item submitted for purchase invoice confirmation."""

    line_number: Optional[int] = Field(None, ge=1)
    medicine_id: Optional[int] = Field(None, gt=0)
    medicine_name: Optional[str] = Field(None, max_length=255)
    brand_name: Optional[str] = Field(None, max_length=255)
    batch_number: str = Field(..., min_length=1, max_length=100)
    expiry_date: date
    quantity: int = Field(..., gt=0, description="Purchased (paid) quantity, strictly > 0")
    free_quantity: int = Field(0, ge=0, description="Free scheme quantity, >= 0")
    purchase_price: Decimal = Field(..., ge=Decimal("0.00"))
    mrp: Decimal = Field(..., ge=Decimal("0.00"))
    gst_percent: Decimal = Field(Decimal("0.00"), ge=Decimal("0.00"), le=Decimal("100.00"))
    expected_line_amount: Optional[Decimal] = Field(None, ge=Decimal("0.00"))

    @field_validator("batch_number", mode="before")
    @classmethod
    def validate_batch_number(cls, v: Any) -> str:
        if v is None or not str(v).strip():
            raise ValueError("batch_number cannot be empty.")
        return str(v).strip()

    @field_validator("medicine_name", "brand_name", mode="before")
    @classmethod
    def clean_optional_strings(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        stripped = str(v).strip()
        return stripped if stripped else None

    @field_validator("purchase_price", "mrp", "gst_percent", mode="after")
    @classmethod
    def normalize_decimals(cls, v: Decimal) -> Decimal:
        return _quantize_money(v)

    @field_validator("expected_line_amount", mode="after")
    @classmethod
    def normalize_expected_line_amount(cls, v: Optional[Decimal]) -> Optional[Decimal]:
        return _quantize_money(v) if v is not None else None

    @model_validator(mode="after")
    def validate_medicine_reference(self) -> "PurchaseImportLineInput":
        if self.medicine_id is None and not self.medicine_name:
            raise ValueError("Either medicine_id or medicine_name must be provided for each line.")
        return self


class PurchaseImportConfirmRequest(BaseModel):
    """Payload to confirm and atomically import a reviewed purchase invoice."""

    supplier_name: str = Field(..., min_length=1, max_length=255)
    invoice_number: str = Field(..., min_length=1, max_length=100)
    invoice_date: date
    idempotency_key: Optional[str] = Field(None, max_length=128)
    file_checksum: Optional[str] = Field(None, max_length=64)
    source_filename: Optional[str] = Field(None, max_length=255)
    notes: Optional[str] = Field(None, max_length=1000)
    expected_total_amount: Optional[Decimal] = Field(None, ge=Decimal("0.00"))
    lines: List[PurchaseImportLineInput] = Field(..., min_length=1)

    @field_validator("expected_total_amount", mode="after")
    @classmethod
    def normalize_expected_total(cls, v: Optional[Decimal]) -> Optional[Decimal]:
        return _quantize_money(v) if v is not None else None

    @field_validator("supplier_name", "invoice_number", mode="before")
    @classmethod
    def validate_required_strings(cls, v: Any) -> str:
        if v is None or not str(v).strip():
            raise ValueError("Field cannot be empty or blank.")
        return str(v).strip()

    @field_validator("idempotency_key", "file_checksum", "source_filename", "notes", mode="before")
    @classmethod
    def clean_optional_fields(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        stripped = str(v).strip()
        return stripped if stripped else None


class PurchaseImportRowPreview(BaseModel):
    """Per-row preview analysis produced during Stage A CSV validation."""

    row_number: int
    supplier_name: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None
    medicine_name: Optional[str] = None
    brand_name: Optional[str] = None
    matched_medicine_id: Optional[int] = None
    matched_medicine_name: Optional[str] = None
    matched_brand_name: Optional[str] = None
    match_status: str
    batch_number: Optional[str] = None
    batch_action: Optional[str] = None
    existing_batch_id: Optional[int] = None
    existing_batch_stock: Optional[int] = None
    expiry_date: Optional[date] = None
    quantity: Optional[int] = None
    free_quantity: int = 0
    total_units_to_add: Optional[int] = None
    purchase_price: Optional[Decimal] = None
    mrp: Optional[Decimal] = None
    gst_percent: Decimal = Decimal("0.00")
    line_amount: Optional[Decimal] = None
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class UnmatchedMedicineItem(BaseModel):
    """Summary entry for CSV rows that could not be matched to Medicine Master."""

    row_number: int
    medicine_name: str
    brand_name: Optional[str] = None
    reason: str


class PurchaseImportPreviewResponse(BaseModel):
    """Stage A non-mutating CSV import preview response."""

    can_import: bool
    supplier_name: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None
    source_filename: Optional[str] = None
    file_checksum: str
    suggested_idempotency_key: Optional[str] = None
    is_duplicate_invoice: bool = False
    is_duplicate_file: bool = False
    total_rows: int
    valid_rows: int
    error_rows: int
    total_quantity: int
    total_free_quantity: int
    total_units_to_add: int
    total_invoice_amount: Decimal
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    unmatched_medicines: List[UnmatchedMedicineItem] = Field(default_factory=list)
    rows: List[PurchaseImportRowPreview] = Field(default_factory=list)
    confirm_payload: Optional[PurchaseImportConfirmRequest] = None


class PurchaseInvoiceLineResponse(BaseModel):
    """Read schema for an imported PurchaseInvoiceLine."""

    id: int
    line_number: int
    medicine_id: int
    medicine_name: Optional[str] = None
    brand_name: Optional[str] = None
    batch_id: Optional[int] = None
    batch_number: str
    expiry_date: date
    quantity_purchased: int
    free_quantity: int
    total_units_received: int
    purchase_price: Decimal
    mrp: Decimal
    gst_percent: Decimal
    line_amount: Decimal
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_orm_line(cls, line: Any) -> "PurchaseInvoiceLineResponse":
        med = getattr(line, "medicine", None)
        return cls(
            id=line.id,
            line_number=line.line_number,
            medicine_id=line.medicine_id,
            medicine_name=med.medicine_name if med else None,
            brand_name=med.brand_name if med else None,
            batch_id=line.batch_id,
            batch_number=line.batch_number,
            expiry_date=line.expiry_date,
            quantity_purchased=line.quantity_purchased,
            free_quantity=line.free_quantity,
            total_units_received=line.quantity_purchased + line.free_quantity,
            purchase_price=line.purchase_price,
            mrp=line.mrp,
            gst_percent=line.gst_percent,
            line_amount=line.line_amount,
            created_at=line.created_at,
        )


class PurchaseInvoiceResponse(BaseModel):
    """Read schema for an imported PurchaseInvoice with all lines."""

    id: int
    supplier_name: str
    supplier_invoice_number: str
    invoice_date: date
    import_status: str
    total_invoice_amount: Decimal
    idempotency_key: str
    file_checksum: Optional[str] = None
    source_filename: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime
    lines: List[PurchaseInvoiceLineResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_orm_invoice(cls, invoice: Any) -> "PurchaseInvoiceResponse":
        return cls(
            id=invoice.id,
            supplier_name=invoice.supplier_name,
            supplier_invoice_number=invoice.supplier_invoice_number,
            invoice_date=invoice.invoice_date,
            import_status=invoice.import_status,
            total_invoice_amount=invoice.total_invoice_amount,
            idempotency_key=invoice.idempotency_key,
            file_checksum=invoice.file_checksum,
            source_filename=invoice.source_filename,
            notes=invoice.notes,
            created_at=invoice.created_at,
            lines=[PurchaseInvoiceLineResponse.from_orm_line(ln) for ln in invoice.lines],
        )


class PurchaseInvoiceListResponse(BaseModel):
    """Paginated list envelope for imported purchase invoices."""

    items: List[PurchaseInvoiceResponse]
    total: int
    skip: int
    limit: int
