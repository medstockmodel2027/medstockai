from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


class BatchReconciliationItem(BaseModel):
    """Per-batch ledger vs stored stock integrity breakdown."""

    batch_id: int
    medicine_id: int
    medicine_name: str
    brand_name: Optional[str] = None
    batch_number: str
    unit: str
    opening_stock: int
    purchased_stock: int
    returned_stock: int
    sold_stock: int
    expired_writeoff_stock: int
    adjustment_net: int
    expected_ledger_stock: int
    current_system_stock: int
    discrepancy: int
    status: str  # MATCHED or DISCREPANCY


class MedicineReconciliationItem(BaseModel):
    """Medicine-level rollup comparing opening, movements, ledger expectation, and current stock."""

    medicine_id: int
    medicine_name: str
    brand_name: Optional[str] = None
    unit: str
    opening_stock: int
    purchased_stock: int
    returned_stock: int
    sold_stock: int
    expired_writeoff_stock: int
    adjustment_net: int
    expected_ledger_stock: int
    current_system_stock: int
    discrepancy: int
    batch_count: int
    status: str  # MATCHED or DISCREPANCY


class ReconciliationReportResponse(BaseModel):
    """Full system-wide ledger vs batch reconciliation report (read-only)."""

    total_medicines: int
    total_batches: int
    matched_batches: int
    discrepancy_batches: int
    total_opening_stock: int
    total_purchased_stock: int
    total_returned_stock: int
    total_sold_stock: int
    total_expired_writeoff_stock: int
    total_adjustment_net: int
    total_expected_ledger_stock: int
    total_current_system_stock: int
    net_discrepancy: int
    batches: List[BatchReconciliationItem]
    medicines: List[MedicineReconciliationItem]
    generated_at: datetime


class PhysicalCountEntry(BaseModel):
    """Single physical shelf count submitted by pharmacist for comparison."""

    batch_id: int = Field(..., gt=0)
    physical_count: int = Field(..., ge=0)
    notes: Optional[str] = Field(default=None, max_length=255)


class PhysicalCompareRequest(BaseModel):
    """Request comparing physical shelf counts against system batch stock (read-only)."""

    counts: List[PhysicalCountEntry] = Field(..., min_length=1)


class PhysicalDiscrepancyItem(BaseModel):
    """Comparison row for one physically counted batch."""

    batch_id: int
    medicine_id: int
    medicine_name: str
    batch_number: str
    unit: str
    system_stock: int
    physical_count: int
    variance: int  # physical_count - system_stock
    status: str  # MATCHED, SURPLUS, SHORTAGE
    notes: Optional[str] = None


class PhysicalCompareResponse(BaseModel):
    """Read-only variance report (never auto-adjusts stock)."""

    total_counted: int
    matched_count: int
    shortage_count: int
    surplus_count: int
    total_variance_units: int
    stock_modified: bool = False
    items: List[PhysicalDiscrepancyItem]
    generated_at: datetime


class ReconciliationAdjustRequest(BaseModel):
    """Explicit auditable adjustment request routed through the ledger."""

    batch_id: int = Field(..., gt=0)
    physical_count: int = Field(..., ge=0)
    reason: str = Field(..., min_length=5, max_length=500)
    idempotency_key: Optional[str] = Field(default=None, min_length=1, max_length=128)

    @field_validator("reason", mode="before")
    @classmethod
    def validate_reason(cls, v: str) -> str:
        if not isinstance(v, str) or len(v.strip()) < 5:
            raise ValueError("Auditable adjustment reason must be at least 5 non-whitespace characters.")
        return v.strip()


class ReconciliationAdjustResponse(BaseModel):
    """Outcome of recording an auditable ledger adjustment."""

    batch_id: int
    medicine_id: int
    medicine_name: str
    batch_number: str
    stock_before: int
    stock_after: int
    adjustment_quantity: int
    transaction_id: Optional[int] = None
    reason: str
    message: str
