from typing import Literal, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.medicine import Medicine
from app.schemas.forecast import (
    ForecastListResponse,
    ForecastMethod,
    ForecastReliability,
    ForecastSummaryResponse,
    MedicineForecastResponse,
)
from app.services.forecast_engine import (
    BACKTESTING_NOTE,
    DEFAULT_FORECAST_PERIOD_DAYS,
    DEFAULT_LOOKBACK_DAYS,
    build_forecast_summary,
    evaluate_medicine_forecasts,
    filter_and_sort_forecasts,
)

router = APIRouter(prefix="/forecasts", tags=["Demand Forecasting Engine"])


@router.get(
    "",
    response_model=ForecastListResponse,
    status_code=status.HTTP_200_OK,
    summary="List statistical demand forecasts across medicines",
    description=(
        "Calculates explainable 7-, 15-, and 30-day medicine demand forecasts from actual "
        "POS sales and inventory ledger records using Moving Average, Weighted Moving Average, "
        "and Simple Exponential Smoothing without altering stock."
    ),
)
def list_forecasts(
    forecast_period: int = Query(
        DEFAULT_FORECAST_PERIOD_DAYS,
        ge=1,
        le=90,
        description="Forward forecast horizon in days (commonly 7, 15, or 30)",
    ),
    lookback_days: int = Query(
        DEFAULT_LOOKBACK_DAYS,
        ge=7,
        le=365,
        description="Historical POS observation window in days",
    ),
    search: Optional[str] = Query(
        None,
        description="Case-insensitive filter by medicine, brand, generic name, or category",
    ),
    reliability: Optional[ForecastReliability] = Query(
        None,
        description="Filter by rule-based reliability (HIGH, MEDIUM, LOW, INSUFFICIENT)",
    ),
    method: ForecastMethod = Query(
        ForecastMethod.AUTO,
        description="Forecasting method (AUTO, MOVING_AVERAGE, WEIGHTED_MOVING_AVERAGE, EXPONENTIAL_SMOOTHING)",
    ),
    sort_by: Literal[
        "expected_demand",
        "expected_demand_asc",
        "historical_avg",
        "stock_deficit",
        "name",
    ] = Query(
        "expected_demand",
        description="Sort order across evaluated medicines",
    ),
    skip: int = Query(0, ge=0, description="Pagination offset"),
    limit: int = Query(50, ge=1, le=200, description="Page size limit"),
    db: Session = Depends(get_db),
) -> ForecastListResponse:
    if method == ForecastMethod.INSUFFICIENT_DATA:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="INSUFFICIENT_DATA is an output status, not a selectable forecasting method.",
        )

    all_forecasts, generated_at = evaluate_medicine_forecasts(
        db,
        lookback_days=lookback_days,
        forecast_period_days=forecast_period,
        method=method,
    )
    filtered = filter_and_sort_forecasts(
        all_forecasts,
        search=search,
        reliability=reliability,
        sort_by=sort_by,
    )
    total = len(filtered)
    paged = filtered[skip : skip + limit]
    return ForecastListResponse(
        items=paged,
        total=total,
        skip=skip,
        limit=limit,
        forecast_period_days=forecast_period,
        lookback_days=lookback_days,
        backtesting_performed=False,
        backtesting_note=BACKTESTING_NOTE,
        generated_at=generated_at,
    )


@router.get(
    "/summary",
    response_model=ForecastSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get pharmacy demand forecast summary KPIs",
    description=(
        "Returns aggregate expected 7/15/30-day demand, reliability distribution, trend counts, "
        "intermittent/spike counts, and stock-deficit summary across evaluated medicines."
    ),
)
def get_forecast_summary(
    forecast_period: int = Query(DEFAULT_FORECAST_PERIOD_DAYS, ge=1, le=90),
    lookback_days: int = Query(DEFAULT_LOOKBACK_DAYS, ge=7, le=365),
    search: Optional[str] = Query(None),
    reliability: Optional[ForecastReliability] = Query(None),
    method: ForecastMethod = Query(ForecastMethod.AUTO),
    db: Session = Depends(get_db),
) -> ForecastSummaryResponse:
    if method == ForecastMethod.INSUFFICIENT_DATA:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="INSUFFICIENT_DATA is an output status, not a selectable forecasting method.",
        )

    all_forecasts, generated_at = evaluate_medicine_forecasts(
        db,
        lookback_days=lookback_days,
        forecast_period_days=forecast_period,
        method=method,
    )
    filtered = filter_and_sort_forecasts(
        all_forecasts,
        search=search,
        reliability=reliability,
    )
    return build_forecast_summary(
        filtered,
        forecast_period_days=forecast_period,
        generated_at=generated_at,
    )


@router.get(
    "/{medicine_id}",
    response_model=MedicineForecastResponse,
    status_code=status.HTTP_200_OK,
    summary="Get demand forecast detail for a single medicine",
    description="Returns historical daily sales, statistical method comparison, reliability explanation, and forward demand projection for one medicine.",
)
def get_medicine_forecast(
    medicine_id: int,
    forecast_period: int = Query(DEFAULT_FORECAST_PERIOD_DAYS, ge=1, le=90),
    lookback_days: int = Query(DEFAULT_LOOKBACK_DAYS, ge=7, le=365),
    method: ForecastMethod = Query(ForecastMethod.AUTO),
    db: Session = Depends(get_db),
) -> MedicineForecastResponse:
    if method == ForecastMethod.INSUFFICIENT_DATA:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="INSUFFICIENT_DATA is an output status, not a selectable forecasting method.",
        )

    med = db.get(Medicine, medicine_id)
    if med is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Medicine with id {medicine_id} not found.",
        )

    results, _ = evaluate_medicine_forecasts(
        db,
        lookback_days=lookback_days,
        forecast_period_days=forecast_period,
        method=method,
        medicine_id=medicine_id,
        include_inactive=True,
    )
    if not results:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Forecast could not be computed for medicine {medicine_id}.",
        )
    return results[0]
