from collections import defaultdict
from datetime import date
from typing import Dict, List, Optional
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.database import sanitize_error
from app.models.batch import Batch
from app.models.inventory_transaction import InventoryTransaction, TransactionType
from app.models.medicine import Medicine
from app.schemas.transaction import (
    BatchStockResponse,
    BatchStockSummary,
    MedicineStockResponse,
    TransactionCreate,
)


class LedgerError(Exception):
    """Base exception for inventory ledger operations."""


class LedgerNotFoundError(LedgerError):
    """Raised when a target medicine, batch, or transaction does not exist."""


class LedgerConflictError(LedgerError):
    """Raised on duplicate idempotency key or insufficient stock."""


class LedgerValidationError(LedgerError):
    """Raised on invalid quantity, mismatched medicine/batch ID, or constraint violation."""


def record_opening_batch_transaction(
    db: Session,
    batch: Batch,
) -> Optional[InventoryTransaction]:
    """
    Create the opening PURCHASE ledger entry for a newly registered batch inside the
    caller's active database transaction (after db.flush() has populated batch.id).
    Zero-quantity batches do not emit a ledger row because 0-quantity movements are disallowed.
    """
    if batch.id is None:
        raise ValueError("Batch must be flushed and assigned an ID before recording opening ledger entry.")

    if batch.quantity_received <= 0:
        return None

    opening_tx = InventoryTransaction(
        medicine_id=batch.medicine_id,
        batch_id=batch.id,
        transaction_type=TransactionType.PURCHASE.value,
        quantity=batch.quantity_received,
        stock_before=0,
        stock_after=batch.quantity_received,
        reference_type="BATCH_OPENING",
        reference_id=str(batch.id),
        notes=f"Opening stock recorded on batch registration ({batch.batch_number})",
        idempotency_key=f"batch-opening-{batch.id}",
    )
    db.add(opening_tx)
    return opening_tx


def record_stock_transaction(
    db: Session,
    payload: TransactionCreate,
    *,
    commit: bool = True,
) -> InventoryTransaction:
    """
    Atomically validate, lock the target batch, update batch.current_stock,
    and append an immutable InventoryTransaction row.
    When commit=False, flushes inside the caller's outer transaction so multi-line
    workflows (such as purchase invoice imports) commit or roll back as a single unit.
    """
    if payload.idempotency_key:
        existing_tx = db.execute(
            select(InventoryTransaction).where(
                InventoryTransaction.idempotency_key == payload.idempotency_key
            )
        ).scalars().first()
        if existing_tx:
            raise LedgerConflictError(
                f"Duplicate submission rejected: idempotency_key '{payload.idempotency_key}' "
                f"was already processed (transaction ID {existing_tx.id})."
            )

    try:
        # Lock only the target batch row (MySQL InnoDB FOR UPDATE; ignored safely by SQLite)
        batch = db.execute(
            select(Batch).where(Batch.id == payload.batch_id).with_for_update()
        ).scalars().first()

        if not batch:
            raise LedgerNotFoundError(f"Batch with id {payload.batch_id} does not exist.")

        if payload.medicine_id is not None and payload.medicine_id != batch.medicine_id:
            raise LedgerValidationError(
                f"Medicine ID {payload.medicine_id} does not match batch {batch.id} "
                f"(belongs to medicine ID {batch.medicine_id})."
            )

        try:
            delta = InventoryTransaction.compute_stock_delta(
                payload.transaction_type,
                payload.quantity,
            )
        except ValueError as exc:
            raise LedgerValidationError(str(exc)) from exc

        stock_before = batch.current_stock
        stock_after = stock_before + delta
        if stock_after < 0:
            raise LedgerConflictError(
                f"Insufficient stock in batch '{batch.batch_number}' (ID {batch.id}): "
                f"current stock is {stock_before}, requested change is {delta}."
            )

        batch.current_stock = stock_after

        tx = InventoryTransaction(
            medicine_id=batch.medicine_id,
            batch_id=batch.id,
            transaction_type=payload.transaction_type.value,
            quantity=payload.quantity,
            stock_before=stock_before,
            stock_after=stock_after,
            reference_type=payload.reference_type,
            reference_id=payload.reference_id,
            notes=payload.notes,
            idempotency_key=payload.idempotency_key,
        )
        db.add(tx)
        if commit:
            db.commit()
            db.refresh(tx)
            # Hydrate relationships before session closes
            _ = tx.medicine
            _ = tx.batch
        else:
            db.flush()
        return tx
    except LedgerError:
        if commit:
            db.rollback()
        raise
    except IntegrityError as exc:
        if commit:
            db.rollback()
        sanitized = sanitize_error(str(exc.orig if hasattr(exc, "orig") and exc.orig else exc))
        lowered = sanitized.lower()
        if "idempotency_key" in lowered or "unique" in lowered:
            raise LedgerConflictError(
                f"Duplicate submission rejected for idempotency_key '{payload.idempotency_key}'."
            ) from exc
        raise LedgerValidationError(f"Database constraint violation: {sanitized}") from exc
    except Exception:
        if commit:
            db.rollback()
        raise


