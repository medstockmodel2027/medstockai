from typing import Optional
from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.database import get_db
from app.models.purchase import PurchaseInvoice, PurchaseInvoiceLine
from app.schemas.purchase import (
    PurchaseImportConfirmRequest,
    PurchaseImportPreviewResponse,
    PurchaseInvoiceListResponse,
    PurchaseInvoiceResponse,
)
from app.services.ledger import LedgerConflictError, LedgerNotFoundError, LedgerValidationError
from app.services.purchase_import import (
    MAX_CSV_UPLOAD_BYTES,
    PurchaseImportConflictError,
    PurchaseImportNotFoundError,
    PurchaseImportTooLargeError,
    PurchaseImportValidationError,
    build_csv_sample_content,
    build_csv_template_content,
    confirm_purchase_import,
    preview_purchase_csv,
)

router = APIRouter(prefix="/purchases", tags=["Purchase Invoice CSV Import"])


@router.get(
    "/import/template",
    status_code=status.HTTP_200_OK,
    summary="Download standard Purchase Invoice CSV template",
    description="Downloads an empty UTF-8 CSV template containing all supported purchase invoice columns.",
)
def download_purchase_csv_template() -> Response:
    content = build_csv_template_content()
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="purchase_invoice_template.csv"',
        },
    )


@router.get(
    "/import/sample",
    status_code=status.HTTP_200_OK,
    summary="Download sample valid Purchase Invoice CSV",
    description="Downloads a sample valid multi-line UTF-8 CSV invoice matching the standard template.",
)
def download_purchase_csv_sample() -> Response:
    content = build_csv_sample_content()
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="purchase_invoice_sample.csv"',
        },
    )


@router.post(
    "/import/preview",
    response_model=PurchaseImportPreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Stage A: Preview and validate a purchase invoice CSV",
    description=(
        "Parses and validates a UTF-8 CSV purchase invoice against Medicine Master, "
        "existing batches, and previously imported invoices without mutating the database."
    ),
)
async def preview_purchase_import(
    file: UploadFile = File(..., description="UTF-8 CSV file exported from pharmacy billing software"),
    db: Session = Depends(get_db),
) -> PurchaseImportPreviewResponse:
    file_bytes = await file.read(MAX_CSV_UPLOAD_BYTES + 1)
    try:
        return preview_purchase_csv(
            db,
            file_bytes=file_bytes,
            filename=file.filename,
            content_type=file.content_type,
        )
    except PurchaseImportTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=str(exc),
        ) from exc
    except PurchaseImportValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.post(
    "/import/confirm",
    response_model=PurchaseInvoiceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Stage B: Confirm and atomically import a purchase invoice",
    description=(
        "Creates the PurchaseInvoice and lines, registers or updates batches, and posts "
        "PURCHASE movements through the Inventory Transaction Ledger in one atomic transaction."
    ),
)
def confirm_purchase_invoice_import(
    payload: PurchaseImportConfirmRequest,
    idempotency_key_header: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> PurchaseInvoiceResponse:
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
        invoice = confirm_purchase_import(db, effective_payload)
    except (PurchaseImportConflictError, LedgerConflictError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (PurchaseImportNotFoundError, LedgerNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (PurchaseImportValidationError, LedgerValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return PurchaseInvoiceResponse.from_orm_invoice(invoice)


@router.get(
    "",
    response_model=PurchaseInvoiceListResponse,
    status_code=status.HTTP_200_OK,
    summary="List imported purchase invoices",
    description="Returns paginated purchase invoices (newest first) with line item details.",
)
def list_purchase_invoices(
    skip: int = Query(0, ge=0, description="Pagination offset"),
    limit: int = Query(20, ge=1, le=100, description="Maximum invoices to return"),
    supplier_name: Optional[str] = Query(None, description="Case-insensitive filter by supplier name"),
    db: Session = Depends(get_db),
) -> PurchaseInvoiceListResponse:
    count_stmt = select(func.count()).select_from(PurchaseInvoice)
    list_stmt = (
        select(PurchaseInvoice)
        .options(
            selectinload(PurchaseInvoice.lines).joinedload(PurchaseInvoiceLine.medicine)
        )
    )

    if supplier_name and supplier_name.strip():
        term = f"%{supplier_name.strip().lower()}%"
        count_stmt = count_stmt.where(func.lower(PurchaseInvoice.supplier_name).like(term))
        list_stmt = list_stmt.where(func.lower(PurchaseInvoice.supplier_name).like(term))

    total = db.scalar(count_stmt) or 0
    invoices = (
        db.execute(
            list_stmt.order_by(PurchaseInvoice.created_at.desc(), PurchaseInvoice.id.desc())
            .offset(skip)
            .limit(limit)
        )
        .scalars()
        .all()
    )

    return PurchaseInvoiceListResponse(
        items=[PurchaseInvoiceResponse.from_orm_invoice(inv) for inv in invoices],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/{invoice_id}",
    response_model=PurchaseInvoiceResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a purchase invoice by ID",
    description="Returns full invoice metadata and line items for a single imported purchase invoice.",
)
def get_purchase_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
) -> PurchaseInvoiceResponse:
    invoice = (
        db.query(PurchaseInvoice)
        .options(
            selectinload(PurchaseInvoice.lines).joinedload(PurchaseInvoiceLine.medicine)
        )
        .filter(PurchaseInvoice.id == invoice_id)
        .first()
    )
    if not invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Purchase invoice with id {invoice_id} not found.",
        )
    return PurchaseInvoiceResponse.from_orm_invoice(invoice)
