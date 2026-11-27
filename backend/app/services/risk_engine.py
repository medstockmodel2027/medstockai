from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Set, Tuple
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.batch import Batch
from app.models.inventory_transaction import InventoryTransaction, TransactionType
from app.models.medicine import Medicine
from app.schemas.risk import (
    InsufficientDataNotice,
    RiskCategory,
    RiskItemResponse,
    RiskListResponse,
    RiskSeverity,
    RiskSummaryResponse,
)


DEFAULT_EXPIRY_WINDOW_DAYS = 90
DEFAULT_SALES_LOOKBACK_DAYS = 30
DEFAULT_STOCKOUT_HORIZON_DAYS = 14
DEFAULT_DEAD_STOCK_DAYS = 30
MIN_SALES_EVENTS_FOR_VELOCITY = 2
HIGH_VALUE_THRESHOLD = Decimal("5000.00")


def score_to_severity(score: int) -> RiskSeverity:
    """
    Deterministic severity mapping:
    - 85..100: CRITICAL
    - 65..84 : HIGH
    - 40..64 : MEDIUM
    -  1..39 : LOW
    """
    if score >= 85:
        return RiskSeverity.CRITICAL
    if score >= 65:
        return RiskSeverity.HIGH
    if score >= 40:
        return RiskSeverity.MEDIUM
    return RiskSeverity.LOW