def get_batch_stock(db: Session, batch_id: int, reference_date: Optional[date] = None) -> BatchStockResponse:
    """Retrieve current stock and shelf-life summary for a single batch."""
    ref = reference_date or date.today()
    batch = (
        db.query(Batch)
        .options(joinedload(Batch.medicine))
        .filter(Batch.id == batch_id)
        .first()
    )
    if not batch:
        raise LedgerNotFoundError(f"Batch with id {batch_id} not found.")

    last_tx_at = db.scalar(
        select(func.max(InventoryTransaction.created_at)).where(
            InventoryTransaction.batch_id == batch_id
        )
    )

    med = getattr(batch, "medicine", None)
    return BatchStockResponse(
        batch_id=batch.id,
        medicine_id=batch.medicine_id,
        medicine_name=med.medicine_name if med else None,
        brand_name=med.brand_name if med else None,
        unit=med.unit if med else None,
        batch_number=batch.batch_number,
        expiry_date=batch.expiry_date,
        days_until_expiry=batch.days_until_expiry(ref),
        is_expired=batch.is_expired(ref),
        expiry_status=batch.calculate_expiry_status(ref),
        quantity_received=batch.quantity_received,
        current_stock=batch.current_stock,
        last_transaction_at=last_tx_at,
    )


def get_medicine_stock(
    db: Session,
    medicine_id: int,
    reference_date: Optional[date] = None,
) -> MedicineStockResponse:
    """Retrieve aggregated stock across all batches of a medicine (sorted FEFO)."""
    ref = reference_date or date.today()
    medicine = db.get(Medicine, medicine_id)
    if not medicine:
        raise LedgerNotFoundError(f"Medicine with ID {medicine_id} not found in catalog.")

    batches = (
        db.query(Batch)
        .filter(Batch.medicine_id == medicine_id)
        .order_by(Batch.expiry_date.asc(), Batch.id.asc())
        .all()
    )

    summaries = []
    total_stock = 0
    available_stock = 0
    expired_stock = 0

    for b in batches:
        is_exp = b.is_expired(ref)
        total_stock += b.current_stock
        if is_exp:
            expired_stock += b.current_stock
        else:
            available_stock += b.current_stock

        summaries.append(
            BatchStockSummary(
                batch_id=b.id,
                batch_number=b.batch_number,
                expiry_date=b.expiry_date,
                days_until_expiry=b.days_until_expiry(ref),
                is_expired=is_exp,
                expiry_status=b.calculate_expiry_status(ref),
                quantity_received=b.quantity_received,
                current_stock=b.current_stock,
                storage_location=b.storage_location,
            )
        )

    return MedicineStockResponse(
        medicine_id=medicine.id,
        medicine_name=medicine.medicine_name,
        brand_name=medicine.brand_name,
        unit=medicine.unit,
        reorder_level=medicine.reorder_level,
        is_active=medicine.is_active,
        total_stock=total_stock,
        available_stock=available_stock,
        expired_stock=expired_stock,
        is_low_stock=(
            medicine.is_active
            and medicine.reorder_level > 0
            and available_stock < medicine.reorder_level
        ),
        batch_count=len(summaries),
        batches=summaries,
    )


def list_all_medicine_stocks(
    db: Session,
    reference_date: Optional[date] = None,
) -> List[MedicineStockResponse]:
    """
    Bulk-compute current stock summaries across all medicines in two SQL queries
    (eliminating N+1 HTTP/SQL fan-out on frontend dashboard refresh).
    """
    ref = reference_date or date.today()
    medicines = db.execute(
        select(Medicine).order_by(Medicine.medicine_name.asc(), Medicine.id.asc())
    ).scalars().all()
    batches = db.execute(
        select(Batch).order_by(Batch.expiry_date.asc(), Batch.id.asc())
    ).scalars().all()

    batches_by_med: Dict[int, List[Batch]] = defaultdict(list)
    for b in batches:
        batches_by_med[b.medicine_id].append(b)

    results: List[MedicineStockResponse] = []
    for medicine in medicines:
        summaries = []
        total_stock = 0
        available_stock = 0
        expired_stock = 0

        for b in batches_by_med.get(medicine.id, []):
            is_exp = b.is_expired(ref)
            total_stock += b.current_stock
            if is_exp:
                expired_stock += b.current_stock
            else:
                available_stock += b.current_stock

            summaries.append(
                BatchStockSummary(
                    batch_id=b.id,
                    batch_number=b.batch_number,
                    expiry_date=b.expiry_date,
                    days_until_expiry=b.days_until_expiry(ref),
                    is_expired=is_exp,
                    expiry_status=b.calculate_expiry_status(ref),
                    quantity_received=b.quantity_received,
                    current_stock=b.current_stock,
                    storage_location=b.storage_location,
                )
            )

        results.append(
            MedicineStockResponse(
                medicine_id=medicine.id,
                medicine_name=medicine.medicine_name,
                brand_name=medicine.brand_name,
                unit=medicine.unit,
                reorder_level=medicine.reorder_level,
                is_active=medicine.is_active,
                total_stock=total_stock,
                available_stock=available_stock,
                expired_stock=expired_stock,
                is_low_stock=(
                    medicine.is_active
                    and medicine.reorder_level > 0
                    and available_stock < medicine.reorder_level
                ),
                batch_count=len(summaries),
                batches=summaries,
            )
        )

    return results
