from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import math
from statistics import median
from typing import Dict, List, Optional, Set, Tuple
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.batch import Batch
from app.models.inventory_transaction import InventoryTransaction, TransactionType
from app.models.medicine import Medicine
from app.models.sales import SalesImportStatus, SalesInvoice
from app.schemas.forecast import (
    AbnormalSpikeDetail,
    DataCoverageMetrics,
    DemandTrend,
    ForecastDailyPoint,
    ForecastListResponse,
    ForecastMethod,
    ForecastReliability,
    ForecastSummaryResponse,
    HistoricalDailySalePoint,
    MedicineForecastResponse,
)

DEFAULT_FORECAST_PERIOD_DAYS = 15
DEFAULT_LOOKBACK_DAYS = 30
MIN_OBSERVED_DAYS_FOR_FORECAST = 7
MIN_ACTIVE_SALE_DAYS_FOR_FORECAST = 3
STORE_GAP_THRESHOLD_DAYS = 5
EXPONENTIAL_SMOOTHING_ALPHA_REGULAR = 0.30
EXPONENTIAL_SMOOTHING_ALPHA_INTERMITTENT = 0.25

BACKTESTING_NOTE = (
    "Forecasts use deterministic statistical baselines (Moving Average, Weighted Moving Average, "
    "and Simple Exponential Smoothing) computed on imported POS sales history. Formal walk-forward "
    "historical backtesting / MAPE validation has not been executed in this phase."
)

WEEKDAY_NAMES = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]


def _as_utc_date(dt: Optional[datetime], fallback: date) -> date:
    if dt is None:
        return fallback
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).date()
    return dt.astimezone(timezone.utc).date()


def _detect_store_missing_dates(
    store_sale_dates: Set[date],
    window_start: date,
    ref_date: date,
) -> Set[date]:
    """
    Identify interior blackout gaps (>= STORE_GAP_THRESHOLD_DAYS consecutive days)
    strictly bounded on both sides by store-wide sales activity where zero POS records
    exist across the entire pharmacy. These represent unrecorded/missing POS dates
    rather than genuine zero-sale trading days.
    """
    if len(store_sale_dates) < 2:
        return set()

    first_store_date = min(store_sale_dates)
    last_store_date = max(store_sale_dates)
    if (last_store_date - first_store_date).days < STORE_GAP_THRESHOLD_DAYS:
        return set()

    missing: Set[date] = set()
    streak: List[date] = []
    cursor = max(window_start, first_store_date)
    end = min(ref_date, last_store_date)

    while cursor <= end:
        if cursor not in store_sale_dates:
            streak.append(cursor)
        else:
            if len(streak) >= STORE_GAP_THRESHOLD_DAYS:
                missing.update(streak)
            streak = []
        cursor += timedelta(days=1)

    return missing


def _compute_sma(ys: List[float]) -> Optional[float]:
    if not ys:
        return None
    return sum(ys) / len(ys)


def _compute_wma(ys: List[float]) -> Optional[float]:
    if not ys:
        return None
    n = len(ys)
    denom = n * (n + 1) / 2.0
    weighted_sum = sum((idx + 1) * val for idx, val in enumerate(ys))
    return weighted_sum / denom


def _compute_ses(ys: List[float], alpha: float) -> Optional[float]:
    if not ys:
        return None
    seed_len = min(7, len(ys))
    level = sum(ys[:seed_len]) / seed_len
    for val in ys:
        level = alpha * val + (1.0 - alpha) * level
    return max(0.0, level)


