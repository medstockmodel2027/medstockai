from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Dict, List, Optional, Tuple
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.batch import Batch
from app.models.medicine import Medicine
from app.models.purchase import ImportStatus, PurchaseInvoice, PurchaseInvoiceLine
from app.schemas.forecast import ForecastMethod, ForecastReliability, MedicineForecastResponse
from app.schemas.purchase_recommendation import (
    PurchaseRecommendationItem,
    PurchaseRecommendationSummaryResponse,
    RecommendationUrgency,
)
from app.schemas.risk import RiskCategory, RiskItemResponse, RiskSeverity
from app.services.forecast_engine import evaluate_medicine_forecasts
from app.services.risk_engine import evaluate_pharmacy_risks

DEFAULT_PLANNING_HORIZON_DAYS = 15
DEFAULT_LEAD_TIME_DAYS = 3
DEFAULT_SAFETY_STOCK_DAYS = 3
DEFAULT_NEAR_EXPIRY_DAYS = 30
DEFAULT_LOOKBACK_DAYS = 30

ADVISORY_NOTE = (
    "Recommendations are advisory decision-support proposals based on live inventory, "
    "incoming pending orders, forecast demand, and risk signals. No purchase orders are "
    "submitted or inventory quantities altered automatically."
)

URGENCY_SORT_RANK = {
    RecommendationUrgency.URGENT: 0,
    RecommendationUrgency.PURCHASE_SOON: 1,
    RecommendationUrgency.NORMAL: 2,
    RecommendationUrgency.REVIEW_DATA: 3,
    RecommendationUrgency.NO_PURCHASE_REQUIRED: 4,
}

SEVERITY_RANK = {
    "CRITICAL": 4,
    "HIGH": 3,
    "MEDIUM": 2,
    "LOW": 1,
    "NONE": 0,
}


