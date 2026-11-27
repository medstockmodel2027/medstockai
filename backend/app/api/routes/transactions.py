from datetime import date, datetime, time, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.models.inventory_transaction import InventoryTransaction, TransactionType
from app.schemas.transaction import (
    TransactionCreate,
    TransactionListResponse,
    TransactionResponse,
)
from app.services.ledger import (
    LedgerConflictError,
    LedgerNotFoundError,
    LedgerValidationError,
    record_stock_transaction,
)

router = APIRouter(prefix="/transactions", tags=["Inventory Transaction Ledger"])


@router.post(
    "",
    response_model=TransactionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a stock movement transaction",
    description=(
        "Appends an immutable inventory transaction against an existing batch and updates "
        "batch current_stock atomically. Supports PURCHASE (+), RETURN (+), SALE (-), "
        "EXPIRY (-), and signed ADJUSTMENT (+N or -N)."
    ),
)
def create_transaction(
    payload: TransactionCreate,
    idempotency_key_header: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    effective_payload = payload
    if effective_payload.idempotency_key is None and idempotency_key_header is not None:
        cleaned_header = idempotency_key_header.strip()
        if not cleaned_header:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Idempotency-Key header cannot be empty or blank when provided.",
            )
        if len(cleaned_header) > 128:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Idempotency-Key header must not exceed 128 characters.",
            )
        effective_payload = effective_payload.model_copy(
            update={"idempotency_key": cleaned_header}
        )

    try:
        tx = record_stock_transaction(db, effective_payload)
    except LedgerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except LedgerConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except LedgerValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return TransactionResponse.from_orm_transaction(tx)


@router.get(
    "",
    response_model=TransactionListResponse,
    status_code=status.HTTP_200_OK,
    summary="List inventory transactions",
    description="Retrieve paginated append-only ledger entries with filters for medicine, batch, type, and date range.",
)
def list_transactions(
    skip: int = Query(0, ge=0, description="Offset for pagination"),
    limit: int = Query(20, ge=1, le=100, description="Number of records to return"),
    medicine_id: Optional[int] = Query(None, gt=0, description="Filter by medicine ID"),
    batch_id: Optional[int] = Query(None, gt=0, description="Filter by batch ID"),
    transaction_type: Optional[TransactionType] = Query(
        None,
        description="Filter by transaction type (PURCHASE, SALE, ADJUSTMENT, RETURN, EXPIRY)",
    ),
    start_date: Optional[date] = Query(None, description="Inclusive start date (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="Inclusive end date (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
) -> TransactionListResponse:
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_date cannot be later than end_date.",
        )

    query = db.query(InventoryTransaction).options(
        joinedload(InventoryTransaction.medicine),
        joinedload(InventoryTransaction.batch),
    )

    if medicine_id is not None:
        query = query.filter(InventoryTransaction.medicine_id == medicine_id)
    if batch_id is not None:
        query = query.filter(InventoryTransaction.batch_id == batch_id)
    if transaction_type is not None:
        query = query.filter(InventoryTransaction.transaction_type == transaction_type.value)
    if start_date is not None:
        query = query.filter(
            InventoryTransaction.created_at >= datetime.combine(start_date, time.min)
        )
    if end_date is not None:
        next_day = datetime.combine(end_date + timedelta(days=1), time.min)
        query = query.filter(InventoryTransaction.created_at < next_day)

    total = query.count()
    rows = (
        query.order_by(InventoryTransaction.created_at.desc(), InventoryTransaction.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )

    items = [TransactionResponse.from_orm_transaction(tx) for tx in rows]
    return TransactionListResponse(
        items=items,
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/{transaction_id}",
    response_model=TransactionResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve transaction by ID",
    description="Fetch a single immutable inventory transaction entry by its integer ID.",
)
def get_transaction(
    transaction_id: int,
    db: Session = Depends(get_db),
) -> TransactionResponse:
    tx = (
        db.query(InventoryTransaction)
        .options(
            joinedload(InventoryTransaction.medicine),
            joinedload(InventoryTransaction.batch),
        )
        .filter(InventoryTransaction.id == transaction_id)
        .first()
    )
    if not tx:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Transaction with id {transaction_id} not found.",
        )
    return TransactionResponse.from_orm_transaction(tx)
