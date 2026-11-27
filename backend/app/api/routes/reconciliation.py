from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.reconciliation import (
    PhysicalCompareRequest,
    PhysicalCompareResponse,
    ReconciliationAdjustRequest,
    ReconciliationAdjustResponse,
    ReconciliationReportResponse,
)
from app.services.ledger import LedgerConflictError, LedgerValidationError
from app.services.reconciliation import (
    ReconciliationNotFoundError,
    apply_reconciliation_adjustment,
    compare_physical_counts,
    generate_reconciliation_report,
)

router = APIRouter(prefix="/reconciliation", tags=["Inventory Reconciliation"])


@router.get(
    "",
    response_model=ReconciliationReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate system inventory reconciliation report",
    description=(
        "Compares opening stock, purchases, returns, sales, expiry write-offs, and adjustments "
        "against batch current_stock across all batches and medicines without modifying stock."
    ),
)
def get_reconciliation_report(
    medicine_id: Optional[int] = Query(None, gt=0, description="Optional filter by medicine ID"),
    db: Session = Depends(get_db),
) -> ReconciliationReportResponse:
    return generate_reconciliation_report(db, medicine_id=medicine_id)


@router.post(
    "/physical-compare",
    response_model=PhysicalCompareResponse,
    status_code=status.HTTP_200_OK,
    summary="Compare physical shelf counts against system batch stock (read-only)",
)
def post_physical_compare(
    payload: PhysicalCompareRequest,
    db: Session = Depends(get_db),
) -> PhysicalCompareResponse:
    try:
        return compare_physical_counts(db, payload)
    except ReconciliationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/adjust",
    response_model=ReconciliationAdjustResponse,
    status_code=status.HTTP_200_OK,
    summary="Record an explicit auditable stock adjustment from reconciliation",
    description=(
        "Posts a signed ADJUSTMENT entry via the immutable ledger with a mandatory audit reason."
    ),
)
def post_reconciliation_adjust(
    payload: ReconciliationAdjustRequest,
    db: Session = Depends(get_db),
) -> ReconciliationAdjustResponse:
    try:
        return apply_reconciliation_adjustment(db, payload)
    except ReconciliationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except LedgerConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except LedgerValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
