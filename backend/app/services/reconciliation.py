from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.batch import Batch
from app.models.inventory_transaction import InventoryTransaction, TransactionType
from app.models.medicine import Medicine
from app.schemas.reconciliation import (
    BatchReconciliationItem,
    MedicineReconciliationItem,
    PhysicalCompareRequest,
    PhysicalCompareResponse,
    PhysicalDiscrepancyItem,
    ReconciliationAdjustRequest,
    ReconciliationAdjustResponse,
    ReconciliationReportResponse,
)
from app.schemas.transaction import TransactionCreate
from app.services.ledger import LedgerNotFoundError, record_stock_transaction

OPENING_REFERENCE_TYPES = {"OPENING_STOCK", "BATCH_OPENING", "LEGACY_BATCH_BASELINE"}


class ReconciliationNotFoundError(Exception):
    """Raised when a batch referenced in reconciliation does not exist."""


def generate_reconciliation_report(
    db: Session,
    *,
    medicine_id: Optional[int] = None,
) -> ReconciliationReportResponse:
    """
    Read-only ledger-vs-batch reconciliation report comparing:
    opening stock + purchases + returns - sales - expiry write-offs + adjustments
    against stored Batch.current_stock. Never auto-corrects discrepancies.
    """
    med_stmt = select(Medicine).order_by(Medicine.medicine_name.asc(), Medicine.id.asc())
    if medicine_id is not None:
        med_stmt = med_stmt.where(Medicine.id == medicine_id)
    medicines = db.execute(med_stmt).scalars().all()
    med_map: Dict[int, Medicine] = {m.id: m for m in medicines}

    batch_stmt = select(Batch).order_by(Batch.medicine_id.asc(), Batch.expiry_date.asc(), Batch.id.asc())
    if medicine_id is not None:
        batch_stmt = batch_stmt.where(Batch.medicine_id == medicine_id)
    batches = db.execute(batch_stmt).scalars().all()

    tx_stmt = select(InventoryTransaction).order_by(InventoryTransaction.id.asc())
    if medicine_id is not None:
        tx_stmt = tx_stmt.where(InventoryTransaction.medicine_id == medicine_id)
    txs = db.execute(tx_stmt).scalars().all()

    txs_by_batch: Dict[int, List[InventoryTransaction]] = defaultdict(list)
    for tx in txs:
        txs_by_batch[tx.batch_id].append(tx)

    batch_items: List[BatchReconciliationItem] = []
    med_buckets: Dict[int, List[BatchReconciliationItem]] = defaultdict(list)

    for b in batches:
        med = med_map.get(b.medicine_id)
        med_name = med.medicine_name if med else f"Medicine #{b.medicine_id}"
        brand_name = med.brand_name if med else None
        unit = med.unit if med else "unit"

        opening = 0
        purchased = 0
        returned = 0
        sold = 0
        expired_wo = 0
        adj_net = 0

        for tx in txs_by_batch.get(b.id, []):
            if tx.transaction_type == TransactionType.PURCHASE.value:
                if (tx.reference_type or "") in OPENING_REFERENCE_TYPES:
                    opening += tx.quantity
                else:
                    purchased += tx.quantity
            elif tx.transaction_type == TransactionType.RETURN.value:
                returned += tx.quantity
            elif tx.transaction_type == TransactionType.SALE.value:
                sold += tx.quantity
            elif tx.transaction_type == TransactionType.EXPIRY.value:
                expired_wo += tx.quantity
            elif tx.transaction_type == TransactionType.ADJUSTMENT.value:
                adj_net += tx.quantity

        expected_stock = opening + purchased + returned - sold - expired_wo + adj_net
        discrepancy = b.current_stock - expected_stock

        item = BatchReconciliationItem(
            batch_id=b.id,
            medicine_id=b.medicine_id,
            medicine_name=med_name,
            brand_name=brand_name,
            batch_number=b.batch_number,
            unit=unit,
            opening_stock=opening,
            purchased_stock=purchased,
            returned_stock=returned,
            sold_stock=sold,
            expired_writeoff_stock=expired_wo,
            adjustment_net=adj_net,
            expected_ledger_stock=expected_stock,
            current_system_stock=b.current_stock,
            discrepancy=discrepancy,
            status="MATCHED" if discrepancy == 0 else "DISCREPANCY",
        )
        batch_items.append(item)
        med_buckets[b.medicine_id].append(item)

    medicine_items: List[MedicineReconciliationItem] = []
    for m in medicines:
        b_list = med_buckets.get(m.id, [])
        m_open = sum(x.opening_stock for x in b_list)
        m_purch = sum(x.purchased_stock for x in b_list)
        m_ret = sum(x.returned_stock for x in b_list)
        m_sold = sum(x.sold_stock for x in b_list)
        m_exp = sum(x.expired_writeoff_stock for x in b_list)
        m_adj = sum(x.adjustment_net for x in b_list)
        m_expected = sum(x.expected_ledger_stock for x in b_list)
        m_curr = sum(x.current_system_stock for x in b_list)
        m_disc = m_curr - m_expected

        medicine_items.append(
            MedicineReconciliationItem(
                medicine_id=m.id,
                medicine_name=m.medicine_name,
                brand_name=m.brand_name,
                unit=m.unit,
                opening_stock=m_open,
                purchased_stock=m_purch,
                returned_stock=m_ret,
                sold_stock=m_sold,
                expired_writeoff_stock=m_exp,
                adjustment_net=m_adj,
                expected_ledger_stock=m_expected,
                current_system_stock=m_curr,
                discrepancy=m_disc,
                batch_count=len(b_list),
                status="MATCHED" if m_disc == 0 else "DISCREPANCY",
            )
        )

    matched_batches = sum(1 for x in batch_items if x.discrepancy == 0)
    discrepancy_batches = len(batch_items) - matched_batches

    return ReconciliationReportResponse(
        total_medicines=len(medicine_items),
        total_batches=len(batch_items),
        matched_batches=matched_batches,
        discrepancy_batches=discrepancy_batches,
        total_opening_stock=sum(x.opening_stock for x in batch_items),
        total_purchased_stock=sum(x.purchased_stock for x in batch_items),
        total_returned_stock=sum(x.returned_stock for x in batch_items),
        total_sold_stock=sum(x.sold_stock for x in batch_items),
        total_expired_writeoff_stock=sum(x.expired_writeoff_stock for x in batch_items),
        total_adjustment_net=sum(x.adjustment_net for x in batch_items),
        total_expected_ledger_stock=sum(x.expected_ledger_stock for x in batch_items),
        total_current_system_stock=sum(x.current_system_stock for x in batch_items),
        net_discrepancy=sum(x.discrepancy for x in batch_items),
        batches=batch_items,
        medicines=medicine_items,
        generated_at=datetime.now(timezone.utc),
    )