def _detect_abnormal_spikes(
    observed_pairs: List[Tuple[date, int]],
) -> Tuple[List[float], List[AbnormalSpikeDetail], Set[date]]:
    """
    Detect isolated extreme single-day sales spikes and compute winsorized daily values
    so anomalous bulk events do not distort forward consumption baselines.
    """
    despiked = [float(qty) for _, qty in observed_pairs]
    pos_indices = [idx for idx, (_, qty) in enumerate(observed_pairs) if qty > 0]
    if len(pos_indices) < 5:
        return despiked, [], set()

    spikes: List[AbnormalSpikeDetail] = []
    spike_dates: Set[date] = set()

    for idx in pos_indices:
        day_date, qty = observed_pairs[idx]
        other_pos = [
            observed_pairs[j][1] for j in pos_indices if j != idx
        ]
        if not other_pos:
            continue

        med_other = float(median(other_pos))
        mean_other = sum(other_pos) / len(other_pos)
        baseline_ref = max(med_other, mean_other, 1.0)

        prev_qty = observed_pairs[idx - 1][1] if idx > 0 else 0
        next_qty = observed_pairs[idx + 1][1] if idx + 1 < len(observed_pairs) else 0
        is_isolated = prev_qty < qty * 0.5 and next_qty < qty * 0.5

        if qty >= 10 and qty >= baseline_ref * 3.0 and is_isolated:
            capped = round(baseline_ref * 1.5, 2)
            despiked[idx] = capped
            spike_dates.add(day_date)
            spikes.append(
                AbnormalSpikeDetail(
                    date=day_date,
                    quantity_sold=qty,
                    winsorized_quantity=capped,
                    ratio_to_baseline=round(qty / baseline_ref, 2),
                )
            )

    return despiked, spikes, spike_dates


def _compute_weekday_factors(
    observed_pairs: List[Tuple[date, int]],
    despiked: List[float],
) -> Tuple[Dict[int, float], Optional[str]]:
    """
    Compute normalized Mon-Sun seasonal factors when >= 14 observed days cover every
    weekday at least twice and meaningful day-of-week variation exists.
    """
    uniform = {w: 1.0 for w in range(7)}
    if len(observed_pairs) < 14:
        return uniform, None

    by_weekday: Dict[int, List[float]] = defaultdict(list)
    for (day_date, _), val in zip(observed_pairs, despiked):
        by_weekday[day_date.weekday()].append(val)

    if any(len(by_weekday[w]) < 2 for w in range(7)):
        return uniform, None

    overall_mean = sum(despiked) / len(despiked)
    if overall_mean <= 0:
        return uniform, None

    raw_factors = {
        w: max(0.65, min(1.45, (sum(by_weekday[w]) / len(by_weekday[w])) / overall_mean))
        for w in range(7)
    }
    avg_factor = sum(raw_factors.values()) / 7.0
    norm_factors = {w: raw_factors[w] / avg_factor for w in range(7)}

    min_f = min(norm_factors.values())
    max_f = max(norm_factors.values())
    if min_f <= 0 or (max_f / min_f) < 1.25:
        return uniform, None

    peak_days = [WEEKDAY_NAMES[w] for w, f in norm_factors.items() if f >= 1.15]
    note = (
        f"Weekly cycle detected: peak demand on {', '.join(peak_days)}."
        if peak_days
        else "Mild day-of-week consumption variation detected."
    )
    return norm_factors, note


