from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, Field


class OnboardingImportSummary(BaseModel):
    """Explicit record-count accounting guaranteeing no invalid row is silently dropped."""

    total_records: int
    successfully_imported_records: int
    rejected_records: int
    duplicate_records: int
    missing_information_records: int


class OnboardingRowPreview(BaseModel):
    """Per-row validation outcome for pilot medicine + opening stock/batch onboarding."""

    row_number: int
    status: str  # READY, DUPLICATE, REJECTED
    medicine_name: str
    brand_name: Optional[str] = None
    generic_name: Optional[str] = None
    category: Optional[str] = None
    unit: str = "strip"
    reorder_level: int = 10
    max_stock_level: Optional[int] = None
    pack_size: int = 1
    supplier_lead_time_days: Optional[int] = None
    preferred_supplier: Optional[str] = None
    batch_number: Optional[str] = None
    expiry_date: Optional[date] = None
    opening_stock: int = 0
    purchase_price: Optional[Decimal] = None
    mrp: Optional[Decimal] = None
    supplier_name: Optional[str] = None
    storage_location: Optional[str] = None
    errors: List[str] = Field(default_factory=list)
    missing_fields: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class OnboardingPreviewResponse(BaseModel):
    """Stage A preview output before persisting any pilot onboarding records."""

    filename: str
    file_format: str  # csv or xlsx
    can_confirm_valid_rows: bool
    summary: OnboardingImportSummary
    rows: List[OnboardingRowPreview]
    confirm_payload: Optional["OnboardingConfirmRequest"] = None


class OnboardingRowInput(BaseModel):
    """Validated row passed from preview to confirm (all valid rows saved atomically or selectively)."""

    row_number: int
    medicine_name: str = Field(..., min_length=1, max_length=255)
    brand_name: Optional[str] = Field(default=None, max_length=255)
    generic_name: Optional[str] = Field(default=None, max_length=255)
    category: Optional[str] = Field(default=None, max_length=100)
    unit: str = Field(default="strip", min_length=1, max_length=50)
    reorder_level: int = Field(default=10, ge=0)
    max_stock_level: Optional[int] = Field(default=None, ge=0)
    pack_size: int = Field(default=1, ge=1)
    supplier_lead_time_days: Optional[int] = Field(default=None, ge=0, le=120)
    preferred_supplier: Optional[str] = Field(default=None, max_length=255)
    batch_number: Optional[str] = Field(default=None, max_length=100)
    expiry_date: Optional[date] = None
    opening_stock: int = Field(default=0, ge=0)
    purchase_price: Optional[Decimal] = Field(default=None, ge=Decimal("0"))
    mrp: Optional[Decimal] = Field(default=None, ge=Decimal("0"))
    supplier_name: Optional[str] = Field(default=None, max_length=255)
    storage_location: Optional[str] = Field(default=None, max_length=100)


class OnboardingConfirmRequest(BaseModel):
    """Stage B confirmation payload."""

    filename: Optional[str] = None
    idempotency_key: Optional[str] = Field(default=None, max_length=128)
    rows: List[OnboardingRowInput] = Field(..., min_length=1)


class OnboardingConfirmResponse(BaseModel):
    """Stage B result summarizing created medicines, batches, and opening ledger entries."""

    medicines_created: int
    medicines_reused: int
    batches_created: int
    opening_stock_units_recorded: int
    rejected_count: int
    duplicate_count: int
    summary: OnboardingImportSummary
    rejected_details: List[str] = Field(default_factory=list)
    imported_at: datetime
