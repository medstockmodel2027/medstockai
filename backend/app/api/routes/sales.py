from datetime import date, datetime, time, timedelta
from typing import Optional
from fastapi import APIRouter, Body, Depends, File, Header, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.models.sales import SalesBatchAllocation, SalesImportStatus, SalesInvoice, SalesInvoiceLine
from app.schemas.sales import (
    SalesCancelRequest,
    SalesCancelResponse,
    SalesImportConfirmRequest,
    SalesImportConfirmResponse,
    SalesImportPreviewResponse,
    SalesInvoiceListResponse,
    SalesInvoiceResponse,
    SalesReturnRequest,
    SalesReturnResponse,
)
from app.schemas.transaction import TransactionResponse
from app.services.ledger import LedgerConflictError, LedgerNotFoundError, LedgerValidationError
from app.services.sales_import import (
    MAX_SALES_CSV_UPLOAD_BYTES,
    SalesImportConflictError,
    SalesImportNotFoundError,
    SalesImportTooLargeError,
    SalesImportValidationError,
    build_sales_csv_sample_content,
    build_sales_csv_template_content,
    cancel_sales_invoice,
    confirm_sales_import,
    preview_sales_csv,
    record_sales_return,
)

router = APIRouter(prefix="/sales", tags=["Sales & POS Import"])


@router.get(
    "/import/template",
    status_code=status.HTTP_200_OK,
    summary="Download standard Sales / POS CSV template",
    description="Downloads a UTF-8 CSV header template for pharmacy POS / billing sales exports.",
)
def download_sales_csv_template() -> Response:
    return Response(
        content=build_sales_csv_template_content(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="sales_invoice_template.csv"',
        },
    )


@router.get(
    "/import/sample",
    status_code=status.HTTP_200_OK,
    summary="Download sample valid Sales / POS CSV",
    description="Downloads a sample valid UTF-8 sales CSV export matching the standard template.",
)
def download_sales_csv_sample() -> Response:
    return Response(
        content=build_sales_csv_sample_content(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="sales_invoice_sample.csv"',
        },
    )