def _assess_reliability(
    *,
    observed_days: int,
    active_sale_days: int,
    zero_sale_days: int,
    missing_days: int,
    coverage_percent: float,
    total_units_sold: int,
    despiked: List[float],
    spike_count: int,
) -> Tuple[ForecastReliability, str]:
    """Deterministic, clearly documented reliability classification rules."""
    if total_units_sold <= 0 or active_sale_days == 0:
        return (
            ForecastReliability.INSUFFICIENT,
            "No completed sales transactions found for this medicine in the observation window.",
        )

    if observed_days < MIN_OBSERVED_DAYS_FOR_FORECAST or active_sale_days < MIN_ACTIVE_SALE_DAYS_FOR_FORECAST:
        return (
            ForecastReliability.INSUFFICIENT,
            (
                f"Only {active_sale_days} active sale day(s) across {observed_days} observed day(s); "
                f"requires at least {MIN_ACTIVE_SALE_DAYS_FOR_FORECAST} sale days and "
                f"{MIN_OBSERVED_DAYS_FOR_FORECAST} observed days to forecast reliably."
            ),
        )

    mean_val = sum(despiked) / len(despiked)
    variance = sum((v - mean_val) ** 2 for v in despiked) / len(despiked)
    std_dev = math.sqrt(variance)
    cv = (std_dev / mean_val) if mean_val > 0 else 999.0
    zero_ratio = zero_sale_days / observed_days

    if (
        observed_days >= 21
        and active_sale_days >= 12
        and coverage_percent >= 80.0
        and missing_days <= 3
        and cv < 0.75
        and spike_count <= 1
    ):
        return (
            ForecastReliability.HIGH,
            (
                f"Strong coverage ({observed_days} observed days, {active_sale_days} active sale days, "
                f"{coverage_percent:.0f}% window coverage) with steady demand dispersion (CV={cv:.2f})."
            ),
        )

    if observed_days >= 14 and active_sale_days >= 6 and coverage_percent >= 50.0 and zero_ratio < 0.70:
        reasons: List[str] = []
        if observed_days < 21 or coverage_percent < 80.0:
            reasons.append(f"{coverage_percent:.0f}% window coverage")
        if cv >= 0.75:
            reasons.append(f"moderate-to-high variability (CV={cv:.2f})")
        if spike_count > 1:
            reasons.append(f"{spike_count} isolated sales spikes winsorized")
        detail = "; ".join(reasons) if reasons else "14+ observed days with moderate history"
        return (
            ForecastReliability.MEDIUM,
            f"Moderate reliability across {active_sale_days} sale days ({detail}).",
        )

    low_reasons: List[str] = []
    if observed_days < 14:
        low_reasons.append(f"short {observed_days}-day observed span")
    if active_sale_days < 6:
        low_reasons.append(f"only {active_sale_days} active sale day(s)")
    if zero_ratio >= 0.70:
        low_reasons.append(f"intermittent demand ({zero_sale_days}/{observed_days} zero-sale days)")
    if coverage_percent < 50.0:
        low_reasons.append(f"low data coverage ({coverage_percent:.0f}%)")
    if not low_reasons:
        low_reasons.append(f"high demand volatility (CV={cv:.2f})")

    return (
        ForecastReliability.LOW,
        f"Low reliability due to {', '.join(low_reasons)}.",
    )