def compare_physical_counts(
    db: Session,
    payload: PhysicalCompareRequest,
) -> PhysicalCompareResponse:
    """Compare pharmacist physical counts against system stock without altering balances."""
    items: List[PhysicalDiscrepancyItem] = []
    matched = 0
    shortage = 0
    surplus = 0
    total_variance = 0

    for entry in payload.counts:
        batch = db.get(Batch, entry.batch_id)
        if batch is None:
            raise ReconciliationNotFoundError(f"Batch ID {entry.batch_id} does not exist.")
        med = batch.medicine or db.get(Medicine, batch.medicine_id)
        variance = entry.physical_count - batch.current_stock
        if variance == 0:
            st = "MATCHED"
            matched += 1
        elif variance < 0:
            st = "SHORTAGE"
            shortage += 1
        else:
            st = "SURPLUS"
            surplus += 1

        total_variance += variance
        items.append(
            PhysicalDiscrepancyItem(
                batch_id=batch.id,
                medicine_id=batch.medicine_id,
                medicine_name=med.medicine_name if med else f"Medicine #{batch.medicine_id}",
                batch_number=batch.batch_number,
                unit=med.unit if med else "unit",
                system_stock=batch.current_stock,
                physical_count=entry.physical_count,
                variance=variance,
                status=st,
                notes=entry.notes,
            )
        )

    return PhysicalCompareResponse(
        total_counted=len(items),
        matched_count=matched,
        shortage_count=shortage,
        surplus_count=surplus,
        total_variance_units=total_variance,
        stock_modified=False,
        items=items,
        generated_at=datetime.now(timezone.utc),
    )


def apply_reconciliation_adjustment(
    db: Session,
    payload: ReconciliationAdjustRequest,
) -> ReconciliationAdjustResponse:
    """
    Resolve a physical discrepancy ONLY via an explicit auditable InventoryTransaction
    (type=ADJUSTMENT) with mandatory reason. Never silently overwrites stock.
    """
    batch = db.get(Batch, payload.batch_id)
    if batch is None:
        raise ReconciliationNotFoundError(f"Batch ID {payload.batch_id} does not exist.")
    med = batch.medicine or db.get(Medicine, batch.medicine_id)
    med_name = med.medicine_name if med else f"Medicine #{batch.medicine_id}"

    before_stock = batch.current_stock
    delta = payload.physical_count - before_stock
    if delta == 0:
        return ReconciliationAdjustResponse(
            batch_id=batch.id,
            medicine_id=batch.medicine_id,
            medicine_name=med_name,
            batch_number=batch.batch_number,
            stock_before=before_stock,
            stock_after=before_stock,
            adjustment_quantity=0,
            transaction_id=None,
            reason=payload.reason,
            message="Physical count already matches system stock; no ledger adjustment required.",
        )

    try:
        tx = record_stock_transaction(
            db,
            TransactionCreate(
                medicine_id=batch.medicine_id,
                batch_id=batch.id,
                transaction_type=TransactionType.ADJUSTMENT,
                quantity=delta,
                reference_type="RECONCILIATION_AUDIT",
                reference_id=f"batch-{batch.id}",
                notes=f"Reconciliation adjustment: {payload.reason}",
                idempotency_key=payload.idempotency_key,
            ),
        )
    except LedgerNotFoundError as exc:
        raise ReconciliationNotFoundError(str(exc)) from exc

    return ReconciliationAdjustResponse(
        batch_id=batch.id,
        medicine_id=batch.medicine_id,
        medicine_name=med_name,
        batch_number=batch.batch_number,
        stock_before=tx.stock_before,
        stock_after=tx.stock_after,
        adjustment_quantity=tx.quantity,
        transaction_id=tx.id,
        reason=payload.reason,
        message=(
            f"Recorded auditable ADJUSTMENT transaction #{tx.id} "
            f"({tx.quantity:+d} units; {tx.stock_before} -> {tx.stock_after})."
        ),
    )
