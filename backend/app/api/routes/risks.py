from datetime import date
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.risk import (
    RiskCategory,
    RiskItemResponse,
    RiskListResponse,
    RiskSeverity,
    RiskSummaryResponse,
)
from app.services.risk_engine import (
    DEFAULT_DEAD_STOCK_DAYS,
    DEFAULT_EXPIRY_WINDOW_DAYS,
    DEFAULT_SALES_LOOKBACK_DAYS,
    DEFAULT_STOCKOUT_HORIZON_DAYS,
    build_risk_summary,
    evaluate_pharmacy_risks,
    filter_risks,
)

router = APIRouter(prefix="/risks", tags=["Pharmacy Risk Detection Engine"])


@router.get(
    "",
    response_model=RiskListResponse,
    status_code=status.HTTP_200_OK,
    summary="List active pharmacy inventory risks",
    description=(
        "Read-only deterministic evaluation across Expiry, Low Stock, Stockout, Dead Stock, "
        "and Abnormal Inventory Movement risks with transparent 0-100 scoring."
    ),
)
def list_risks(
    category: Optional[RiskCategory] = Query(None, description="Filter by risk category"),
    severity: Optional[RiskSeverity] = Query(None, description="Filter by severity (LOW, MEDIUM, HIGH, CRITICAL)"),
    medicine_id: Optional[int] = Query(None, gt=0, description="Filter by medicine ID"),
    start_date: Optional[date] = Query(None, description="Inclusive detected_at start date (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="Inclusive detected_at end date (YYYY-MM-DD)"),
    expiry_days: int = Query(DEFAULT_EXPIRY_WINDOW_DAYS, ge=0, le=365, description="Expiry horizon in days"),
    dead_stock_days: int = Query(DEFAULT_DEAD_STOCK_DAYS, ge=1, le=365, description="Dead stock inactivity threshold in days"),
    sales_lookback_days: int = Query(DEFAULT_SALES_LOOKBACK_DAYS, ge=7, le=365, description="Lookback window for sales velocity and abnormal movement"),
    stockout_horizon_days: int = Query(DEFAULT_STOCKOUT_HORIZON_DAYS, ge=1, le=90, description="Days-of-supply threshold for stockout alerts"),
    skip: int = Query(0, ge=0, description="Pagination offset"),
    limit: int = Query(50, ge=1, le=200, description="Page size limit"),
    db: Session = Depends(get_db),
) -> RiskListResponse:
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_date cannot be later than end_date.",
        )

    all_risks, insufficient_items, generated_at = evaluate_pharmacy_risks(
        db,
        expiry_days=expiry_days,
        dead_stock_days=dead_stock_days,
        sales_lookback_days=sales_lookback_days,
        stockout_horizon_days=stockout_horizon_days,
    )

    filtered = filter_risks(
        all_risks,
        category=category,
        severity=severity,
        medicine_id=medicine_id,
        start_date=start_date,
        end_date=end_date,
    )
    filtered_insufficient = (
        [i for i in insufficient_items if i.medicine_id == medicine_id]
        if medicine_id is not None
        else insufficient_items
    )

    total = len(filtered)
    paged = filtered[skip : skip + limit]
    return RiskListResponse(
        items=paged,
        total=total,
        skip=skip,
        limit=limit,
        insufficient_data_items=filtered_insufficient,
        generated_at=generated_at,
    )


@router.get(
    "/summary",
    response_model=RiskSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get pharmacy risk executive summary",
    description="Returns aggregated counts by severity and category, financial exposures, and insufficient-data counts.",
)
def get_risk_summary(
    category: Optional[RiskCategory] = Query(None, description="Optional risk category filter"),
    severity: Optional[RiskSeverity] = Query(None, description="Optional severity filter"),
    medicine_id: Optional[int] = Query(None, gt=0, description="Optional medicine ID filter"),
    start_date: Optional[date] = Query(None, description="Inclusive detected_at start date (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="Inclusive detected_at end date (YYYY-MM-DD)"),
    expiry_days: int = Query(DEFAULT_EXPIRY_WINDOW_DAYS, ge=0, le=365),
    dead_stock_days: int = Query(DEFAULT_DEAD_STOCK_DAYS, ge=1, le=365),
    sales_lookback_days: int = Query(DEFAULT_SALES_LOOKBACK_DAYS, ge=7, le=365),
    stockout_horizon_days: int = Query(DEFAULT_STOCKOUT_HORIZON_DAYS, ge=1, le=90),
    db: Session = Depends(get_db),
) -> RiskSummaryResponse:
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_date cannot be later than end_date.",
        )

    all_risks, insufficient_items, generated_at = evaluate_pharmacy_risks(
        db,
        expiry_days=expiry_days,
        dead_stock_days=dead_stock_days,
        sales_lookback_days=sales_lookback_days,
        stockout_horizon_days=stockout_horizon_days,
    )
    filtered = filter_risks(
        all_risks,
        category=category,
        severity=severity,
        medicine_id=medicine_id,
        start_date=start_date,
        end_date=end_date,
    )
    filtered_insufficient = (
        [i for i in insufficient_items if i.medicine_id == medicine_id]
        if medicine_id is not None
        else insufficient_items
    )
    return build_risk_summary(filtered, filtered_insufficient, generated_at)


@router.get(
    "/{risk_id}",
    response_model=RiskItemResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a specific risk by ID",
    description="Looks up an active deterministic risk alert by its unique risk_id.",
)
def get_risk_by_id(
    risk_id: str,
    expiry_days: int = Query(DEFAULT_EXPIRY_WINDOW_DAYS, ge=0, le=365),
    dead_stock_days: int = Query(DEFAULT_DEAD_STOCK_DAYS, ge=1, le=365),
    sales_lookback_days: int = Query(DEFAULT_SALES_LOOKBACK_DAYS, ge=7, le=365),
    stockout_horizon_days: int = Query(DEFAULT_STOCKOUT_HORIZON_DAYS, ge=1, le=90),
    db: Session = Depends(get_db),
) -> RiskItemResponse:
    all_risks, _, _ = evaluate_pharmacy_risks(
        db,
        expiry_days=expiry_days,
        dead_stock_days=dead_stock_days,
        sales_lookback_days=sales_lookback_days,
        stockout_horizon_days=stockout_horizon_days,
    )
    for item in all_risks:
        if item.risk_id == risk_id:
            return item

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Risk with id '{risk_id}' not found.",
    )