def evaluate_medicine_forecasts(
    db: Session,
    *,
    reference_date: Optional[date] = None,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    forecast_period_days: int = DEFAULT_FORECAST_PERIOD_DAYS,
    method: ForecastMethod = ForecastMethod.AUTO,
    medicine_id: Optional[int] = None,
    include_inactive: bool = False,
) -> Tuple[List[MedicineForecastResponse], datetime]:
    """
    Compute deterministic, explainable demand forecasts directly from imported POS sales
    and ledger records without modifying any stock quantities.
    """
    now_utc = datetime.now(timezone.utc)
    ref_date = reference_date or now_utc.date()
    window_start = ref_date - timedelta(days=lookback_days - 1)

    med_stmt = select(Medicine).order_by(Medicine.medicine_name.asc(), Medicine.id.asc())
    if medicine_id is not None:
        med_stmt = med_stmt.where(Medicine.id == medicine_id)
    elif not include_inactive:
        med_stmt = med_stmt.where(Medicine.is_active == True)  # noqa: E712
    medicines = db.execute(med_stmt).scalars().all()

    batches = db.execute(
        select(Batch).order_by(Batch.received_date.asc(), Batch.id.asc())
    ).scalars().all()
    batches_by_med: Dict[int, List[Batch]] = defaultdict(list)
    for b in batches:
        batches_by_med[b.medicine_id].append(b)

    # Load SalesInvoices so SALES_INVOICE transactions honor actual historical POS invoice_datetime
    # and cancelled invoices are cleanly excluded.
    invoices = db.execute(select(SalesInvoice)).scalars().all()
    invoice_map: Dict[str, SalesInvoice] = {str(inv.id): inv for inv in invoices}

    tx_rows = db.execute(
        select(InventoryTransaction)
        .where(
            InventoryTransaction.transaction_type.in_(
                [TransactionType.SALE.value, TransactionType.PURCHASE.value]
            )
        )
        .order_by(InventoryTransaction.created_at.asc(), InventoryTransaction.id.asc())
    ).scalars().all()

    daily_sales_by_med: Dict[int, Dict[date, int]] = defaultdict(lambda: defaultdict(int))
    all_sale_dates_by_med: Dict[int, List[date]] = defaultdict(list)
    purchase_dates_by_med: Dict[int, List[date]] = defaultdict(list)
    store_sale_dates_in_window: Set[date] = set()

    for tx in tx_rows:
        if tx.transaction_type == TransactionType.PURCHASE.value:
            purchase_dates_by_med[tx.medicine_id].append(_as_utc_date(tx.created_at, ref_date))
            continue

        # SALE transaction
        if tx.reference_type == "SALES_INVOICE" and tx.reference_id in invoice_map:
            inv = invoice_map[tx.reference_id]
            if inv.import_status == SalesImportStatus.CANCELLED.value:
                continue
            sale_day = _as_utc_date(inv.invoice_datetime, ref_date)
        else:
            sale_day = _as_utc_date(tx.created_at, ref_date)

        all_sale_dates_by_med[tx.medicine_id].append(sale_day)
        if window_start <= sale_day <= ref_date:
            daily_sales_by_med[tx.medicine_id][sale_day] += max(0, tx.quantity)
            store_sale_dates_in_window.add(sale_day)

    store_missing_dates = _detect_store_missing_dates(
        store_sale_dates_in_window, window_start, ref_date
    )

    forecasts: List[MedicineForecastResponse] = []

    for med in medicines:
        med_batches = batches_by_med.get(med.id, [])
        available_stock = sum(
            b.current_stock for b in med_batches if b.expiry_date >= ref_date and b.current_stock > 0
        )

        activity_candidates: List[date] = []
        activity_candidates.extend(all_sale_dates_by_med.get(med.id, []))
        activity_candidates.extend(purchase_dates_by_med.get(med.id, []))
        for b in med_batches:
            activity_candidates.append(b.received_date)

        earliest_activity = min(activity_candidates) if activity_candidates else _as_utc_date(med.created_at, ref_date)
        effective_start = max(window_start, earliest_activity)

        med_daily_map = daily_sales_by_med.get(med.id, {})
        all_med_sales = all_sale_dates_by_med.get(med.id, [])
        last_sale_date = max(all_med_sales) if all_med_sales else None

        historical_series: List[HistoricalDailySalePoint] = []
        observed_pairs: List[Tuple[date, int]] = []

        cursor = window_start
        while cursor <= ref_date:
            qty = med_daily_map.get(cursor, 0)
            is_pre_activity = cursor < effective_start
            is_store_blackout = (cursor in store_missing_dates) and (cursor not in med_daily_map)
            is_missing = is_pre_activity or is_store_blackout

            if not is_missing:
                observed_pairs.append((cursor, qty))

            historical_series.append(
                HistoricalDailySalePoint(
                    date=cursor,
                    quantity_sold=qty,
                    is_missing_day=is_missing,
                    is_spike=False,
                )
            )
            cursor += timedelta(days=1)

        observed_days = len(observed_pairs)
        active_sale_days = sum(1 for _, q in observed_pairs if q > 0)
        zero_sale_days = sum(1 for _, q in observed_pairs if q == 0)
        missing_days = lookback_days - observed_days
        coverage_pct = round((observed_days / lookback_days) * 100.0, 1) if lookback_days > 0 else 0.0
        total_units_sold = sum(q for _, q in observed_pairs)
        is_intermittent = (
            active_sale_days >= MIN_ACTIVE_SALE_DAYS_FOR_FORECAST
            and observed_days > 0
            and (zero_sale_days / observed_days) >= 0.50
        )

        despiked, spikes, spike_dates = _detect_abnormal_spikes(observed_pairs)
        for pt in historical_series:
            if pt.date in spike_dates:
                pt.is_spike = True

        raw_avg_daily = (
            round(total_units_sold / observed_days, 2)
            if observed_days > 0 and total_units_sold > 0
            else (0.0 if observed_days > 0 and all_med_sales else None)
        )
        despiked_avg_daily = (
            round(sum(despiked) / observed_days, 2)
            if observed_days > 0 and total_units_sold > 0
            else (0.0 if observed_days > 0 and all_med_sales else None)
        )

        reliability, reliability_reason = _assess_reliability(
            observed_days=observed_days,
            active_sale_days=active_sale_days,
            zero_sale_days=zero_sale_days,
            missing_days=missing_days,
            coverage_percent=coverage_pct,
            total_units_sold=total_units_sold,
            despiked=despiked,
            spike_count=len(spikes),
        )

        # Short-term trend calculation (requires >= 14 observed days for 7d vs prior baseline)
        demand_trend = DemandTrend.INSUFFICIENT_DATA
        trend_change_pct: Optional[float] = None
        if reliability != ForecastReliability.INSUFFICIENT and observed_days >= 14:
            recent_7 = despiked[-7:]
            prior = despiked[:-7]
            recent_avg = sum(recent_7) / len(recent_7)
            prior_avg = sum(prior) / len(prior)
            if prior_avg > 0:
                trend_change_pct = round(((recent_avg - prior_avg) / prior_avg) * 100.0, 1)
                if trend_change_pct >= 15.0:
                    demand_trend = DemandTrend.RISING
                elif trend_change_pct <= -15.0:
                    demand_trend = DemandTrend.DECLINING
                else:
                    demand_trend = DemandTrend.STABLE
            elif recent_avg > 0:
                trend_change_pct = 100.0
                demand_trend = DemandTrend.RISING
            else:
                trend_change_pct = 0.0
                demand_trend = DemandTrend.STABLE
        elif reliability != ForecastReliability.INSUFFICIENT:
            demand_trend = DemandTrend.STABLE

        # Trailing consecutive zero-sales days at the end of observation window
        trailing_zeros = 0
        for _, q in reversed(observed_pairs):
            if q == 0:
                trailing_zeros += 1
            else:
                break

        sma_daily = _compute_sma(despiked)
        wma_daily = _compute_wma(despiked)
        ses_alpha = (
            EXPONENTIAL_SMOOTHING_ALPHA_INTERMITTENT
            if is_intermittent
            else EXPONENTIAL_SMOOTHING_ALPHA_REGULAR
        )
        ses_daily = _compute_ses(despiked, ses_alpha)

        coverage = DataCoverageMetrics(
            lookback_days=lookback_days,
            observed_days=observed_days,
            active_sale_days=active_sale_days,
            zero_sale_days=zero_sale_days,
            missing_days=missing_days,
            coverage_percent=coverage_pct,
            first_activity_date=earliest_activity if activity_candidates else None,
            last_sale_date=last_sale_date,
            is_intermittent=is_intermittent,
        )

        if reliability == ForecastReliability.INSUFFICIENT:
            explanation = (
                f"Forecast withheld for '{med.medicine_name}': {reliability_reason} "
                "Import additional daily POS sales history before relying on automated demand projections."
            )
            forecasts.append(
                MedicineForecastResponse(
                    medicine_id=med.id,
                    medicine_name=med.medicine_name,
                    brand_name=med.brand_name,
                    generic_name=med.generic_name,
                    category=med.category,
                    unit=med.unit,
                    current_available_stock=available_stock,
                    reorder_level=med.reorder_level,
                    forecast_period_days=forecast_period_days,
                    forecast_available=False,
                    forecasted_quantity=None,
                    expected_7d_demand=None,
                    expected_15d_demand=None,
                    expected_30d_demand=None,
                    historical_avg_daily_sales=despiked_avg_daily,
                    raw_avg_daily_sales=raw_avg_daily,
                    total_units_sold_in_window=total_units_sold,
                    forecasting_method=ForecastMethod.INSUFFICIENT_DATA,
                    method_estimates_daily={
                        "moving_average": None,
                        "weighted_moving_average": None,
                        "exponential_smoothing": None,
                    },
                    data_coverage=coverage,
                    reliability=reliability,
                    reliability_reason=reliability_reason,
                    demand_trend=DemandTrend.INSUFFICIENT_DATA,
                    trend_change_percent=None,
                    weekly_pattern_note=None,
                    abnormal_spikes=spikes,
                    explanation=explanation,
                    historical_series=historical_series,
                    forecast_series=[],
                    generated_at=now_utc,
                )
            )
            continue

        # Select statistical method
        if method == ForecastMethod.AUTO:
            if is_intermittent or trailing_zeros >= 5:
                chosen_method = ForecastMethod.EXPONENTIAL_SMOOTHING
            elif demand_trend in (DemandTrend.RISING, DemandTrend.DECLINING):
                chosen_method = ForecastMethod.WEIGHTED_MOVING_AVERAGE
            else:
                chosen_method = ForecastMethod.MOVING_AVERAGE
        else:
            chosen_method = method

        if chosen_method == ForecastMethod.WEIGHTED_MOVING_AVERAGE:
            base_daily = wma_daily or 0.0
        elif chosen_method == ForecastMethod.EXPONENTIAL_SMOOTHING:
            base_daily = ses_daily or 0.0
        else:
            chosen_method = ForecastMethod.MOVING_AVERAGE
            base_daily = sma_daily or 0.0

        weekday_factors, weekly_note = _compute_weekday_factors(observed_pairs, despiked)

        horizon = max(30, forecast_period_days)
        future_horizon: List[ForecastDailyPoint] = []
        for offset in range(1, horizon + 1):
            f_date = ref_date + timedelta(days=offset)
            f_qty = round(max(0.0, base_daily * weekday_factors[f_date.weekday()]), 2)
            future_horizon.append(ForecastDailyPoint(date=f_date, predicted_quantity=f_qty))

        exp_7d = round(sum(p.predicted_quantity for p in future_horizon[:7]), 1)
        exp_15d = round(sum(p.predicted_quantity for p in future_horizon[:15]), 1)
        exp_30d = round(sum(p.predicted_quantity for p in future_horizon[:30]), 1)

        if forecast_period_days == 7:
            selected_total = exp_7d
        elif forecast_period_days == 15:
            selected_total = exp_15d
        elif forecast_period_days == 30:
            selected_total = exp_30d
        else:
            selected_total = round(
                sum(p.predicted_quantity for p in future_horizon[:forecast_period_days]), 1
            )

        forecast_slice = future_horizon[:forecast_period_days]

        method_label = chosen_method.value.replace("_", " ").title()
        explanation_parts = [
            f"{method_label} projected {base_daily:.2f} {med.unit}/day across {observed_days} observed day(s) "
            f"({active_sale_days} active sale days, {zero_sale_days} zero-sale days"
            + (f", {missing_days} unrecorded/pre-stock day(s) excluded" if missing_days > 0 else "")
            + ")."
        ]
        if spikes:
            explanation_parts.append(
                f"{len(spikes)} isolated sales spike(s) winsorized to limit outlier distortion."
            )
        if trailing_zeros >= 5:
            explanation_parts.append(
                f"Recent slowdown observed ({trailing_zeros} consecutive trailing zero-sale days)."
            )
        if weekly_note:
            explanation_parts.append(weekly_note)
        if trend_change_pct is not None and demand_trend != DemandTrend.STABLE:
            explanation_parts.append(
                f"Short-term trend is {demand_trend.value} ({trend_change_pct:+.1f}% vs prior days)."
            )

        forecasts.append(
            MedicineForecastResponse(
                medicine_id=med.id,
                medicine_name=med.medicine_name,
                brand_name=med.brand_name,
                generic_name=med.generic_name,
                category=med.category,
                unit=med.unit,
                current_available_stock=available_stock,
                reorder_level=med.reorder_level,
                forecast_period_days=forecast_period_days,
                forecast_available=True,
                forecasted_quantity=selected_total,
                expected_7d_demand=exp_7d,
                expected_15d_demand=exp_15d,
                expected_30d_demand=exp_30d,
                historical_avg_daily_sales=despiked_avg_daily,
                raw_avg_daily_sales=raw_avg_daily,
                total_units_sold_in_window=total_units_sold,
                forecasting_method=chosen_method,
                method_estimates_daily={
                    "moving_average": round(sma_daily, 2) if sma_daily is not None else None,
                    "weighted_moving_average": round(wma_daily, 2) if wma_daily is not None else None,
                    "exponential_smoothing": round(ses_daily, 2) if ses_daily is not None else None,
                },
                data_coverage=coverage,
                reliability=reliability,
                reliability_reason=reliability_reason,
                demand_trend=demand_trend,
                trend_change_percent=trend_change_pct,
                weekly_pattern_note=weekly_note,
                abnormal_spikes=spikes,
                explanation=" ".join(explanation_parts),
                historical_series=historical_series,
                forecast_series=forecast_slice,
                generated_at=now_utc,
            )
        )

    return forecasts, now_utc