def _money(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _as_utc_datetime(dt: Optional[datetime], fallback_date: date) -> datetime:
    if dt is None:
        return datetime.combine(fallback_date, time.min, tzinfo=timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def evaluate_pharmacy_risks(
    db: Session,
    *,
    reference_date: Optional[date] = None,
    expiry_days: int = DEFAULT_EXPIRY_WINDOW_DAYS,
    dead_stock_days: int = DEFAULT_DEAD_STOCK_DAYS,
    sales_lookback_days: int = DEFAULT_SALES_LOOKBACK_DAYS,
    stockout_horizon_days: int = DEFAULT_STOCKOUT_HORIZON_DAYS,
) -> Tuple[List[RiskItemResponse], List[InsufficientDataNotice], datetime]:
    """
    Read-only deterministic evaluation across all 5 pharmacy risk categories:
    A. Expiry Risk
    B. Low Stock Risk
    C. Stockout Risk (with explicit insufficient-data handling)
    D. Dead Stock Risk
    E. Abnormal Inventory Movement
    """
    ref_date = reference_date or date.today()
    now_utc = datetime.now(timezone.utc)

    medicines = db.execute(select(Medicine).order_by(Medicine.id.asc())).scalars().all()
    if not medicines:
        return [], [], now_utc

    med_by_id: Dict[int, Medicine] = {m.id: m for m in medicines}
    batches = (
        db.query(Batch)
        .options(joinedload(Batch.medicine))
        .order_by(Batch.expiry_date.asc(), Batch.id.asc())
        .all()
    )
    all_transactions = (
        db.execute(
            select(InventoryTransaction).order_by(
                InventoryTransaction.created_at.asc(),
                InventoryTransaction.id.asc(),
            )
        )
        .scalars()
        .all()
    )

    batches_by_med: Dict[int, List[Batch]] = defaultdict(list)
    for b in batches:
        batches_by_med[b.medicine_id].append(b)

    txs_by_med: Dict[int, List[InventoryTransaction]] = defaultdict(list)
    for tx in all_transactions:
        txs_by_med[tx.medicine_id].append(tx)

    risks: List[RiskItemResponse] = []
    seen_risk_ids: Set[str] = set()
    insufficient_data_items: List[InsufficientDataNotice] = []

    def _add_risk(item: RiskItemResponse) -> None:
        if item.risk_id not in seen_risk_ids:
            seen_risk_ids.add(item.risk_id)
            risks.append(item)

    # --------------------------------------------------------------------------
    # A. Expiry Risk (batch-level, active stock > 0, up to expiry_days)
    # --------------------------------------------------------------------------
    for batch in batches:
        if batch.current_stock <= 0:
            continue
        days_left = (batch.expiry_date - ref_date).days
        if days_left > expiry_days:
            continue

        med = batch.medicine or med_by_id.get(batch.medicine_id)
        med_name = med.medicine_name if med else f"Medicine #{batch.medicine_id}"
        brand_name = med.brand_name if med else None
        financial_impact = _money(Decimal(batch.current_stock) * batch.purchase_price)

        if days_left < 0:
            window_label = "expired"
            score = 90
            if financial_impact >= HIGH_VALUE_THRESHOLD:
                score += 5
            if batch.current_stock >= 20:
                score += 5
            explanation = (
                f"Batch '{batch.batch_number}' expired {abs(days_left)} day(s) ago on "
                f"{batch.expiry_date.isoformat()} with {batch.current_stock} unit(s) still in stock."
            )
            action = (
                "Quarantine expired stock immediately and post an EXPIRY write-off via the ledger."
            )
        elif days_left <= 30:
            window_label = "within_30_days"
            score = 72
            if days_left <= 14:
                score += 8
            if financial_impact >= HIGH_VALUE_THRESHOLD:
                score += 5
            explanation = (
                f"Batch '{batch.batch_number}' expires in {days_left} day(s) ({batch.expiry_date.isoformat()}) "
                f"with {batch.current_stock} unit(s) valued at ₹{financial_impact}."
            )
            action = (
                "Prioritize FEFO dispensing, verify distributor return eligibility, or initiate clearance."
            )
        elif days_left <= 60:
            window_label = "within_60_days"
            score = 52
            if financial_impact >= HIGH_VALUE_THRESHOLD:
                score += 8
            explanation = (
                f"Batch '{batch.batch_number}' expires in {days_left} day(s) ({batch.expiry_date.isoformat()}) "
                f"within the 60-day return window ({batch.current_stock} units)."
            )
            action = (
                "Check distributor near-expiry return cut-off and prepare credit return claim if eligible."
            )
        else:
            window_label = "within_90_days"
            score = 30
            if financial_impact >= HIGH_VALUE_THRESHOLD:
                score += 8
            explanation = (
                f"Batch '{batch.batch_number}' expires in {days_left} day(s) ({batch.expiry_date.isoformat()}) "
                f"within the 90-day early warning horizon."
            )
            action = "Monitor weekly depletion rate and keep batch at front of shelf (FEFO)."

        score = min(100, max(1, score))
        _add_risk(
            RiskItemResponse(
                risk_id=f"EXPIRY-BATCH-{batch.id}",
                category=RiskCategory.EXPIRY,
                severity=score_to_severity(score),
                risk_score=score,
                medicine_id=batch.medicine_id,
                medicine_name=med_name,
                brand_name=brand_name,
                batch_id=batch.id,
                batch_number=batch.batch_number,
                current_quantity=batch.current_stock,
                estimated_financial_impact=financial_impact,
                explanation=explanation,
                recommended_action=action,
                detected_at=_as_utc_datetime(batch.updated_at, ref_date),
                metadata={
                    "expiry_date": batch.expiry_date.isoformat(),
                    "days_until_expiry": days_left,
                    "expiry_window": window_label,
                },
            )
        )

    # --------------------------------------------------------------------------
    # Per-Medicine Evaluations: B (Low Stock), C (Stockout), D (Dead Stock), E (Abnormal)
    # --------------------------------------------------------------------------
    sales_cutoff_date = ref_date - timedelta(days=sales_lookback_days)

    for med in medicines:
        med_batches = batches_by_med.get(med.id, [])
        med_txs = txs_by_med.get(med.id, [])

        non_expired_batches = [b for b in med_batches if b.expiry_date >= ref_date]
        available_stock = sum(b.current_stock for b in non_expired_batches)
        expired_stock = sum(b.current_stock for b in med_batches if b.expiry_date < ref_date)

        # Latest known unit cost & MRP from batches (never invent if no batches exist)
        latest_batch = med_batches[-1] if med_batches else None
        unit_cost = latest_batch.purchase_price if latest_batch else None
        unit_mrp = latest_batch.mrp if latest_batch else None

        # ----------------------------------------------------------------------
        # B. Low Stock Risk (active medicines below configured reorder_level)
        # ----------------------------------------------------------------------
        if med.is_active and med.reorder_level > 0 and available_stock < med.reorder_level:
            shortfall = med.reorder_level - available_stock
            if available_stock == 0:
                score = 90
                explanation = (
                    f"Available non-expired stock is 0 {med.unit} (minimum reorder level: {med.reorder_level}"
                    + (f"; {expired_stock} expired unit(s) excluded" if expired_stock > 0 else "")
                    + ")."
                )
                action = f"Place urgent replenishment order for at least {med.reorder_level} {med.unit}."
            else:
                ratio = shortfall / med.reorder_level
                score = min(84, max(40, round(40 + ratio * 44)))
                explanation = (
                    f"Available stock ({available_stock} {med.unit}) is {shortfall} {med.unit} below "
                    f"configured minimum reorder level ({med.reorder_level})."
                )
                action = (
                    f"Schedule purchase replenishment of at least {shortfall}–{med.reorder_level} {med.unit}."
                )

            est_cost = _money(Decimal(shortfall) * unit_cost) if unit_cost is not None else None
            _add_risk(
                RiskItemResponse(
                    risk_id=f"LOW_STOCK-MED-{med.id}",
                    category=RiskCategory.LOW_STOCK,
                    severity=score_to_severity(score),
                    risk_score=score,
                    medicine_id=med.id,
                    medicine_name=med.medicine_name,
                    brand_name=med.brand_name,
                    batch_id=None,
                    batch_number=None,
                    current_quantity=available_stock,
                    estimated_financial_impact=est_cost,
                    explanation=explanation,
                    recommended_action=action,
                    detected_at=_as_utc_datetime(med.updated_at, ref_date),
                    metadata={
                        "available_stock": available_stock,
                        "expired_stock": expired_stock,
                        "reorder_level": med.reorder_level,
                        "shortfall": shortfall,
                    },
                )
            )

        # ----------------------------------------------------------------------
        # C. Stockout Risk (historical sales velocity vs available stock)
        # ----------------------------------------------------------------------
        # Exclude cancelled sales from velocity by counting net SALE minus SALE_CANCELLATION
        recent_sales = [
            tx
            for tx in med_txs
            if tx.transaction_type == TransactionType.SALE.value
            and _as_utc_datetime(tx.created_at, ref_date).date() >= sales_cutoff_date
            and _as_utc_datetime(tx.created_at, ref_date).date() <= ref_date
        ]
        recent_cancellations = [
            tx
            for tx in med_txs
            if tx.reference_type == "SALE_CANCELLATION"
            and _as_utc_datetime(tx.created_at, ref_date).date() >= sales_cutoff_date
            and _as_utc_datetime(tx.created_at, ref_date).date() <= ref_date
        ]

        cancelled_units = sum(max(0, tx.quantity) for tx in recent_cancellations)
        gross_sold_units = sum(max(0, tx.quantity) for tx in recent_sales)
        net_sold_units = max(0, gross_sold_units - cancelled_units)

        if med.is_active:
            if len(recent_sales) < MIN_SALES_EVENTS_FOR_VELOCITY or net_sold_units <= 0:
                insufficient_data_items.append(
                    InsufficientDataNotice(
                        medicine_id=med.id,
                        medicine_name=med.medicine_name,
                        brand_name=med.brand_name,
                        available_stock=available_stock,
                        sale_transactions_in_window=len(recent_sales),
                        lookback_days=sales_lookback_days,
                        reason=(
                            f"Insufficient sales history ({len(recent_sales)} SALE transaction(s) in "
                            f"last {sales_lookback_days} days; minimum {MIN_SALES_EVENTS_FOR_VELOCITY} required)."
                        ),
                    )
                )
            else:
                earliest_sale_date = min(
                    _as_utc_datetime(tx.created_at, ref_date).date() for tx in recent_sales
                )
                latest_sale_dt = max(
                    _as_utc_datetime(tx.created_at, ref_date) for tx in recent_sales
                )
                span_days = max(7, min(sales_lookback_days, (ref_date - earliest_sale_date).days + 1))
                daily_velocity = net_sold_units / span_days
                days_of_supply = available_stock / daily_velocity if daily_velocity > 0 else 9999.0

                if days_of_supply <= stockout_horizon_days:
                    if available_stock == 0:
                        score = 96
                    elif days_of_supply <= 2:
                        score = 90
                    elif days_of_supply <= 5:
                        score = 76
                    elif days_of_supply <= 10:
                        score = 55
                    else:
                        score = 34

                    missed_days = max(Decimal("0"), Decimal("7") - Decimal(str(round(days_of_supply, 2))))
                    est_rev_loss = (
                        _money(missed_days * Decimal(str(round(daily_velocity, 4))) * unit_mrp)
                        if unit_mrp is not None and days_of_supply < 7
                        else None
                    )
                    _add_risk(
                        RiskItemResponse(
                            risk_id=f"STOCKOUT-MED-{med.id}",
                            category=RiskCategory.STOCKOUT,
                            severity=score_to_severity(score),
                            risk_score=score,
                            medicine_id=med.id,
                            medicine_name=med.medicine_name,
                            brand_name=med.brand_name,
                            batch_id=None,
                            batch_number=None,
                            current_quantity=available_stock,
                            estimated_financial_impact=est_rev_loss,
                            explanation=(
                                f"Based on {net_sold_units} unit(s) sold across {len(recent_sales)} SALE "
                                f"transactions over {span_days} day(s) ({daily_velocity:.2f}/day), current "
                                f"available stock ({available_stock}) covers ~{days_of_supply:.1f} day(s)."
                            ),
                            recommended_action=(
                                f"Reorder before projected runout (~{days_of_supply:.1f} days); "
                                f"suggested 14-day cover is {max(1, round(daily_velocity * 14))} {med.unit}."
                            ),
                            detected_at=latest_sale_dt,
                            metadata={
                                "daily_velocity": round(daily_velocity, 2),
                                "days_of_supply": round(days_of_supply, 1),
                                "net_sold_units": net_sold_units,
                                "sale_count": len(recent_sales),
                                "observation_days": span_days,
                            },
                        )
                    )

        # ----------------------------------------------------------------------
        # D. Dead Stock Risk (available stock > 0 with no sales >= dead_stock_days)
        # ----------------------------------------------------------------------
        if med.is_active and available_stock > 0:
            all_sales = [
                tx for tx in med_txs if tx.transaction_type == TransactionType.SALE.value
            ]
            purchase_dates = [
                _as_utc_datetime(tx.created_at, ref_date).date()
                for tx in med_txs
                if tx.transaction_type == TransactionType.PURCHASE.value
            ]
            for b in non_expired_batches:
                purchase_dates.append(b.received_date)

            last_sale_dt = (
                max(_as_utc_datetime(tx.created_at, ref_date) for tx in all_sales)
                if all_sales
                else None
            )
            earliest_purchase_date = min(purchase_dates) if purchase_dates else None

            activity_ref_date = last_sale_dt.date() if last_sale_dt else earliest_purchase_date
            if activity_ref_date is not None:
                days_inactive = (ref_date - activity_ref_date).days
                if days_inactive >= dead_stock_days:
                    capital_tied = _money(
                        sum(
                            Decimal(b.current_stock) * b.purchase_price
                            for b in non_expired_batches
                        )
                    )
                    if days_inactive >= 90:
                        tier = "90_plus_days"
                        score = 75 + (10 if capital_tied >= HIGH_VALUE_THRESHOLD else 0)
                    elif days_inactive >= 60:
                        tier = "60_plus_days"
                        score = 56 + (6 if capital_tied >= HIGH_VALUE_THRESHOLD else 0)
                    else:
                        tier = "30_plus_days"
                        score = 34 + (5 if capital_tied >= HIGH_VALUE_THRESHOLD else 0)

                    score = min(100, score)
                    since_text = (
                        f"last recorded sale on {last_sale_dt.date().isoformat()}"
                        if last_sale_dt
                        else f"purchase receipt on {earliest_purchase_date.isoformat()} (0 recorded sales)"
                    )
                    _add_risk(
                        RiskItemResponse(
                            risk_id=f"DEAD_STOCK-MED-{med.id}",
                            category=RiskCategory.DEAD_STOCK,
                            severity=score_to_severity(score),
                            risk_score=score,
                            medicine_id=med.id,
                            medicine_name=med.medicine_name,
                            brand_name=med.brand_name,
                            batch_id=None,
                            batch_number=None,
                            current_quantity=available_stock,
                            estimated_financial_impact=capital_tied,
                            explanation=(
                                f"{available_stock} usable {med.unit}(s) valued at ₹{capital_tied} have had "
                                f"no recorded sales for {days_inactive} day(s) since {since_text}."
                            ),
                            recommended_action=(
                                "Review shelf demand, check distributor return/exchange options, "
                                "or avoid further reordering until stock clears."
                            ),
                            detected_at=last_sale_dt
                            or _as_utc_datetime(None, activity_ref_date),
                            metadata={
                                "days_without_sales": days_inactive,
                                "dead_stock_tier": tier,
                                "has_any_sales": bool(all_sales),
                                "capital_tied": str(capital_tied),
                            },
                        )
                    )

        # ----------------------------------------------------------------------
        # E. Abnormal Inventory Movement (audit flags, never labeled theft/fraud)
        # ----------------------------------------------------------------------
        window_txs = [
            tx
            for tx in med_txs
            if _as_utc_datetime(tx.created_at, ref_date).date() >= sales_cutoff_date
            and _as_utc_datetime(tx.created_at, ref_date).date() <= ref_date
        ]
        if window_txs:
            manual_adjustments = [
                tx
                for tx in window_txs
                if tx.transaction_type == TransactionType.ADJUSTMENT.value
                and tx.reference_type != "SALE_CANCELLATION"
            ]
            sale_txs_all = [
                tx for tx in window_txs if tx.transaction_type == TransactionType.SALE.value
            ]
            avg_sale_qty = (
                sum(tx.quantity for tx in sale_txs_all) / len(sale_txs_all)
                if len(sale_txs_all) >= 3
                else None
            )

            signals: List[str] = []
            abnormal_score = 0
            flagged_units = 0
            latest_abnormal_dt: Optional[datetime] = None

            # 1. Repeated manual adjustments (>= 3 in window)
            if len(manual_adjustments) >= 3:
                signals.append(
                    f"{len(manual_adjustments)} manual ADJUSTMENT entries within {sales_lookback_days} days"
                )
                abnormal_score += 45
                flagged_units += sum(abs(tx.quantity) for tx in manual_adjustments)
                latest_abnormal_dt = max(
                    _as_utc_datetime(tx.created_at, ref_date) for tx in manual_adjustments
                )

            # 2. Large single stock reductions or unexpected large adjustments
            large_adj_txs = [
                tx
                for tx in manual_adjustments
                if abs(tx.quantity) >= 20
                or (tx.stock_before >= 10 and abs(tx.quantity) / tx.stock_before >= 0.35)
            ]
            if large_adj_txs:
                worst = max(large_adj_txs, key=lambda t: abs(t.quantity))
                pct = (
                    round((abs(worst.quantity) / worst.stock_before) * 100, 1)
                    if worst.stock_before > 0
                    else 100.0
                )
                signals.append(
                    f"large manual adjustment of {worst.quantity:+d} units ({pct}% of prior batch stock {worst.stock_before}, TX #{worst.id})"
                )
                abnormal_score += 40
                flagged_units = max(flagged_units, abs(worst.quantity))
                dt = _as_utc_datetime(worst.created_at, ref_date)
                if latest_abnormal_dt is None or dt > latest_abnormal_dt:
                    latest_abnormal_dt = dt

            # 3. Unusually large SALE / EXPIRY spike vs historical baseline or stock_before
            large_outflows = [
                tx
                for tx in window_txs
                if tx.transaction_type in (TransactionType.SALE.value, TransactionType.EXPIRY.value)
                and (
                    (avg_sale_qty is not None and tx.quantity >= avg_sale_qty * 3 and tx.quantity >= 15)
                    or (
                        tx.transaction_type == TransactionType.EXPIRY.value
                        and tx.stock_before >= 20
                        and tx.quantity / tx.stock_before >= 0.5
                    )
                )
            ]
            if large_outflows:
                worst_out = max(large_outflows, key=lambda t: t.quantity)
                signals.append(
                    f"unusually large {worst_out.transaction_type} reduction of {worst_out.quantity} units (TX #{worst_out.id})"
                )
                abnormal_score += 35
                flagged_units = max(flagged_units, worst_out.quantity)
                dt = _as_utc_datetime(worst_out.created_at, ref_date)
                if latest_abnormal_dt is None or dt > latest_abnormal_dt:
                    latest_abnormal_dt = dt

            # 4. Oscillating (+ and -) adjustments on the same batch in window
            adj_by_batch: Dict[int, List[InventoryTransaction]] = defaultdict(list)
            for tx in manual_adjustments:
                adj_by_batch[tx.batch_id].append(tx)
            for b_id, b_adjs in adj_by_batch.items():
                has_pos = any(t.quantity > 0 for t in b_adjs)
                has_neg = any(t.quantity < 0 for t in b_adjs)
                if has_pos and has_neg:
                    signals.append(
                        f"oscillating positive and negative adjustments on batch #{b_id}"
                    )
                    abnormal_score += 25
                    dt = max(_as_utc_datetime(t.created_at, ref_date) for t in b_adjs)
                    if latest_abnormal_dt is None or dt > latest_abnormal_dt:
                        latest_abnormal_dt = dt

            if signals:
                abnormal_score = min(95, max(35, abnormal_score))
                est_impact = (
                    _money(Decimal(flagged_units) * unit_cost)
                    if unit_cost is not None and flagged_units > 0
                    else None
                )
                _add_risk(
                    RiskItemResponse(
                        risk_id=f"ABNORMAL_MOVEMENT-MED-{med.id}",
                        category=RiskCategory.ABNORMAL_MOVEMENT,
                        severity=score_to_severity(abnormal_score),
                        risk_score=abnormal_score,
                        medicine_id=med.id,
                        medicine_name=med.medicine_name,
                        brand_name=med.brand_name,
                        batch_id=None,
                        batch_number=None,
                        current_quantity=available_stock,
                        estimated_financial_impact=est_impact,
                        explanation=(
                            f"Unusual ledger pattern observed for '{med.medicine_name}': "
                            + "; ".join(signals)
                            + ". Requires physical audit verification (unexplained variance, not automatically classified)."
                        ),
                        recommended_action=(
                            "Audit physical shelf count against POS bills and adjustment logs with the supervising pharmacist."
                        ),
                        detected_at=latest_abnormal_dt or now_utc,
                        metadata={
                            "signals": signals,
                            "manual_adjustment_count": len(manual_adjustments),
                            "flagged_units": flagged_units,
                            "lookback_days": sales_lookback_days,
                        },
                    )
                )

    # Sort deterministically: highest risk_score first, then category & risk_id
    risks.sort(key=lambda r: (-r.risk_score, r.category.value, r.risk_id))
    return risks, insufficient_data_items, now_utc


def filter_risks(
    risks: List[RiskItemResponse],
    *,
    category: Optional[RiskCategory] = None,
    severity: Optional[RiskSeverity] = None,
    medicine_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> List[RiskItemResponse]:
    filtered = risks
    if category is not None:
        filtered = [r for r in filtered if r.category == category]
    if severity is not None:
        filtered = [r for r in filtered if r.severity == severity]
    if medicine_id is not None:
        filtered = [r for r in filtered if r.medicine_id == medicine_id]
    if start_date is not None:
        filtered = [r for r in filtered if r.detected_at.date() >= start_date]
    if end_date is not None:
        filtered = [r for r in filtered if r.detected_at.date() <= end_date]
    return filtered


def build_risk_summary(
    risks: List[RiskItemResponse],
    insufficient_data_items: List[InsufficientDataNotice],
    generated_at: datetime,
) -> RiskSummaryResponse:
    by_severity = {s.value: 0 for s in RiskSeverity}
    by_category = {c.value: 0 for c in RiskCategory}

    total_exposure = Decimal("0.00")
    expiry_exposure = Decimal("0.00")
    dead_stock_exposure = Decimal("0.00")

    for r in risks:
        by_severity[r.severity.value] += 1
        by_category[r.category.value] += 1
        if r.estimated_financial_impact is not None:
            total_exposure += r.estimated_financial_impact
            if r.category == RiskCategory.EXPIRY:
                expiry_exposure += r.estimated_financial_impact
            elif r.category == RiskCategory.DEAD_STOCK:
                dead_stock_exposure += r.estimated_financial_impact

    return RiskSummaryResponse(
        total_active_risks=len(risks),
        critical_and_high_count=by_severity[RiskSeverity.CRITICAL.value]
        + by_severity[RiskSeverity.HIGH.value],
        by_severity=by_severity,
        by_category=by_category,
        total_financial_exposure=_money(total_exposure),
        expiry_exposure_amount=_money(expiry_exposure),
        dead_stock_exposure_amount=_money(dead_stock_exposure),
        expiry_count=by_category[RiskCategory.EXPIRY.value],
        low_stock_count=by_category[RiskCategory.LOW_STOCK.value],
        stockout_count=by_category[RiskCategory.STOCKOUT.value],
        dead_stock_count=by_category[RiskCategory.DEAD_STOCK.value],
        abnormal_movement_count=by_category[RiskCategory.ABNORMAL_MOVEMENT.value],
        insufficient_data_count=len(insufficient_data_items),
        insufficient_data_items=insufficient_data_items,
        generated_at=generated_at,
    )