@router.post(
    "/import/preview",
    response_model=SalesImportPreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Stage A: Preview and validate a sales CSV",
    description=(
        "Validates POS CSV structure, matches Medicine Master, simulates FEFO batch allocation "
        "excluding expired batches, detects duplicate and cancelled bills, and mutates zero DB rows."
    ),
)
async def preview_sales_import(
    file: UploadFile = File(..., description="UTF-8 CSV file exported from pharmacy POS billing software"),
    db: Session = Depends(get_db),
) -> SalesImportPreviewResponse:
    file_bytes = await file.read(MAX_SALES_CSV_UPLOAD_BYTES + 1)
    try:
        return preview_sales_csv(
            db,
            file_bytes=file_bytes,
            filename=file.filename,
            content_type=file.content_type,
        )
    except SalesImportTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=str(exc),
        ) from exc
    except SalesImportValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.post(
    "/import/confirm",
    response_model=SalesImportConfirmResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Stage B: Confirm and atomically import sales invoices",
    description=(
        "Allocates non-expired batches using FEFO, records SALE transactions in the Inventory "
        "Transaction Ledger, and persists SalesInvoice/Lines/Allocations atomically per invoice."
    ),
)
def confirm_sales_invoice_import(
    payload: SalesImportConfirmRequest,
    idempotency_key_header: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> SalesImportConfirmResponse:
    effective_payload = payload
    if effective_payload.idempotency_key is None and idempotency_key_header is not None:
        cleaned = idempotency_key_header.strip()
        if not cleaned:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Idempotency-Key header cannot be empty or blank when provided.",
            )
        if len(cleaned) > 128:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Idempotency-Key header must not exceed 128 characters.",
            )
        effective_payload = effective_payload.model_copy(update={"idempotency_key": cleaned})

    try:
        return confirm_sales_import(db, effective_payload)
    except (SalesImportConflictError, LedgerConflictError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (SalesImportNotFoundError, LedgerNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (SalesImportValidationError, LedgerValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.get(
    "",
    response_model=SalesInvoiceListResponse,
    status_code=status.HTTP_200_OK,
    summary="List sales invoices",
    description="Retrieve paginated imported and cancelled sales invoices with optional status and date filters.",
)
def list_sales_invoices(
    skip: int = Query(0, ge=0, description="Pagination offset"),
    limit: int = Query(20, ge=1, le=100, description="Maximum invoices to return"),
    import_status: Optional[SalesImportStatus] = Query(None, description="Filter by COMPLETED or CANCELLED"),
    start_date: Optional[date] = Query(None, description="Inclusive start date (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="Inclusive end date (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
) -> SalesInvoiceListResponse:
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_date cannot be later than end_date.",
        )

    count_stmt = select(func.count()).select_from(SalesInvoice)
    list_stmt = select(SalesInvoice).options(
        selectinload(SalesInvoice.lines).joinedload(SalesInvoiceLine.medicine),
        selectinload(SalesInvoice.lines)
        .selectinload(SalesInvoiceLine.batch_allocations)
        .joinedload(SalesBatchAllocation.batch),
    )

    if import_status is not None:
        count_stmt = count_stmt.where(SalesInvoice.import_status == import_status.value)
        list_stmt = list_stmt.where(SalesInvoice.import_status == import_status.value)
    if start_date is not None:
        start_dt = datetime.combine(start_date, time.min)
        count_stmt = count_stmt.where(SalesInvoice.invoice_datetime >= start_dt)
        list_stmt = list_stmt.where(SalesInvoice.invoice_datetime >= start_dt)
    if end_date is not None:
        end_dt = datetime.combine(end_date + timedelta(days=1), time.min)
        count_stmt = count_stmt.where(SalesInvoice.invoice_datetime < end_dt)
        list_stmt = list_stmt.where(SalesInvoice.invoice_datetime < end_dt)

    total = db.scalar(count_stmt) or 0
    rows = (
        db.execute(
            list_stmt.order_by(SalesInvoice.invoice_datetime.desc(), SalesInvoice.id.desc())
            .offset(skip)
            .limit(limit)
        )
        .scalars()
        .all()
    )

    return SalesInvoiceListResponse(
        items=[SalesInvoiceResponse.from_orm_invoice(inv) for inv in rows],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/{invoice_id}",
    response_model=SalesInvoiceResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a sales invoice by ID",
    description="Returns full sales invoice metadata, lines, batch allocations, and cancellation state.",
)
def get_sales_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
) -> SalesInvoiceResponse:
    invoice = (
        db.query(SalesInvoice)
        .options(
            selectinload(SalesInvoice.lines).joinedload(SalesInvoiceLine.medicine),
            selectinload(SalesInvoice.lines)
            .selectinload(SalesInvoiceLine.batch_allocations)
            .joinedload(SalesBatchAllocation.batch),
        )
        .filter(SalesInvoice.id == invoice_id)
        .first()
    )
    if not invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Sales invoice with id {invoice_id} not found.",
        )
    return SalesInvoiceResponse.from_orm_invoice(invoice)


@router.post(
    "/{invoice_id}/cancel",
    response_model=SalesCancelResponse,
    status_code=status.HTTP_200_OK,
    summary="Cancel a sales invoice and reverse stock via ledger",
    description=(
        "Marks a previously imported COMPLETED sales invoice as CANCELLED and creates compensating "
        "ADJUSTMENT (SALE_CANCELLATION) ledger transactions for every allocated batch. Prevents duplicate reversals."
    ),
)
def cancel_sales_invoice_endpoint(
    invoice_id: int,
    payload: Optional[SalesCancelRequest] = Body(default=None),
    idempotency_key_header: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> SalesCancelResponse:
    reason = payload.reason if payload else None
    idem_key = payload.idempotency_key if payload else None
    if idem_key is None and idempotency_key_header is not None:
        cleaned = idempotency_key_header.strip()
        if not cleaned:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Idempotency-Key header cannot be empty or blank when provided.",
            )
        idem_key = cleaned

    try:
        invoice, reversal_txs = cancel_sales_invoice(
            db,
            invoice_id=invoice_id,
            reason=reason,
            idempotency_key=idem_key,
        )
    except SalesImportNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (SalesImportConflictError, LedgerConflictError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (SalesImportValidationError, LedgerValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return SalesCancelResponse(
        invoice=SalesInvoiceResponse.from_orm_invoice(invoice),
        reversal_transactions=[
            TransactionResponse.from_orm_transaction(tx) for tx in reversal_txs
        ],
    )


@router.post(
    "/{invoice_id}/return",
    response_model=SalesReturnResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a customer return against a completed sale",
    description=(
        "Posts a RETURN transaction through the Inventory Transaction Ledger referencing the original "
        "SalesInvoice ID. Distinct from sales cancellation reversals."
    ),
)
def record_customer_return_endpoint(
    invoice_id: int,
    payload: SalesReturnRequest,
    idempotency_key_header: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> SalesReturnResponse:
    idem_key = payload.idempotency_key
    if idem_key is None and idempotency_key_header is not None:
        cleaned = idempotency_key_header.strip()
        if not cleaned:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Idempotency-Key header cannot be empty or blank when provided.",
            )
        idem_key = cleaned

    try:
        invoice, tx = record_sales_return(
            db,
            invoice_id=invoice_id,
            medicine_id=payload.medicine_id,
            quantity=payload.quantity,
            batch_id=payload.batch_id,
            notes=payload.notes,
            idempotency_key=idem_key,
        )
    except (SalesImportNotFoundError, LedgerNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (SalesImportConflictError, LedgerConflictError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (SalesImportValidationError, LedgerValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return SalesReturnResponse(
        sales_invoice_id=invoice.id,
        invoice_number=invoice.invoice_number,
        transaction=TransactionResponse.from_orm_transaction(tx),
    )