def filter_and_sort_forecasts(
    forecasts: List[MedicineForecastResponse],
    *,
    search: Optional[str] = None,
    reliability: Optional[ForecastReliability] = None,
    sort_by: str = "expected_demand",
) -> List[MedicineForecastResponse]:
    """Apply search, reliability filter, and deterministic sorting."""
    result = forecasts
    if search and search.strip():
        q = search.strip().lower()
        result = [
            f
            for f in result
            if q in f.medicine_name.lower()
            or (f.brand_name and q in f.brand_name.lower())
            or (f.generic_name and q in f.generic_name.lower())
            or (f.category and q in f.category.lower())
        ]

    if reliability is not None:
        result = [f for f in result if f.reliability == reliability]

    if sort_by == "expected_demand_asc":
        result = sorted(
            result,
            key=lambda f: (
                f.forecasted_quantity is None,
                f.forecasted_quantity if f.forecasted_quantity is not None else 0.0,
                f.medicine_name.lower(),
            ),
        )
    elif sort_by == "historical_avg":
        result = sorted(
            result,
            key=lambda f: (
                f.historical_avg_daily_sales is None,
                -(f.historical_avg_daily_sales or 0.0),
                f.medicine_name.lower(),
            ),
        )
    elif sort_by == "stock_deficit":
        result = sorted(
            result,
            key=lambda f: (
                f.forecasted_quantity is None,
                -(
                    max(0.0, (f.forecasted_quantity or 0.0) - f.current_available_stock)
                    if f.forecasted_quantity is not None
                    else -1.0
                ),
                f.medicine_name.lower(),
            ),
        )
    elif sort_by == "name":
        result = sorted(result, key=lambda f: f.medicine_name.lower())
    else:
        # Default: expected_demand descending (forecastable items first)
        result = sorted(
            result,
            key=lambda f: (
                not f.forecast_available,
                -(f.forecasted_quantity or 0.0),
                f.medicine_name.lower(),
            ),
        )

    return result