def _money(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _round_to_pack_size(raw_qty: float, pack_size: int) -> int:
    if raw_qty <= 0:
        return 0
    step = max(1, pack_size)
    base = math.ceil(raw_qty)
    return ((base + step - 1) // step) * step


def _compute_likely_to_expire_before_sale(
    usable_batches: List[Batch],
    *,
    ref_date: date,
    planning_horizon_days: int,
    avg_daily: float,
) -> int:
    """
    Estimate usable units in batches expiring before `planning_horizon_days` that cannot
    be realistically dispensed at `avg_daily` before their expiry date (FEFO order).
    """
    if planning_horizon_days <= 0 or avg_daily <= 0:
        return 0

    unconsumable = 0
    consumed_so_far = 0.0
    ordered = sorted(usable_batches, key=lambda b: (b.expiry_date, b.id))

    for batch in ordered:
        days_left = (batch.expiry_date - ref_date).days
        if days_left < planning_horizon_days:
            # Cumulative sales capacity before this batch expires (at least today if days_left == 0)
            total_sell_capacity_by_exp = max(0, days_left + 1) * avg_daily
            remaining_capacity = max(0.0, total_sell_capacity_by_exp - consumed_so_far)
            sellable_units = min(float(batch.current_stock), math.floor(remaining_capacity + 1e-9))
            expired_unused = max(0, batch.current_stock - int(sellable_units))
            unconsumable += expired_unused
            consumed_so_far += sellable_units
        else:
            break

    return unconsumable


def evaluate_purchase_recommendations(
    db: Session,
    *,
    reference_date: Optional[date] = None,
    planning_horizon_days: int = DEFAULT_PLANNING_HORIZON_DAYS,
    default_lead_time_days: int = DEFAULT_LEAD_TIME_DAYS,
    safety_stock_days: int = DEFAULT_SAFETY_STOCK_DAYS,
    near_expiry_days: int = DEFAULT_NEAR_EXPIRY_DAYS,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    medicine_id: Optional[int] = None,
) -> Tuple[List[PurchaseRecommendationItem], datetime]:
    """
    Deterministic, read-only purchase recommendation engine built on top of Medicine Master,
    Batch stock & expiry, Pending Purchase Orders, Risk Detection Engine, and Demand Forecast Engine.
    """
    now_utc = datetime.now(timezone.utc)
    ref_date = reference_date or now_utc.date()

    med_stmt = select(Medicine).order_by(Medicine.medicine_name.asc(), Medicine.id.asc())
    if medicine_id is not None:
        med_stmt = med_stmt.where(Medicine.id == medicine_id)
    else:
        med_stmt = med_stmt.where(Medicine.is_active == True)  # noqa: E712
    medicines = db.execute(med_stmt).scalars().all()

    batches = db.execute(
        select(Batch).order_by(Batch.received_date.asc(), Batch.id.asc())
    ).scalars().all()
    batches_by_med: Dict[int, List[Batch]] = defaultdict(list)
    for b in batches:
        batches_by_med[b.medicine_id].append(b)

    # Query PurchaseInvoices & lines for incoming PENDING orders + latest supplier/price fallback
    purchase_lines = db.execute(
        select(PurchaseInvoiceLine, PurchaseInvoice)
        .join(PurchaseInvoice, PurchaseInvoiceLine.purchase_invoice_id == PurchaseInvoice.id)
        .order_by(PurchaseInvoice.invoice_date.asc(), PurchaseInvoiceLine.id.asc())
    ).all()

    incoming_qty_by_med: Dict[int, int] = defaultdict(int)
    latest_po_supplier_by_med: Dict[int, str] = {}
    latest_po_cost_by_med: Dict[int, Decimal] = {}

    for line, inv in purchase_lines:
        if inv.import_status == ImportStatus.PENDING.value:
            incoming_qty_by_med[line.medicine_id] += max(
                0, line.quantity_purchased + line.free_quantity
            )
        if inv.import_status != ImportStatus.FAILED.value:
            if inv.supplier_name:
                latest_po_supplier_by_med[line.medicine_id] = inv.supplier_name
            if line.purchase_price is not None and line.purchase_price > 0:
                latest_po_cost_by_med[line.medicine_id] = line.purchase_price

    # Reuse Demand Forecast Engine
    forecast_list, _ = evaluate_medicine_forecasts(
        db,
        reference_date=ref_date,
        lookback_days=lookback_days,
        forecast_period_days=planning_horizon_days,
        method=ForecastMethod.AUTO,
        medicine_id=medicine_id,
        include_inactive=medicine_id is not None,
    )
    forecast_by_med: Dict[int, MedicineForecastResponse] = {
        f.medicine_id: f for f in forecast_list
    }

    # Reuse Risk Detection Engine
    all_risks, _, _ = evaluate_pharmacy_risks(
        db,
        reference_date=ref_date,
        expiry_days=max(near_expiry_days, 30),
        sales_lookback_days=lookback_days,
    )
    risks_by_med: Dict[int, List[RiskItemResponse]] = defaultdict(list)
    for r in all_risks:
        risks_by_med[r.medicine_id].append(r)

    recommendations: List[PurchaseRecommendationItem] = []

    for med in medicines:
        med_batches = batches_by_med.get(med.id, [])
        usable_batches = [
            b for b in med_batches if b.expiry_date >= ref_date and b.current_stock > 0
        ]
        expired_batches = [
            b for b in med_batches if b.expiry_date < ref_date and b.current_stock > 0
        ]

        current_usable_stock = sum(b.current_stock for b in usable_batches)
        expired_stock = sum(b.current_stock for b in expired_batches)
        near_expiry_stock = sum(
            b.current_stock
            for b in usable_batches
            if (b.expiry_date - ref_date).days <= near_expiry_days
        )
        incoming_stock = incoming_qty_by_med.get(med.id, 0)

        forecast = forecast_by_med.get(med.id)
        med_risks = risks_by_med.get(med.id, [])
        dead_stock_risk = next(
            (r for r in med_risks if r.category == RiskCategory.DEAD_STOCK), None
        )

        # Highest risk severity on this medicine
        highest_risk_level = "NONE"
        for r in med_risks:
            sev_val = r.severity.value if isinstance(r.severity, RiskSeverity) else str(r.severity)
            if SEVERITY_RANK.get(sev_val, 0) > SEVERITY_RANK.get(highest_risk_level, 0):
                highest_risk_level = sev_val

        # Supplier name resolution
        supplier_name: Optional[str] = None
        supplier_source = "UNAVAILABLE"
        if med.preferred_supplier and med.preferred_supplier.strip():
            supplier_name = med.preferred_supplier.strip()
            supplier_source = "MEDICINE_MASTER"
        elif med.id in latest_po_supplier_by_med:
            supplier_name = latest_po_supplier_by_med[med.id]
            supplier_source = "PURCHASE_HISTORY"
        else:
            batch_suppliers = [b.supplier_name for b in med_batches if b.supplier_name]
            if batch_suppliers:
                supplier_name = batch_suppliers[-1]
                supplier_source = "BATCH_HISTORY"

        # Lead time transparency
        if med.supplier_lead_time_days is not None:
            lead_time_days = med.supplier_lead_time_days
            lead_time_is_default = False
            lead_time_source = "MEDICINE_MASTER"
        else:
            lead_time_days = default_lead_time_days
            lead_time_is_default = True
            lead_time_source = "CONFIGURABLE_DEFAULT"

        # Unit cost resolution (never invent cost if missing)
        unit_cost: Optional[Decimal] = None
        if med_batches:
            priced = [b.purchase_price for b in med_batches if b.purchase_price is not None and b.purchase_price > 0]
            if priced:
                unit_cost = priced[-1]
        if unit_cost is None and med.id in latest_po_cost_by_med:
            unit_cost = latest_po_cost_by_med[med.id]
        cost_available = unit_cost is not None

        avg_daily = (
            forecast.historical_avg_daily_sales
            if forecast and forecast.forecast_available and forecast.historical_avg_daily_sales is not None
            else None
        )
        expected_demand = (
            forecast.forecasted_quantity
            if forecast and forecast.forecast_available
            else None
        )
        forecast_reliability = (
            forecast.reliability.value if forecast else ForecastReliability.INSUFFICIENT.value
        )
        forecasting_method = (
            forecast.forecasting_method.value if forecast else ForecastMethod.INSUFFICIENT_DATA.value
        )

        # Near-expiry unconsumable loss adjustment
        likely_to_expire = _compute_likely_to_expire_before_sale(
            usable_batches,
            ref_date=ref_date,
            planning_horizon_days=planning_horizon_days,
            avg_daily=avg_daily or 0.0,
        )
        effective_available_stock = max(0, current_usable_stock - likely_to_expire) + incoming_stock

        missing_flags: List[str] = []
        warnings: List[str] = []
        if lead_time_is_default:
            missing_flags.append("MISSING_SUPPLIER_LEAD_TIME")
            warnings.append(
                f"Supplier lead time not configured; using default {lead_time_days} day(s)."
            )
        if not supplier_name:
            missing_flags.append("MISSING_SUPPLIER")
        if not cost_available:
            missing_flags.append("MISSING_PURCHASE_COST")
        if expired_stock > 0:
            missing_flags.append("EXPIRED_STOCK_EXCLUDED")
            warnings.append(
                f"{expired_stock} expired {med.unit}(s) excluded from usable stock."
            )
        if near_expiry_stock > 0:
            missing_flags.append("NEAR_EXPIRY_STOCK")
            if likely_to_expire > 0:
                warnings.append(
                    f"{near_expiry_stock} near-expiry {med.unit}(s) in stock; est. {likely_to_expire} may expire before sale."
                )
            else:
                warnings.append(
                    f"{near_expiry_stock} {med.unit}(s) expire within {near_expiry_days} days; prioritize FEFO dispensing."
                )

        pack_size = max(1, med.pack_size or 1)
        is_dead_stock = dead_stock_risk is not None or (
            forecast is not None
            and forecast.total_units_sold_in_window == 0
            and current_usable_stock > 0
            and not med.is_active
        )
        is_overstock = False
        manual_rule_applied = False

        # Core Decision Logic
        # Inactive medicines are never recommended for purchase
        if not med.is_active:
            safety_stock = 0.0
            lead_time_demand = 0.0
            reorder_point = float(med.reorder_level)
            target_stock = float(med.reorder_level)
            raw_qty = 0.0
            suggested_qty = 0
            urgency = RecommendationUrgency.NO_PURCHASE_REQUIRED
            timing = "Do not reorder (inactive SKU)"
            explanation = (
                f"'{med.medicine_name}' is marked inactive in Medicine Master; purchasing is disabled."
            )

        # Case 1: Dead stock detected -> suppress reorder and warn
        elif dead_stock_risk is not None:
            safety_stock = 0.0
            lead_time_demand = 0.0
            reorder_point = float(med.reorder_level)
            target_stock = float(med.reorder_level)
            raw_qty = 0.0
            suggested_qty = 0
            urgency = RecommendationUrgency.NO_PURCHASE_REQUIRED
            timing = "Hold purchasing (dead stock)"
            is_dead_stock = True
            warnings.append(
                f"Dead stock alert: {dead_stock_risk.explanation}"
            )
            explanation = (
                f"Purchase suppressed for '{med.medicine_name}' because usable stock ({current_usable_stock} {med.unit}) "
                f"is flagged as dead stock ({dead_stock_risk.metadata.get('days_without_sales', '30+')} days without sales)."
            )

        # Case 2: Insufficient forecast history
        elif not forecast or not forecast.forecast_available or avg_daily is None or expected_demand is None:
            missing_flags.append("INSUFFICIENT_SALES_HISTORY")
            safety_stock = 0.0
            lead_time_demand = 0.0
            reorder_point = float(med.reorder_level)
            target_stock = float(med.max_stock_level) if med.max_stock_level else float(med.reorder_level)

            if med.reorder_level > 0 and effective_available_stock < med.reorder_level:
                # Explicit manual reorder rule fallback
                manual_rule_applied = True
                raw_qty = max(0.0, target_stock - effective_available_stock)
                suggested_qty = _round_to_pack_size(raw_qty, pack_size)
                urgency = (
                    RecommendationUrgency.URGENT
                    if current_usable_stock == 0
                    else RecommendationUrgency.PURCHASE_SOON
                )
                timing = "Order now (manual reorder rule)" if current_usable_stock == 0 else "Review & order soon (manual rule)"
                warnings.append(
                    "Forecast history insufficient; quantity derived from configured manual reorder rule."
                )
                explanation = (
                    f"Insufficient sales history ({forecast.reliability_reason if forecast else 'no history'}), "
                    f"but effective stock ({effective_available_stock}) is below configured minimum reorder level ({med.reorder_level}). "
                    f"Suggesting {suggested_qty} {med.unit} via manual threshold (target={int(target_stock)}, pack={pack_size})."
                )
            else:
                raw_qty = 0.0
                suggested_qty = 0
                urgency = RecommendationUrgency.REVIEW_DATA
                timing = "Import POS sales history before ordering"
                explanation = (
                    f"No automatic reorder recommended for '{med.medicine_name}': sales history is insufficient "
                    f"and effective stock ({effective_available_stock} {med.unit}) satisfies configured minimum ({med.reorder_level})."
                )

        # Case 3: Forecast available with zero expected demand
        elif expected_demand <= 0 or avg_daily <= 0:
            safety_stock = 0.0
            lead_time_demand = 0.0
            reorder_point = float(med.reorder_level)
            target_stock = float(med.reorder_level)
            raw_qty = 0.0
            suggested_qty = 0
            urgency = RecommendationUrgency.NO_PURCHASE_REQUIRED
            timing = "No order needed (zero forecasted demand)"
            if current_usable_stock > 0:
                is_dead_stock = True
            explanation = (
                f"Forecasted {planning_horizon_days}-day demand is 0 units with {effective_available_stock} {med.unit} "
                f"available; no purchase required."
            )

        # Case 4: Full statistical forecast-driven replenishment math
        else:
            safety_stock = round(avg_daily * safety_stock_days, 1)
            lead_time_demand = round(avg_daily * lead_time_days, 1)
            reorder_point = round(max(lead_time_demand + safety_stock, float(med.reorder_level)), 1)

            raw_target = expected_demand + safety_stock
            if med.max_stock_level is not None and med.max_stock_level > 0:
                if effective_available_stock > med.max_stock_level:
                    is_overstock = True
                target_stock = round(min(raw_target, float(med.max_stock_level)), 1)
            else:
                target_stock = round(raw_target, 1)

            # Overstock check when stock vastly exceeds planning + safety requirement (>= 1.5x or >= 45d cover)
            if not is_overstock and effective_available_stock > max(raw_target * 1.5, avg_daily * 45):
                is_overstock = True

            raw_qty = max(0.0, round(target_stock - effective_available_stock, 2))
            suggested_qty = _round_to_pack_size(raw_qty, pack_size) if raw_qty > 0 else 0

            if is_overstock:
                raw_qty = 0.0
                suggested_qty = 0
                urgency = RecommendationUrgency.NO_PURCHASE_REQUIRED
                timing = "Do not reorder (overstocked)"
                warnings.append(
                    f"Overstock detected: effective stock ({effective_available_stock} {med.unit}) exceeds "
                    + (
                        f"configured max stock ({med.max_stock_level})."
                        if med.max_stock_level
                        else f"target stock ({target_stock})."
                    )
                )
                explanation = (
                    f"'{med.medicine_name}' is overstocked ({effective_available_stock} {med.unit} available vs "
                    f"{expected_demand} expected in {planning_horizon_days}d). Pause reordering."
                )
            elif suggested_qty == 0:
                urgency = RecommendationUrgency.NO_PURCHASE_REQUIRED
                timing = "Sufficient stock available"
                explanation = (
                    f"Effective available stock ({effective_available_stock} {med.unit}"
                    + (f", incl. {incoming_stock} incoming" if incoming_stock > 0 else "")
                    + f") already covers target stock ({target_stock}) and reorder point ({reorder_point})."
                )
            else:
                days_of_supply = effective_available_stock / avg_daily if avg_daily > 0 else 999.0
                if current_usable_stock == 0 or effective_available_stock <= lead_time_demand or days_of_supply <= lead_time_days:
                    urgency = RecommendationUrgency.URGENT
                    timing = "Order immediately (stockout risk within lead time)"
                elif effective_available_stock <= reorder_point:
                    urgency = RecommendationUrgency.PURCHASE_SOON
                    timing = f"Order within {max(1, min(3, lead_time_days))} days (at/below reorder point)"
                else:
                    urgency = RecommendationUrgency.NORMAL
                    timing = "Include in next scheduled supplier PO"

                pack_note = (
                    f" Rounded up to pack size of {pack_size}." if pack_size > 1 and suggested_qty != math.ceil(raw_qty) else ""
                )
                incoming_note = f", plus {incoming_stock} incoming PO" if incoming_stock > 0 else ""
                lead_note = (
                    f"default {lead_time_days}d lead time"
                    if lead_time_is_default
                    else f"{lead_time_days}d supplier lead time"
                )
                explanation = (
                    f"Expected {planning_horizon_days}-day demand is {expected_demand} {med.unit} ({avg_daily}/day) with "
                    f"safety stock {safety_stock} ({lead_note}; ROP={reorder_point}, Target={target_stock}). "
                    f"Usable stock is {current_usable_stock}"
                    + (f" (-{likely_to_expire} likely to expire)" if likely_to_expire > 0 else "")
                    + f"{incoming_note}, giving deficit {raw_qty:.1f} -> suggest {suggested_qty} {med.unit}.{pack_note}"
                )

        est_cost = (
            _money(Decimal(suggested_qty) * unit_cost)
            if unit_cost is not None
            else None
        )

        recommendations.append(
            PurchaseRecommendationItem(
                medicine_id=med.id,
                medicine_name=med.medicine_name,
                brand_name=med.brand_name,
                generic_name=med.generic_name,
                category=med.category,
                unit=med.unit,
                current_usable_stock=current_usable_stock,
                expired_stock=expired_stock,
                near_expiry_stock=near_expiry_stock,
                incoming_stock=incoming_stock,
                likely_to_expire_units=likely_to_expire,
                effective_available_stock=effective_available_stock,
                reorder_level=med.reorder_level,
                max_stock_level=med.max_stock_level,
                pack_size=pack_size,
                planning_horizon_days=planning_horizon_days,
                average_daily_demand=avg_daily,
                expected_demand=expected_demand,
                expected_7d_demand=forecast.expected_7d_demand if forecast else None,
                expected_15d_demand=forecast.expected_15d_demand if forecast else None,
                expected_30d_demand=forecast.expected_30d_demand if forecast else None,
                forecast_reliability=forecast_reliability,
                forecasting_method=forecasting_method,
                supplier_name=supplier_name,
                supplier_source=supplier_source,
                supplier_lead_time_days=lead_time_days,
                lead_time_is_default=lead_time_is_default,
                lead_time_source=lead_time_source,
                safety_stock=safety_stock,
                lead_time_demand=lead_time_demand,
                reorder_point=reorder_point,
                target_stock=target_stock,
                raw_recommended_quantity=raw_qty,
                suggested_purchase_quantity=suggested_qty,
                unit_cost=_money(unit_cost) if unit_cost is not None else None,
                estimated_purchase_cost=est_cost,
                cost_available=cost_available,
                urgency=urgency,
                risk_level=highest_risk_level,
                recommended_timing=timing,
                is_dead_stock=is_dead_stock,
                is_overstock=is_overstock,
                manual_rule_applied=manual_rule_applied,
                missing_data_flags=missing_flags,
                warnings=warnings,
                explanation=explanation,
                generated_at=now_utc,
            )
        )

    recommendations.sort(
        key=lambda item: (
            URGENCY_SORT_RANK.get(item.urgency, 99),
            -float(item.estimated_purchase_cost or Decimal("0")),
            -item.suggested_purchase_quantity,
            item.medicine_name.lower(),
        )
    )
    return recommendations, now_utc


def filter_purchase_recommendations(
    items: List[PurchaseRecommendationItem],
    *,
    urgency: Optional[RecommendationUrgency] = None,
    medicine_id: Optional[int] = None,
    supplier: Optional[str] = None,
    min_estimated_value: Optional[Decimal] = None,
    max_estimated_value: Optional[Decimal] = None,
) -> List[PurchaseRecommendationItem]:
    """Filter evaluated recommendations without recalculating business logic."""
    result = items
    if urgency is not None:
        result = [i for i in result if i.urgency == urgency]
    if medicine_id is not None:
        result = [i for i in result if i.medicine_id == medicine_id]
    if supplier and supplier.strip():
        q = supplier.strip().lower()
        result = [i for i in result if i.supplier_name and q in i.supplier_name.lower()]
    if min_estimated_value is not None:
        result = [
            i
            for i in result
            if i.estimated_purchase_cost is not None
            and i.estimated_purchase_cost >= min_estimated_value
        ]
    if max_estimated_value is not None:
        result = [
            i
            for i in result
            if i.estimated_purchase_cost is not None
            and i.estimated_purchase_cost <= max_estimated_value
        ]
    return result


def build_purchase_recommendation_summary(
    items: List[PurchaseRecommendationItem],
    *,
    planning_horizon_days: int,
    default_lead_time_days: int,
    safety_stock_days: int,
    near_expiry_days: int,
    generated_at: datetime,
) -> PurchaseRecommendationSummaryResponse:
    """Aggregate KPI counts and spend estimate across recommendations."""
    by_urgency: Dict[str, int] = {u.value: 0 for u in RecommendationUrgency}
    total_units = 0
    total_value = Decimal("0.00")
    requiring_purchase = 0
    dead_stock_count = 0
    overstock_count = 0
    missing_cost = 0
    default_lt_count = 0

    for item in items:
        by_urgency[item.urgency.value] = by_urgency.get(item.urgency.value, 0) + 1
        if item.suggested_purchase_quantity > 0:
            requiring_purchase += 1
            total_units += item.suggested_purchase_quantity
            if item.estimated_purchase_cost is not None:
                total_value += item.estimated_purchase_cost
            else:
                missing_cost += 1
        if item.is_dead_stock:
            dead_stock_count += 1
        if item.is_overstock:
            overstock_count += 1
        if item.lead_time_is_default:
            default_lt_count += 1

    return PurchaseRecommendationSummaryResponse(
        total_medicines_evaluated=len(items),
        medicines_requiring_purchase=requiring_purchase,
        urgent_count=by_urgency[RecommendationUrgency.URGENT.value],
        purchase_soon_count=by_urgency[RecommendationUrgency.PURCHASE_SOON.value],
        normal_count=by_urgency[RecommendationUrgency.NORMAL.value],
        no_purchase_required_count=by_urgency[RecommendationUrgency.NO_PURCHASE_REQUIRED.value],
        review_data_count=by_urgency[RecommendationUrgency.REVIEW_DATA.value],
        dead_stock_count=dead_stock_count,
        overstock_count=overstock_count,
        total_suggested_units=total_units,
        total_estimated_purchase_value=_money(total_value),
        items_missing_cost_count=missing_cost,
        items_using_default_lead_time=default_lt_count,
        by_urgency=by_urgency,
        planning_horizon_days=planning_horizon_days,
        default_lead_time_days=default_lead_time_days,
        safety_stock_days=safety_stock_days,
        near_expiry_days=near_expiry_days,
        automatic_ordering_enabled=False,
        generated_at=generated_at,
    )
