from decimal import Decimal
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.medicine import Medicine
from app.schemas.purchase_recommendation import (
    PurchaseRecommendationItem,
    PurchaseRecommendationListResponse,
    PurchaseRecommendationSummaryResponse,
    RecommendationUrgency,
)
from app.services.purchase_recommendations import (
    ADVISORY_NOTE,
    DEFAULT_LEAD_TIME_DAYS,
    DEFAULT_LOOKBACK_DAYS,
    DEFAULT_NEAR_EXPIRY_DAYS,
    DEFAULT_PLANNING_HORIZON_DAYS,
    DEFAULT_SAFETY_STOCK_DAYS,
    build_purchase_recommendation_summary,
    evaluate_purchase_recommendations,
    filter_purchase_recommendations,
)

router = APIRouter(
    prefix="/purchase-recommendations",
    tags=["Purchase Recommendation Engine"],
)


def _validate_value_bounds(
    min_estimated_value: Optional[Decimal],
    max_estimated_value: Optional[Decimal],
) -> None:
    if (
        min_estimated_value is not None
        and max_estimated_value is not None
        and min_estimated_value > max_estimated_value
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="min_estimated_value cannot exceed max_estimated_value.",
        )


@router.get(
    "",
    response_model=PurchaseRecommendationListResponse,
    status_code=status.HTTP_200_OK,
    summary="List intelligent pharmacy purchase recommendations",
    description=(
        "Calculates advisory replenishment proposals combining usable batch stock, near-expiry "
        "constraints, incoming pending purchase orders, Demand Forecast expectations, configurable "
        "safety stock / supplier lead time, and dead-stock/overstock suppression."
    ),
)
def list_purchase_recommendations(
    planning_horizon_days: int = Query(
        DEFAULT_PLANNING_HORIZON_DAYS,
        ge=1,
        le=90,
        description="Planning horizon in days (commonly 7, 15, or 30)",
    ),
    default_lead_time_days: int = Query(
        DEFAULT_LEAD_TIME_DAYS,
        ge=0,
        le=60,
        description="Fallback supplier lead time in days when medicine-level lead time is unset",
    ),
    safety_stock_days: int = Query(
        DEFAULT_SAFETY_STOCK_DAYS,
        ge=0,
        le=30,
        description="Configurable safety stock coverage in days of expected demand",
    ),
    near_expiry_days: int = Query(
        DEFAULT_NEAR_EXPIRY_DAYS,
        ge=1,
        le=180,
        description="Window (days) used to highlight near-expiry stock",
    ),
    lookback_days: int = Query(
        DEFAULT_LOOKBACK_DAYS,
        ge=7,
        le=365,
        description="Historical sales lookback window forwarded to demand forecasting",
    ),
    urgency: Optional[RecommendationUrgency] = Query(
        None,
        description="Filter by urgency (URGENT, PURCHASE_SOON, NORMAL, NO_PURCHASE_REQUIRED, REVIEW_DATA)",
    ),
    medicine_id: Optional[int] = Query(None, gt=0, description="Filter by medicine ID"),
    supplier: Optional[str] = Query(
        None,
        description="Case-insensitive filter by supplier/distributor name",
    ),
    min_estimated_value: Optional[Decimal] = Query(
        None,
        ge=Decimal("0"),
        description="Minimum estimated purchase cost filter",
    ),
    max_estimated_value: Optional[Decimal] = Query(
        None,
        ge=Decimal("0"),
        description="Maximum estimated purchase cost filter",
    ),
    skip: int = Query(0, ge=0, description="Pagination offset"),
    limit: int = Query(50, ge=1, le=200, description="Page size limit"),
    db: Session = Depends(get_db),
) -> PurchaseRecommendationListResponse:
    _validate_value_bounds(min_estimated_value, max_estimated_value)

    all_recs, generated_at = evaluate_purchase_recommendations(
        db,
        planning_horizon_days=planning_horizon_days,
        default_lead_time_days=default_lead_time_days,
        safety_stock_days=safety_stock_days,
        near_expiry_days=near_expiry_days,
        lookback_days=lookback_days,
    )
    filtered = filter_purchase_recommendations(
        all_recs,
        urgency=urgency,
        medicine_id=medicine_id,
        supplier=supplier,
        min_estimated_value=min_estimated_value,
        max_estimated_value=max_estimated_value,
    )
    total = len(filtered)
    paged = filtered[skip : skip + limit]
    return PurchaseRecommendationListResponse(
        items=paged,
        total=total,
        skip=skip,
        limit=limit,
        planning_horizon_days=planning_horizon_days,
        default_lead_time_days=default_lead_time_days,
        safety_stock_days=safety_stock_days,
        near_expiry_days=near_expiry_days,
        automatic_ordering_enabled=False,
        advisory_note=ADVISORY_NOTE,
        generated_at=generated_at,
    )


