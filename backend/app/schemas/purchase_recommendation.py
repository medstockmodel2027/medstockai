from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class RecommendationUrgency(str, Enum):
    """Action urgency buckets for pharmacy replenishment review."""

    URGENT = "URGENT"
    PURCHASE_SOON = "PURCHASE_SOON"
    NORMAL = "NORMAL"
    NO_PURCHASE_REQUIRED = "NO_PURCHASE_REQUIRED"
    REVIEW_DATA = "REVIEW_DATA"


class PurchaseRecommendationItem(BaseModel):
    """Explainable purchase replenishment recommendation for a single active medicine."""

    medicine_id: int
    medicine_name: str
    brand_name: Optional[str] = None
    generic_name: Optional[str] = None
    category: Optional[str] = None
    unit: str

    # Stock breakdown (never counts expired batches as usable supply)
    current_usable_stock: int
    expired_stock: int
    near_expiry_stock: int
    incoming_stock: int
    likely_to_expire_units: int = 0
    effective_available_stock: int

    # Configured thresholds & pack constraints
    reorder_level: int
    max_stock_level: Optional[int] = None
    pack_size: int

    # Demand forecasting linkage
    planning_horizon_days: int
    average_daily_demand: Optional[float] = None
    expected_demand: Optional[float] = None
    expected_7d_demand: Optional[float] = None
    expected_15d_demand: Optional[float] = None
    expected_30d_demand: Optional[float] = None
    forecast_reliability: str
    forecasting_method: str

    # Supplier & lead-time transparency
    supplier_name: Optional[str] = None
    supplier_source: str
    supplier_lead_time_days: int
    lead_time_is_default: bool
    lead_time_source: str

    # Replenishment math
    safety_stock: float
    lead_time_demand: float
    reorder_point: float
    target_stock: float
    raw_recommended_quantity: float
    suggested_purchase_quantity: int

    # Costing (None if no purchase price exists)
    unit_cost: Optional[Decimal] = None
    estimated_purchase_cost: Optional[Decimal] = None
    cost_available: bool = False

    # Classification, risk & human-readable explanation
    urgency: RecommendationUrgency
    risk_level: str
    recommended_timing: str
    is_dead_stock: bool = False
    is_overstock: bool = False
    manual_rule_applied: bool = False
    missing_data_flags: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    explanation: str

    generated_at: datetime


class PurchaseRecommendationListResponse(BaseModel):
    """Paginated response for GET /api/purchase-recommendations."""

    items: List[PurchaseRecommendationItem]
    total: int
    skip: int
    limit: int
    planning_horizon_days: int
    default_lead_time_days: int
    safety_stock_days: int
    near_expiry_days: int
    automatic_ordering_enabled: bool = False
    advisory_note: str
    generated_at: datetime


class PurchaseRecommendationSummaryResponse(BaseModel):
    """Aggregate summary response for GET /api/purchase-recommendations/summary."""

    total_medicines_evaluated: int
    medicines_requiring_purchase: int
    urgent_count: int
    purchase_soon_count: int
    normal_count: int
    no_purchase_required_count: int
    review_data_count: int
    dead_stock_count: int
    overstock_count: int
    total_suggested_units: int
    total_estimated_purchase_value: Decimal
    items_missing_cost_count: int
    items_using_default_lead_time: int
    by_urgency: Dict[str, int]
    planning_horizon_days: int
    default_lead_time_days: int
    safety_stock_days: int
    near_expiry_days: int
    automatic_ordering_enabled: bool = False
    generated_at: datetime
