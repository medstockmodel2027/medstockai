from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class RiskCategory(str, Enum):
    """Five deterministic pharmacy risk categories."""

    EXPIRY = "EXPIRY"
    LOW_STOCK = "LOW_STOCK"
    STOCKOUT = "STOCKOUT"
    DEAD_STOCK = "DEAD_STOCK"
    ABNORMAL_MOVEMENT = "ABNORMAL_MOVEMENT"


class RiskSeverity(str, Enum):
    """Severity bands mapped deterministically from risk_score (0-100)."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class RiskItemResponse(BaseModel):
    """Detailed read-only risk alert generated from real inventory, batch, and ledger data."""

    risk_id: str = Field(..., description="Deterministic unique risk identifier")
    category: RiskCategory
    severity: RiskSeverity
    risk_score: int = Field(..., ge=0, le=100, description="Transparent rule-based score (0-100)")
    medicine_id: int
    medicine_name: str
    brand_name: Optional[str] = None
    batch_id: Optional[int] = None
    batch_number: Optional[str] = None
    current_quantity: int = Field(..., ge=0)
    estimated_financial_impact: Optional[Decimal] = Field(
        None,
        description="Estimated financial impact in currency when calculable from real pricing data",
    )
    explanation: str = Field(..., description="Exact factual reason and metrics triggering this risk")
    recommended_action: str = Field(..., description="Clear operational next step for the pharmacist")
    detected_at: datetime
    metadata: Dict[str, object] = Field(default_factory=dict)


class InsufficientDataNotice(BaseModel):
    """Explicit notice when a medicine lacks enough sales history for stockout prediction."""

    medicine_id: int
    medicine_name: str
    brand_name: Optional[str] = None
    available_stock: int
    sale_transactions_in_window: int
    lookback_days: int
    reason: str


class RiskListResponse(BaseModel):
    """Paginated list of active pharmacy risks with explicit insufficient-data notices."""

    items: List[RiskItemResponse]
    total: int
    skip: int
    limit: int
    insufficient_data_items: List[InsufficientDataNotice] = Field(default_factory=list)
    generated_at: datetime


class RiskSummaryResponse(BaseModel):
    """Executive summary of active risks, severities, and financial exposure."""

    total_active_risks: int
    critical_and_high_count: int
    by_severity: Dict[str, int]
    by_category: Dict[str, int]
    total_financial_exposure: Decimal
    expiry_exposure_amount: Decimal
    dead_stock_exposure_amount: Decimal
    expiry_count: int
    low_stock_count: int
    stockout_count: int
    dead_stock_count: int
    abnormal_movement_count: int
    insufficient_data_count: int
    insufficient_data_items: List[InsufficientDataNotice] = Field(default_factory=list)
    generated_at: datetime