@router.get(
    "/summary",
    response_model=PurchaseRecommendationSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get purchase recommendation summary KPIs",
    description="Returns urgency counts, dead/overstock counts, suggested units, and estimated procurement spend.",
)
def get_purchase_recommendation_summary(
    planning_horizon_days: int = Query(DEFAULT_PLANNING_HORIZON_DAYS, ge=1, le=90),
    default_lead_time_days: int = Query(DEFAULT_LEAD_TIME_DAYS, ge=0, le=60),
    safety_stock_days: int = Query(DEFAULT_SAFETY_STOCK_DAYS, ge=0, le=30),
    near_expiry_days: int = Query(DEFAULT_NEAR_EXPIRY_DAYS, ge=1, le=180),
    lookback_days: int = Query(DEFAULT_LOOKBACK_DAYS, ge=7, le=365),
    urgency: Optional[RecommendationUrgency] = Query(None),
    medicine_id: Optional[int] = Query(None, gt=0),
    supplier: Optional[str] = Query(None),
    min_estimated_value: Optional[Decimal] = Query(None, ge=Decimal("0")),
    max_estimated_value: Optional[Decimal] = Query(None, ge=Decimal("0")),
    db: Session = Depends(get_db),
) -> PurchaseRecommendationSummaryResponse:
    _validate_value_bounds(min_estimated_value, max_estimated_value)

    all_recs, generated_at = evaluate_purchase_recommendations(
        db,
        planning_horizon_days=planning_horizon_days,
        default_lead_time_days=default_lead_time_days,
        safety_stock_days=safety_stock_days,
        near_expiry_days=near_expiry_days,
        lookback_days=lookback_days,
    )
    filtered = filter_purchase_recommendations(
        all_recs,
        urgency=urgency,
        medicine_id=medicine_id,
        supplier=supplier,
        min_estimated_value=min_estimated_value,
        max_estimated_value=max_estimated_value,
    )
    return build_purchase_recommendation_summary(
        filtered,
        planning_horizon_days=planning_horizon_days,
        default_lead_time_days=default_lead_time_days,
        safety_stock_days=safety_stock_days,
        near_expiry_days=near_expiry_days,
        generated_at=generated_at,
    )


@router.get(
    "/{medicine_id}",
    response_model=PurchaseRecommendationItem,
    status_code=status.HTTP_200_OK,
    summary="Get purchase recommendation detail for one medicine",
    description="Returns full safety-stock, reorder-point, pack rounding, cost, and risk explanation for a single medicine.",
)
def get_purchase_recommendation_for_medicine(
    medicine_id: int,
    planning_horizon_days: int = Query(DEFAULT_PLANNING_HORIZON_DAYS, ge=1, le=90),
    default_lead_time_days: int = Query(DEFAULT_LEAD_TIME_DAYS, ge=0, le=60),
    safety_stock_days: int = Query(DEFAULT_SAFETY_STOCK_DAYS, ge=0, le=30),
    near_expiry_days: int = Query(DEFAULT_NEAR_EXPIRY_DAYS, ge=1, le=180),
    lookback_days: int = Query(DEFAULT_LOOKBACK_DAYS, ge=7, le=365),
    db: Session = Depends(get_db),
) -> PurchaseRecommendationItem:
    med = db.get(Medicine, medicine_id)
    if med is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Medicine with id {medicine_id} not found.",
        )

    items, _ = evaluate_purchase_recommendations(
        db,
        planning_horizon_days=planning_horizon_days,
        default_lead_time_days=default_lead_time_days,
        safety_stock_days=safety_stock_days,
        near_expiry_days=near_expiry_days,
        lookback_days=lookback_days,
        medicine_id=medicine_id,
    )
    if not items:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Recommendation not available for medicine {medicine_id}.",
        )
    return items[0]