def build_forecast_summary(
    forecasts: List[MedicineForecastResponse],
    *,
    forecast_period_days: int,
    generated_at: datetime,
) -> ForecastSummaryResponse:
    """Aggregate summary counts and horizon totals across evaluated medicines."""
    by_reliability: Dict[str, int] = {r.value: 0 for r in ForecastReliability}
    by_trend: Dict[str, int] = {t.value: 0 for t in DemandTrend}

    forecastable = 0
    insufficient = 0
    total_7d = 0.0
    total_15d = 0.0
    total_30d = 0.0
    total_selected = 0.0
    intermittent_count = 0
    spike_count = 0
    deficit_count = 0

    for f in forecasts:
        by_reliability[f.reliability.value] = by_reliability.get(f.reliability.value, 0) + 1
        by_trend[f.demand_trend.value] = by_trend.get(f.demand_trend.value, 0) + 1

        if f.data_coverage.is_intermittent:
            intermittent_count += 1
        if f.abnormal_spikes:
            spike_count += 1

        if f.forecast_available:
            forecastable += 1
            total_7d += f.expected_7d_demand or 0.0
            total_15d += f.expected_15d_demand or 0.0
            total_30d += f.expected_30d_demand or 0.0
            total_selected += f.forecasted_quantity or 0.0
            if (f.forecasted_quantity or 0.0) > f.current_available_stock:
                deficit_count += 1
        else:
            insufficient += 1

    return ForecastSummaryResponse(
        total_medicines_evaluated=len(forecasts),
        forecastable_medicines=forecastable,
        insufficient_data_count=insufficient,
        total_expected_7d_demand=round(total_7d, 1),
        total_expected_15d_demand=round(total_15d, 1),
        total_expected_30d_demand=round(total_30d, 1),
        forecast_period_days=forecast_period_days,
        total_expected_period_demand=round(total_selected, 1),
        by_reliability=by_reliability,
        by_trend=by_trend,
        intermittent_medicines_count=intermittent_count,
        spike_affected_medicines_count=spike_count,
        medicines_with_stock_deficit=deficit_count,
        backtesting_performed=False,
        backtesting_note=BACKTESTING_NOTE,
        generated_at=generated_at,
    )
