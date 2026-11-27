from datetime import date, datetime
from enum import Enum
from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class ForecastMethod(str, Enum):
    """Supported transparent statistical demand forecasting methods."""

    AUTO = "AUTO"
    MOVING_AVERAGE = "MOVING_AVERAGE"
    WEIGHTED_MOVING_AVERAGE = "WEIGHTED_MOVING_AVERAGE"
    EXPONENTIAL_SMOOTHING = "EXPONENTIAL_SMOOTHING"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class ForecastReliability(str, Enum):
    """Rule-based data reliability classifications (never fabricated probabilities)."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INSUFFICIENT = "INSUFFICIENT"


class DemandTrend(str, Enum):
    """Short-term demand direction comparing recent 7-day average vs prior baseline."""

    RISING = "RISING"
    STABLE = "STABLE"
    DECLINING = "DECLINING"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class HistoricalDailySalePoint(BaseModel):
    """Single calendar day observation from imported sales / ledger records."""

    date: date
    quantity_sold: int
    is_missing_day: bool = False
    is_spike: bool = False


class ForecastDailyPoint(BaseModel):
    """Single day projected demand point for charting."""

    date: date
    predicted_quantity: float


class AbnormalSpikeDetail(BaseModel):
    """Detected outlier sales day that was winsorized before baseline estimation."""

    date: date
    quantity_sold: int
    winsorized_quantity: float
    ratio_to_baseline: float


class DataCoverageMetrics(BaseModel):
    """Explicit data completeness & sparsity metrics for auditability."""

    lookback_days: int
    observed_days: int
    active_sale_days: int
    zero_sale_days: int
    missing_days: int
    coverage_percent: float = Field(ge=0.0, le=100.0)
    first_activity_date: Optional[date] = None
    last_sale_date: Optional[date] = None
    is_intermittent: bool = False


class MedicineForecastResponse(BaseModel):
    """Complete explainable demand forecast output for a single medicine."""

    medicine_id: int
    medicine_name: str
    brand_name: Optional[str] = None
    generic_name: Optional[str] = None
    category: Optional[str] = None
    unit: str
    current_available_stock: int
    reorder_level: int

    forecast_period_days: int
    forecast_available: bool
    forecasted_quantity: Optional[float] = None
    expected_7d_demand: Optional[float] = None
    expected_15d_demand: Optional[float] = None
    expected_30d_demand: Optional[float] = None

    historical_avg_daily_sales: Optional[float] = None
    raw_avg_daily_sales: Optional[float] = None
    total_units_sold_in_window: int

    forecasting_method: ForecastMethod
    method_estimates_daily: Dict[str, Optional[float]] = Field(default_factory=dict)

    data_coverage: DataCoverageMetrics
    reliability: ForecastReliability
    reliability_reason: str
    demand_trend: DemandTrend
    trend_change_percent: Optional[float] = None
    weekly_pattern_note: Optional[str] = None

    abnormal_spikes: List[AbnormalSpikeDetail] = Field(default_factory=list)
    explanation: str

    historical_series: List[HistoricalDailySalePoint] = Field(default_factory=list)
    forecast_series: List[ForecastDailyPoint] = Field(default_factory=list)

    generated_at: datetime


class ForecastListResponse(BaseModel):
    """Paginated response for GET /api/forecasts."""

    items: List[MedicineForecastResponse]
    total: int
    skip: int
    limit: int
    forecast_period_days: int
    lookback_days: int
    backtesting_performed: bool = False
    backtesting_note: str
    generated_at: datetime


class ForecastSummaryResponse(BaseModel):
    """Aggregated response for GET /api/forecasts/summary."""

    total_medicines_evaluated: int
    forecastable_medicines: int
    insufficient_data_count: int
    total_expected_7d_demand: float
    total_expected_15d_demand: float
    total_expected_30d_demand: float
    forecast_period_days: int
    total_expected_period_demand: float
    by_reliability: Dict[str, int]
    by_trend: Dict[str, int]
    intermittent_medicines_count: int
    spike_affected_medicines_count: int
    medicines_with_stock_deficit: int
    backtesting_performed: bool = False
    backtesting_note: str
    generated_at: datetime
