import csv
import hashlib
import io
from collections import defaultdict
from datetime import date, datetime, time, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Dict, List, Optional, Tuple
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.database import sanitize_error
from app.models.batch import Batch
from app.models.inventory_transaction import InventoryTransaction, TransactionType
from app.models.medicine import Medicine
from app.models.sales import (
    SalesBatchAllocation,
    SalesImportStatus,
    SalesInvoice,
    SalesInvoiceLine,
)
from app.schemas.sales import (
    SalesFefoAllocationPreview,
    SalesImportConfirmRequest,
    SalesImportConfirmResponse,
    SalesImportInvoiceInput,
    SalesImportLineInput,
    SalesImportPreviewResponse,
    SalesImportRowPreview,
    SalesInvoicePreviewGroup,
    SalesInvoiceResponse,
    SalesUnmatchedMedicineItem,
)
from app.schemas.transaction import TransactionCreate
from app.services.ledger import LedgerError, record_stock_transaction


MAX_SALES_CSV_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_SALES_CSV_ROWS = 5000

SALES_TEMPLATE_HEADERS = [
    "invoice_number",
    "invoice_date",
    "medicine_name",
    "brand_name",
    "quantity",
    "selling_price",
    "discount",
    "gst_percent",
    "customer_reference",
    "import_source",
    "status",
]

REQUIRED_SALES_CSV_HEADERS = {
    "invoice_number",
    "invoice_date",
    "medicine_name",
    "quantity",
    "selling_price",
}

ALLOWED_SALES_CSV_CONTENT_TYPES = {
    "text/csv",
    "application/csv",
    "application/vnd.ms-excel",
    "text/plain",
    "application/octet-stream",
}

CANCELLED_STATUS_VALUES = {"CANCELLED", "CANCELED", "VOID", "VOIDED"}


class SalesImportError(Exception):
    """Base exception for sales import and reversal operations."""


class SalesImportTooLargeError(SalesImportError):
    """Raised when uploaded CSV exceeds MAX_SALES_CSV_UPLOAD_BYTES."""


class SalesImportValidationError(SalesImportError):
    """Raised on invalid CSV structure, validation errors, or invalid return requests."""


class SalesImportConflictError(SalesImportError):
    """Raised on duplicate invoices, duplicate confirmations, insufficient stock, or duplicate reversals."""


class SalesImportNotFoundError(SalesImportError):
    """Raised when a requested sales invoice does not exist."""


def compute_sales_line_amounts(
    quantity: int,
    selling_price: Decimal,
    discount: Decimal = Decimal("0.00"),
    gst_percent: Decimal = Decimal("0.00"),
) -> Tuple[Decimal, Decimal]:
    """
    Calculate (tax_amount, total_line_amount) using Decimal precision:
    gross = quantity * selling_price
    taxable = gross - discount
    tax_amount = taxable * (gst_percent / 100)
    total_line_amount = taxable + tax_amount
    """
    gross = Decimal(quantity) * selling_price
    if discount > gross:
        raise SalesImportValidationError(
            f"Discount ({discount}) cannot exceed line gross amount ({gross})."
        )
    taxable = gross - discount
    tax_amount = ((taxable * gst_percent) / Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    total_line_amount = (taxable + tax_amount).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return tax_amount, total_line_amount


def build_sales_csv_template_content() -> str:
    """Return standard UTF-8 sales CSV template header."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(SALES_TEMPLATE_HEADERS)
    return buf.getvalue()


def build_sales_csv_sample_content() -> str:
    """Return a sample valid daily POS sales CSV matching the standard template."""
    now_str = datetime.now().replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S")
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(SALES_TEMPLATE_HEADERS)
    writer.writerow([
        "POS-2026-5001",
        now_str,
        "Paracetamol 650mg",
        "Dolo 650",
        "2",
        "32.00",
        "0.00",
        "12.00",
        "WALKIN-01",
        "MARG_POS_1",
        "COMPLETED",
    ])
    writer.writerow([
        "POS-2026-5001",
        now_str,
        "Amoxicillin 500mg",
        "Mox 500",
        "1",
        "95.00",
        "5.00",
        "12.00",
        "WALKIN-01",
        "MARG_POS_1",
        "COMPLETED",
    ])
    return buf.getvalue()


def _parse_invoice_datetime(raw: Optional[str], errors: List[str]) -> Optional[datetime]:
    text = (raw or "").strip()
    if not text:
        errors.append("invoice_date is required.")
        return None
    normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        if len(text) == 10 and text[4] == "-" and text[7] == "-":
            parsed_date = date.fromisoformat(text)
            return datetime.combine(parsed_date, time.min)
        parsed_dt = datetime.fromisoformat(normalized)
        return parsed_dt
    except ValueError:
        errors.append(
            f"Invalid invoice_date '{text}': expected YYYY-MM-DD or YYYY-MM-DD HH:MM:SS."
        )
        return None


def _parse_int(
    raw: Optional[str],
    field_name: str,
    errors: List[str],
    *,
    min_value: int = 1,
) -> Optional[int]:
    text = (raw or "").strip()
    if not text:
        errors.append(f"{field_name} is required.")
        return None
    try:
        value = int(text)
    except ValueError:
        errors.append(f"Invalid {field_name} '{text}': must be an integer.")
        return None
    if value < min_value:
        errors.append(f"Invalid {field_name} ({value}): must be >= {min_value}.")
        return None
    return value


def _parse_decimal(
    raw: Optional[str],
    field_name: str,
    errors: List[str],
    *,
    default: Optional[Decimal] = None,
    min_value: Decimal = Decimal("0.00"),
    max_value: Optional[Decimal] = None,
) -> Optional[Decimal]:
    text = (raw or "").strip()
    if not text:
        if default is not None:
            return default
        errors.append(f"{field_name} is required.")
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        errors.append(f"Invalid {field_name} '{text}': must be a valid decimal number.")
        return None
    if not value.is_finite():
        errors.append(f"Invalid {field_name} '{text}': must be finite.")
        return None
    if value < min_value:
        errors.append(f"Invalid {field_name} ({value}): cannot be negative.")
        return None
    if max_value is not None and value > max_value:
        errors.append(f"Invalid {field_name} ({value}): must be <= {max_value}.")
        return None
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _match_medicine_for_row(
    db: Session,
    medicine_name: str,
    brand_name: Optional[str],
) -> Tuple[Optional[Medicine], str, List[str], List[str]]:
    clean_name = medicine_name.strip()
    clean_brand = brand_name.strip() if brand_name and brand_name.strip() else None
    canonical = Medicine.compute_canonical_key(clean_name, clean_brand)

    med = db.execute(select(Medicine).where(Medicine.canonical_key == canonical)).scalars().first()
    if med:
        if not med.is_active:
            return (
                med,
                "inactive",
                [f"Matched medicine '{med.medicine_name}' (ID {med.id}) is inactive and cannot be sold."],
                [],
            )
        return med, "matched", [], []

    if clean_brand is None:
        candidates = (
            db.execute(
                select(Medicine).where(func.lower(Medicine.medicine_name) == clean_name.lower())
            )
            .scalars()
            .all()
        )
        if len(candidates) == 1:
            med = candidates[0]
            if not med.is_active:
                return (
                    med,
                    "inactive",
                    [f"Matched medicine '{med.medicine_name}' (ID {med.id}) is inactive and cannot be sold."],
                    [],
                )
            warn = (
                f"Matched '{clean_name}' to brand '{med.brand_name}' (ID {med.id}) "
                "because brand_name was omitted."
            )
            return med, "matched", [], [warn]
        if len(candidates) > 1:
            brands = ", ".join([c.brand_name or "(unbranded)" for c in candidates])
            return (
                None,
                "ambiguous",
                [
                    f"Ambiguous medicine '{clean_name}': multiple brands exist ({brands}). "
                    "Specify brand_name in CSV."
                ],
                [],
            )

    brand_label = f" (brand: '{clean_brand}')" if clean_brand else ""
    return (
        None,
        "unmatched",
        [f"Medicine '{clean_name}'{brand_label} does not exist in Medicine Master."],
        [],
    )


def _validate_and_decode_sales_csv(
    file_bytes: bytes,
    filename: Optional[str],
    content_type: Optional[str],
) -> Tuple[List[str], List[Dict[str, str]]]:
    if len(file_bytes) == 0:
        raise SalesImportValidationError("Uploaded CSV file is empty.")
    if len(file_bytes) > MAX_SALES_CSV_UPLOAD_BYTES:
        raise SalesImportTooLargeError(
            f"Uploaded CSV exceeds the {MAX_SALES_CSV_UPLOAD_BYTES // (1024 * 1024)} MB size limit."
        )
    if filename and not filename.strip().lower().endswith(".csv"):
        raise SalesImportValidationError("Invalid file type: only .csv files are accepted.")

    if content_type:
        base_ct = content_type.split(";", 1)[0].strip().lower()
        if base_ct and base_ct not in ALLOWED_SALES_CSV_CONTENT_TYPES:
            raise SalesImportValidationError(
                f"Unsupported content type '{base_ct}'. Upload a UTF-8 CSV file."
            )

    try:
        decoded = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SalesImportValidationError(
            "Invalid file encoding: CSV file must be valid UTF-8 text."
        ) from exc

    if not decoded.strip():
        raise SalesImportValidationError("Uploaded CSV file contains no data.")

    reader = csv.DictReader(io.StringIO(decoded, newline=""))
    if not reader.fieldnames:
        raise SalesImportValidationError("CSV file is missing a header row.")

    normalized_headers: List[str] = []
    for col in reader.fieldnames:
        clean_col = (col or "").strip().lower()
        if not clean_col:
            raise SalesImportValidationError("CSV header contains an empty column name.")
        normalized_headers.append(clean_col)

    if len(normalized_headers) != len(set(normalized_headers)):
        raise SalesImportValidationError("CSV header contains duplicate column names.")

    missing = REQUIRED_SALES_CSV_HEADERS - set(normalized_headers)
    if missing:
        raise SalesImportValidationError(
            f"Missing required CSV columns: {', '.join(sorted(missing))}."
        )

    reader.fieldnames = normalized_headers
    parsed_rows: List[Dict[str, str]] = []
    for idx, raw_row in enumerate(reader, start=1):
        if idx > MAX_SALES_CSV_ROWS:
            raise SalesImportValidationError(
                f"CSV exceeds maximum allowed {MAX_SALES_CSV_ROWS} rows per import."
            )
        if all((v is None or str(v).strip() == "") for k, v in raw_row.items() if k is not None):
            continue
        parsed_rows.append(raw_row)

    if not parsed_rows:
        raise SalesImportValidationError("CSV file contains headers but no data rows.")

    return normalized_headers, parsed_rows


def _is_cancelled_row(raw_row: Dict[str, str]) -> bool:
    status_val = (
        raw_row.get("status")
        or raw_row.get("bill_status")
        or raw_row.get("invoice_status")
        or ""
    ).strip().upper()
    if status_val in CANCELLED_STATUS_VALUES:
        return True
    is_cancelled_flag = (raw_row.get("is_cancelled") or "").strip().lower()
    return is_cancelled_flag in {"true", "1", "yes"}


def preview_sales_csv(
    db: Session,
    file_bytes: bytes,
    filename: Optional[str] = None,
    content_type: Optional[str] = None,
) -> SalesImportPreviewResponse:
    """
    Stage A: Validate daily POS CSV, match Medicine Master, simulate FEFO allocation
    excluding expired batches, detect duplicates & cancelled bills, without DB writes.
    """
    _, raw_rows = _validate_and_decode_sales_csv(file_bytes, filename, content_type)
    file_checksum = hashlib.sha256(file_bytes).hexdigest()

    today = date.today()
    global_errors: List[str] = []
    global_warnings: List[str] = []
    unmatched_medicines: List[SalesUnmatchedMedicineItem] = []
    row_previews: List[SalesImportRowPreview] = []

    existing_file_match = db.execute(
        select(SalesInvoice.id).where(SalesInvoice.file_checksum == file_checksum)
    ).first()
    is_previously_imported_file = existing_file_match is not None
    if is_previously_imported_file:
        global_warnings.append(
            "A file with this exact SHA-256 checksum was previously processed; "
            "any already-imported invoice numbers will be rejected as duplicates."
        )

    # In-memory simulated batch stock cache for FEFO preview across lines/invoices
    simulated_batch_stock: Dict[int, int] = {}
    medicine_batches_cache: Dict[int, List[Batch]] = {}
    medicine_expired_stock_cache: Dict[int, int] = {}

    def _get_medicine_batches(med_id: int) -> Tuple[List[Batch], int]:
        if med_id not in medicine_batches_cache:
            all_batches = (
                db.query(Batch)
                .filter(Batch.medicine_id == med_id, Batch.current_stock > 0)
                .order_by(Batch.expiry_date.asc(), Batch.id.asc())
                .all()
            )
            eligible: List[Batch] = []
            expired_qty = 0
            for b in all_batches:
                if b.expiry_date < today:
                    expired_qty += b.current_stock
                else:
                    eligible.append(b)
                    simulated_batch_stock[b.id] = b.current_stock
            medicine_batches_cache[med_id] = eligible
            medicine_expired_stock_cache[med_id] = expired_qty
        return medicine_batches_cache[med_id], medicine_expired_stock_cache[med_id]

    # Track per-invoice aggregation
    invoice_order: List[str] = []
    invoice_groups: Dict[str, dict] = {}
    valid_count = 0
    error_count = 0
    total_qty = 0
    total_amount = Decimal("0.00")
    total_tax = Decimal("0.00")
    total_discount = Decimal("0.00")

    for row_idx, raw_row in enumerate(raw_rows, start=1):
        row_errors: List[str] = []
        row_warnings: List[str] = []

        if None in raw_row:
            row_errors.append("Row contains extra values beyond the CSV header columns.")

        inv_no = (raw_row.get("invoice_number") or "").strip()
        if not inv_no:
            row_errors.append("invoice_number is required.")

        inv_dt = _parse_invoice_datetime(raw_row.get("invoice_date"), row_errors)
        is_cancelled = _is_cancelled_row(raw_row)

        med_name = (raw_row.get("medicine_name") or "").strip()
        brand_name = (raw_row.get("brand_name") or "").strip() or None
        if not med_name:
            row_errors.append("medicine_name is required.")

        qty = _parse_int(raw_row.get("quantity"), "quantity", row_errors, min_value=1)
        selling_price = _parse_decimal(
            raw_row.get("selling_price"),
            "selling_price",
            row_errors,
            min_value=Decimal("0.00"),
        )
        discount = _parse_decimal(
            raw_row.get("discount"),
            "discount",
            row_errors,
            default=Decimal("0.00"),
            min_value=Decimal("0.00"),
        )
        gst_percent = _parse_decimal(
            raw_row.get("gst_percent"),
            "gst_percent",
            row_errors,
            default=Decimal("0.00"),
            min_value=Decimal("0.00"),
            max_value=Decimal("100.00"),
        )

        customer_ref = (raw_row.get("customer_reference") or "").strip() or None
        import_source = (raw_row.get("import_source") or "").strip() or "CSV_IMPORT"

        line_tax: Optional[Decimal] = None
        line_total: Optional[Decimal] = None
        if qty is not None and selling_price is not None and discount is not None and gst_percent is not None:
            try:
                line_tax, line_total = compute_sales_line_amounts(
                    qty, selling_price, discount, gst_percent
                )
            except SalesImportValidationError as exc:
                row_errors.append(str(exc))

        matched_med: Optional[Medicine] = None
        match_status = "invalid"
        if med_name:
            matched_med, match_status, med_errs, med_warns = _match_medicine_for_row(
                db, med_name, brand_name
            )
            if is_cancelled:
                # Cancelled rows are informational/skipped rather than blocking import
                row_warnings.append(
                    f"Invoice '{inv_no or '?'}' is marked CANCELLED and will not be imported as a completed sale."
                )
            else:
                row_errors.extend(med_errs)
                row_warnings.extend(med_warns)
                if match_status in ("unmatched", "ambiguous", "inactive"):
                    unmatched_medicines.append(
                        SalesUnmatchedMedicineItem(
                            row_number=row_idx,
                            invoice_number=inv_no or None,
                            medicine_name=med_name,
                            brand_name=brand_name,
                            reason=med_errs[0] if med_errs else "Unmatched medicine",
                        )
                    )

        # Simulate FEFO allocation for active non-cancelled rows
        proposed_allocs: List[SalesFefoAllocationPreview] = []
        avail_stock: Optional[int] = None
        expired_stock: Optional[int] = None
        if matched_med and not is_cancelled:
            eligible_batches, exp_qty = _get_medicine_batches(matched_med.id)
            avail_stock = sum(simulated_batch_stock[b.id] for b in eligible_batches)
            expired_stock = exp_qty
            if exp_qty > 0 and avail_stock == 0:
                row_warnings.append(
                    f"{exp_qty} unit(s) exist only in expired batches and cannot be sold."
                )
            if qty is not None:
                if avail_stock < qty:
                    row_errors.append(
                        f"Insufficient non-expired stock for '{matched_med.medicine_name}': "
                        f"requested {qty}, available {avail_stock}"
                        + (f" (excluded {exp_qty} expired)" if exp_qty > 0 else "")
                        + "."
                    )
                else:
                    remaining = qty
                    for b in eligible_batches:
                        if remaining == 0:
                            break
                        b_avail = simulated_batch_stock[b.id]
                        if b_avail <= 0:
                            continue
                        take = min(b_avail, remaining)
                        simulated_batch_stock[b.id] = b_avail - take
                        remaining -= take
                        proposed_allocs.append(
                            SalesFefoAllocationPreview(
                                batch_id=b.id,
                                batch_number=b.batch_number,
                                expiry_date=b.expiry_date,
                                quantity_allocated=take,
                            )
                        )
                    if len(proposed_allocs) > 1:
                        row_warnings.append(
                            f"Allocated across {len(proposed_allocs)} batches in FEFO order."
                        )

        group_key = inv_no.lower() if inv_no else f"__missing_{row_idx}"
        if group_key not in invoice_groups:
            invoice_order.append(group_key)
            invoice_groups[group_key] = {
                "invoice_number": inv_no or f"ROW-{row_idx}",
                "invoice_datetime": inv_dt,
                "customer_reference": customer_ref,
                "import_source": import_source,
                "is_cancelled_bill": is_cancelled,
                "errors": [],
                "warnings": [],
                "lines": [],
                "line_count": 0,
                "total_amount": Decimal("0.00"),
                "tax_amount": Decimal("0.00"),
                "discount_amount": Decimal("0.00"),
                "has_row_errors": False,
            }
        grp = invoice_groups[group_key]
        grp["line_count"] += 1

        if is_cancelled != grp["is_cancelled_bill"]:
            row_errors.append(
                f"Inconsistent cancellation status within invoice '{inv_no}'."
            )
            grp["is_cancelled_bill"] = grp["is_cancelled_bill"] or is_cancelled

        if inv_dt and grp["invoice_datetime"] and inv_dt != grp["invoice_datetime"]:
            row_errors.append(
                f"Inconsistent invoice_date '{inv_dt}' within invoice '{inv_no}'."
            )
        if grp["invoice_datetime"] is None and inv_dt is not None:
            grp["invoice_datetime"] = inv_dt

        if row_errors:
            error_count += 1
            grp["has_row_errors"] = True
        else:
            valid_count += 1
            if not is_cancelled:
                assert qty is not None and selling_price is not None and discount is not None and gst_percent is not None
                assert line_tax is not None and line_total is not None
                total_qty += qty
                total_amount += line_total
                total_tax += line_tax
                total_discount += discount
                grp["total_amount"] += line_total
                grp["tax_amount"] += line_tax
                grp["discount_amount"] += discount
                grp["lines"].append(
                    SalesImportLineInput(
                        line_number=len(grp["lines"]) + 1,
                        medicine_id=matched_med.id if matched_med else None,
                        medicine_name=matched_med.medicine_name if matched_med else med_name,
                        brand_name=matched_med.brand_name if matched_med else brand_name,
                        quantity=qty,
                        selling_price=selling_price,
                        discount=discount,
                        gst_percent=gst_percent,
                    )
                )

        row_previews.append(
            SalesImportRowPreview(
                row_number=row_idx,
                invoice_number=inv_no or None,
                invoice_datetime=inv_dt,
                medicine_name=med_name or None,
                brand_name=brand_name,
                matched_medicine_id=matched_med.id if matched_med else None,
                matched_medicine_name=matched_med.medicine_name if matched_med else None,
                matched_brand_name=matched_med.brand_name if matched_med else None,
                match_status="cancelled" if is_cancelled else match_status,
                quantity=qty,
                selling_price=selling_price,
                discount=discount if discount is not None else Decimal("0.00"),
                gst_percent=gst_percent if gst_percent is not None else Decimal("0.00"),
                tax_amount=line_tax,
                total_line_amount=line_total,
                available_non_expired_stock=avail_stock,
                expired_stock=expired_stock,
                proposed_allocations=proposed_allocs,
                is_cancelled_bill=is_cancelled,
                errors=row_errors,
                warnings=row_warnings,
            )
        )

    # Check duplicate invoices in DB & assemble invoice preview summaries
    invoice_summaries: List[SalesInvoicePreviewGroup] = []
    confirm_invoices: List[SalesImportInvoiceInput] = []
    cancelled_invoices: List[str] = []
    duplicate_invoices: List[str] = []

    for gkey in invoice_order:
        grp = invoice_groups[gkey]
        inv_no = grp["invoice_number"]
        canonical = SalesInvoice.compute_canonical_invoice_key(inv_no)
        existing_inv = db.execute(
            select(SalesInvoice).where(SalesInvoice.canonical_invoice_key == canonical)
        ).scalars().first()
        is_dup = existing_inv is not None
        if is_dup:
            duplicate_invoices.append(inv_no)
            grp["errors"].append(
                f"Duplicate sales invoice '{inv_no}' was already imported (ID {existing_inv.id}, "
                f"status={existing_inv.import_status})."
            )

        if grp["is_cancelled_bill"]:
            cancelled_invoices.append(inv_no)
            grp["warnings"].append(
                f"Invoice '{inv_no}' is marked CANCELLED and excluded from import."
            )
            global_warnings.append(
                f"Cancelled bill '{inv_no}' was skipped and will not be imported as a completed sale."
            )

        inv_can_import = (
            not grp["is_cancelled_bill"]
            and not is_dup
            and not grp["has_row_errors"]
            and len(grp["errors"]) == 0
            and grp["invoice_datetime"] is not None
            and len(grp["lines"]) > 0
        )

        if inv_can_import:
            confirm_invoices.append(
                SalesImportInvoiceInput(
                    invoice_number=inv_no,
                    invoice_datetime=grp["invoice_datetime"],
                    customer_reference=grp["customer_reference"],
                    import_source=grp["import_source"],
                    status="COMPLETED",
                    idempotency_key=f"sales-import-{file_checksum[:20]}-{hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:16]}",
                    file_checksum=file_checksum,
                    source_filename=filename,
                    lines=grp["lines"],
                )
            )

        invoice_summaries.append(
            SalesInvoicePreviewGroup(
                invoice_number=inv_no,
                invoice_datetime=grp["invoice_datetime"],
                customer_reference=grp["customer_reference"],
                import_source=grp["import_source"],
                is_cancelled_bill=grp["is_cancelled_bill"],
                is_duplicate_invoice=is_dup,
                can_import=inv_can_import,
                line_count=grp["line_count"],
                total_amount=grp["total_amount"].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                tax_amount=grp["tax_amount"].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                discount_amount=grp["discount_amount"].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                errors=grp["errors"],
                warnings=grp["warnings"],
            )
        )

    if not confirm_invoices and cancelled_invoices and error_count == 0 and not duplicate_invoices:
        global_errors.append("All invoices in the uploaded CSV are cancelled; nothing to import.")

    can_import = (
        error_count == 0
        and len(duplicate_invoices) == 0
        and len(global_errors) == 0
        and len(confirm_invoices) > 0
    )

    confirm_payload = (
        SalesImportConfirmRequest(invoices=confirm_invoices)
        if can_import
        else None
    )

    return SalesImportPreviewResponse(
        can_import=can_import,
        source_filename=filename,
        file_checksum=file_checksum,
        is_previously_imported_file=is_previously_imported_file,
        total_rows=len(row_previews),
        valid_rows=valid_count,
        error_rows=error_count,
        total_invoices=len(invoice_summaries),
        importable_invoices=len(confirm_invoices),
        cancelled_invoices=cancelled_invoices,
        duplicate_invoices=duplicate_invoices,
        total_quantity=total_qty,
        total_amount=total_amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        total_tax_amount=total_tax.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        total_discount_amount=total_discount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        errors=global_errors,
        warnings=global_warnings,
        unmatched_medicines=unmatched_medicines,
        invoices=invoice_summaries,
        rows=row_previews,
        confirm_payload=confirm_payload,
    )


def _resolve_medicine_for_sales_confirm(db: Session, line: SalesImportLineInput) -> Medicine:
    if line.medicine_id is not None:
        med = db.get(Medicine, line.medicine_id)
        if not med:
            raise SalesImportValidationError(
                f"Medicine ID {line.medicine_id} does not exist in Medicine Master."
            )
        if not med.is_active:
            raise SalesImportValidationError(
                f"Medicine '{med.medicine_name}' (ID {med.id}) is inactive and cannot be sold."
            )
        return med

    assert line.medicine_name is not None
    med, _, errors, _ = _match_medicine_for_row(db, line.medicine_name, line.brand_name)
    if errors or med is None:
        raise SalesImportValidationError(
            errors[0] if errors else f"Unmatched medicine '{line.medicine_name}'."
        )
    return med


def _import_single_sales_invoice(
    db: Session,
    inv_in: SalesImportInvoiceInput,
    outer_idem_key: Optional[str],
) -> SalesInvoice:
    """Atomically import a single sales invoice with FEFO batch allocation and SALE ledger entries."""
    if inv_in.status in CANCELLED_STATUS_VALUES:
        raise SalesImportValidationError(
            f"Cancelled bill '{inv_in.invoice_number}' cannot be imported as a completed sale."
        )

    canonical_inv_key = SalesInvoice.compute_canonical_invoice_key(inv_in.invoice_number)
    effective_idem_key = (
        inv_in.idempotency_key
        or outer_idem_key
        or f"sales-import-{hashlib.sha256(canonical_inv_key.encode('utf-8')).hexdigest()[:32]}"
    )

    dup_idem = db.execute(
        select(SalesInvoice).where(SalesInvoice.idempotency_key == effective_idem_key)
    ).scalars().first()
    if dup_idem:
        raise SalesImportConflictError(
            f"Duplicate confirmation rejected: idempotency_key '{effective_idem_key}' "
            f"was already processed (sales invoice ID {dup_idem.id})."
        )

    dup_inv = db.execute(
        select(SalesInvoice).where(SalesInvoice.canonical_invoice_key == canonical_inv_key)
    ).scalars().first()
    if dup_inv:
        raise SalesImportConflictError(
            f"Duplicate sales invoice rejected: '{inv_in.invoice_number}' was already imported "
            f"(ID {dup_inv.id}, status={dup_inv.import_status})."
        )

    today = date.today()

    try:
        invoice = SalesInvoice(
            invoice_number=inv_in.invoice_number,
            canonical_invoice_key=canonical_inv_key,
            invoice_datetime=inv_in.invoice_datetime,
            customer_reference=inv_in.customer_reference,
            total_amount=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            discount_amount=Decimal("0.00"),
            import_source=inv_in.import_source,
            import_status=SalesImportStatus.COMPLETED.value,
            idempotency_key=effective_idem_key,
            file_checksum=inv_in.file_checksum,
            source_filename=inv_in.source_filename,
        )
        db.add(invoice)
        db.flush()

        total_amount = Decimal("0.00")
        total_tax = Decimal("0.00")
        total_discount = Decimal("0.00")

        for idx, line in enumerate(inv_in.lines, start=1):
            line_num = line.line_number or idx
            medicine = _resolve_medicine_for_sales_confirm(db, line)
            line_tax, line_total = compute_sales_line_amounts(
                line.quantity, line.selling_price, line.discount, line.gst_percent
            )
            total_amount += line_total
            total_tax += line_tax
            total_discount += line.discount

            line_row = SalesInvoiceLine(
                sales_invoice_id=invoice.id,
                line_number=line_num,
                medicine_id=medicine.id,
                quantity_sold=line.quantity,
                unit_selling_price=line.selling_price,
                discount=line.discount,
                gst_percent=line.gst_percent,
                tax_amount=line_tax,
                total_line_amount=line_total,
            )
            db.add(line_row)
            db.flush()

            # FEFO batch allocation: non-expired batches with stock > 0, earliest expiry first
            eligible_batches = (
                db.execute(
                    select(Batch)
                    .where(
                        Batch.medicine_id == medicine.id,
                        Batch.expiry_date >= today,
                        Batch.current_stock > 0,
                    )
                    .order_by(Batch.expiry_date.asc(), Batch.id.asc())
                    .with_for_update()
                )
                .scalars()
                .all()
            )

            remaining = line.quantity
            for batch in eligible_batches:
                if remaining == 0:
                    break
                if batch.current_stock <= 0:
                    continue
                take = min(batch.current_stock, remaining)
                remaining -= take

                tx = record_stock_transaction(
                    db,
                    TransactionCreate(
                        medicine_id=medicine.id,
                        batch_id=batch.id,
                        transaction_type=TransactionType.SALE,
                        quantity=take,
                        reference_type="SALES_INVOICE",
                        reference_id=str(invoice.id),
                        notes=f"POS sale invoice {invoice.invoice_number} (line {line_num}, FEFO)",
                        idempotency_key=f"sale-inv-{invoice.id}-line-{line_num}-batch-{batch.id}",
                    ),
                    commit=False,
                )

                alloc = SalesBatchAllocation(
                    sales_invoice_line_id=line_row.id,
                    batch_id=batch.id,
                    inventory_transaction_id=tx.id,
                    quantity_allocated=take,
                )
                db.add(alloc)
                db.flush()

            if remaining > 0:
                avail = line.quantity - remaining
                raise SalesImportConflictError(
                    f"Insufficient non-expired stock for '{medicine.medicine_name}' (ID {medicine.id}) "
                    f"on invoice '{invoice.invoice_number}': requested {line.quantity}, available {avail}."
                )

        invoice.total_amount = total_amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        invoice.tax_amount = total_tax.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        invoice.discount_amount = total_discount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        db.commit()

        loaded = (
            db.query(SalesInvoice)
            .options(
                selectinload(SalesInvoice.lines).joinedload(SalesInvoiceLine.medicine),
                selectinload(SalesInvoice.lines)
                .selectinload(SalesInvoiceLine.batch_allocations)
                .joinedload(SalesBatchAllocation.batch),
            )
            .filter(SalesInvoice.id == invoice.id)
            .first()
        )
        return loaded or invoice

    except (SalesImportError, LedgerError):
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        sanitized = sanitize_error(str(exc.orig if hasattr(exc, "orig") and exc.orig else exc))
        lowered = sanitized.lower()
        if "unique" in lowered or "duplicate" in lowered or "idempotency" in lowered or "canonical" in lowered:
            raise SalesImportConflictError(
                f"Duplicate sales invoice or idempotency conflict for '{inv_in.invoice_number}'."
            ) from exc
        raise SalesImportValidationError(f"Database constraint violation: {sanitized}") from exc
    except Exception:
        db.rollback()
        raise


def confirm_sales_import(
    db: Session,
    payload: SalesImportConfirmRequest,
) -> SalesImportConfirmResponse:
    """
    Stage B: Confirm one or more sales invoices, processing each invoice atomically.
    """
    imported: List[SalesInvoiceResponse] = []
    failed: List[Dict[str, str]] = []

    for idx, inv_in in enumerate(payload.invoices):
        derived_outer_idem = None
        if payload.idempotency_key:
            derived_outer_idem = (
                payload.idempotency_key
                if len(payload.invoices) == 1
                else f"{payload.idempotency_key}:{inv_in.invoice_number.strip().lower()}"
            )

        try:
            saved = _import_single_sales_invoice(db, inv_in, derived_outer_idem)
            imported.append(SalesInvoiceResponse.from_orm_invoice(saved))
        except (SalesImportError, LedgerError) as exc:
            if not payload.continue_on_error:
                raise
            failed.append({"invoice_number": inv_in.invoice_number, "error": str(exc)})

    return SalesImportConfirmResponse(
        imported_count=len(imported),
        failed_count=len(failed),
        invoices=imported,
        failed_invoices=failed,
    )


def cancel_sales_invoice(
    db: Session,
    invoice_id: int,
    reason: Optional[str] = None,
    idempotency_key: Optional[str] = None,
) -> Tuple[SalesInvoice, List[InventoryTransaction]]:
    """
    Cancel a previously imported COMPLETED sales invoice and post compensating
    ADJUSTMENT ledger reversals for every batch allocation, preserving full audit history.
    """
    try:
        invoice = db.execute(
            select(SalesInvoice)
            .where(SalesInvoice.id == invoice_id)
            .with_for_update()
        ).scalars().first()

        if not invoice:
            raise SalesImportNotFoundError(f"Sales invoice with id {invoice_id} not found.")

        if invoice.import_status == SalesImportStatus.CANCELLED.value:
            raise SalesImportConflictError(
                f"Sales invoice '{invoice.invoice_number}' (ID {invoice.id}) is already cancelled."
            )

        effective_rev_key = idempotency_key or f"sale-cancel-{invoice.id}"
        dup_rev = db.execute(
            select(SalesInvoice).where(
                SalesInvoice.reversal_idempotency_key == effective_rev_key
            )
        ).scalars().first()
        if dup_rev:
            raise SalesImportConflictError(
                f"Duplicate cancellation rejected: reversal idempotency key '{effective_rev_key}' "
                f"was already processed."
            )

        lines = (
            db.query(SalesInvoiceLine)
            .options(selectinload(SalesInvoiceLine.batch_allocations))
            .filter(SalesInvoiceLine.sales_invoice_id == invoice.id)
            .order_by(SalesInvoiceLine.line_number.asc())
            .all()
        )

        # Deduct any already-posted customer RETURN quantities against this invoice
        # per batch so cancelling a partially-returned invoice never double-restocks.
        prior_returns_rows = db.execute(
            select(
                InventoryTransaction.batch_id,
                func.coalesce(func.sum(InventoryTransaction.quantity), 0),
            )
            .where(
                InventoryTransaction.reference_type == "SALES_INVOICE",
                InventoryTransaction.reference_id == str(invoice.id),
                InventoryTransaction.transaction_type == TransactionType.RETURN.value,
            )
            .group_by(InventoryTransaction.batch_id)
        ).all()
        remaining_return_credit: Dict[int, int] = {
            batch_id: int(total_ret or 0) for batch_id, total_ret in prior_returns_rows
        }

        reversal_txs: List[InventoryTransaction] = []
        for line in lines:
            for alloc in line.batch_allocations:
                already_ret = remaining_return_credit.get(alloc.batch_id, 0)
                offset = min(alloc.quantity_allocated, already_ret)
                if offset > 0:
                    remaining_return_credit[alloc.batch_id] = already_ret - offset
                net_reverse = alloc.quantity_allocated - offset
                if net_reverse <= 0:
                    continue

                tx = record_stock_transaction(
                    db,
                    TransactionCreate(
                        medicine_id=line.medicine_id,
                        batch_id=alloc.batch_id,
                        transaction_type=TransactionType.ADJUSTMENT,
                        quantity=net_reverse,
                        reference_type="SALE_CANCELLATION",
                        reference_id=str(invoice.id),
                        notes=(
                            f"Compensating reversal for cancelled sale invoice {invoice.invoice_number}"
                            + (f" ({offset} unit(s) already returned)" if offset > 0 else "")
                            + (f" ({reason})" if reason else "")
                        ),
                        idempotency_key=f"sale-cancel-{invoice.id}-alloc-{alloc.id}",
                    ),
                    commit=False,
                )
                reversal_txs.append(tx)

        invoice.import_status = SalesImportStatus.CANCELLED.value
        invoice.cancelled_at = datetime.now(timezone.utc)
        invoice.cancellation_reason = reason or "Cancelled sale reversal"
        invoice.reversal_idempotency_key = effective_rev_key

        db.commit()

        loaded = (
            db.query(SalesInvoice)
            .options(
                selectinload(SalesInvoice.lines).joinedload(SalesInvoiceLine.medicine),
                selectinload(SalesInvoice.lines)
                .selectinload(SalesInvoiceLine.batch_allocations)
                .joinedload(SalesBatchAllocation.batch),
            )
            .filter(SalesInvoice.id == invoice.id)
            .first()
        )
        # Hydrate reversal tx relationships before session closes
        for tx in reversal_txs:
            _ = tx.medicine
            _ = tx.batch

        return loaded or invoice, reversal_txs
    except (SalesImportError, LedgerError):
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        sanitized = sanitize_error(str(exc.orig if hasattr(exc, "orig") and exc.orig else exc))
        raise SalesImportConflictError(
            f"Duplicate or conflicting cancellation request: {sanitized}"
        ) from exc
    except Exception:
        db.rollback()
        raise


def record_sales_return(
    db: Session,
    invoice_id: int,
    medicine_id: int,
    quantity: int,
    batch_id: Optional[int] = None,
    notes: Optional[str] = None,
    idempotency_key: Optional[str] = None,
) -> Tuple[SalesInvoice, InventoryTransaction]:
    """
    Record a customer RETURN transaction referencing an original COMPLETED sales invoice.
    Distinct from sales cancellation reversals: uses TransactionType.RETURN and enforces
    that cumulative returned units do not exceed original sold allocation.
    """
    invoice = (
        db.query(SalesInvoice)
        .options(
            selectinload(SalesInvoice.lines).selectinload(SalesInvoiceLine.batch_allocations)
        )
        .filter(SalesInvoice.id == invoice_id)
        .first()
    )
    if not invoice:
        raise SalesImportNotFoundError(f"Sales invoice with id {invoice_id} not found.")

    if invoice.import_status == SalesImportStatus.CANCELLED.value:
        raise SalesImportConflictError(
            f"Cannot record customer return against cancelled sales invoice '{invoice.invoice_number}'."
        )

    matching_allocs: Dict[int, int] = defaultdict(int)
    for line in invoice.lines:
        if line.medicine_id == medicine_id:
            for alloc in line.batch_allocations:
                matching_allocs[alloc.batch_id] += alloc.quantity_allocated

    if not matching_allocs:
        raise SalesImportValidationError(
            f"Medicine ID {medicine_id} was not sold on sales invoice '{invoice.invoice_number}' (ID {invoice.id})."
        )

    target_batch_id: int
    if batch_id is not None:
        if batch_id not in matching_allocs:
            raise SalesImportValidationError(
                f"Batch ID {batch_id} was not allocated for medicine ID {medicine_id} on sales invoice '{invoice.invoice_number}'."
            )
        target_batch_id = batch_id
    elif len(matching_allocs) == 1:
        target_batch_id = next(iter(matching_allocs.keys()))
    else:
        raise SalesImportValidationError(
            f"Medicine ID {medicine_id} on invoice '{invoice.invoice_number}' spans multiple batches "
            f"({sorted(matching_allocs.keys())}); specify batch_id for the customer return."
        )

    already_returned = db.scalar(
        select(func.coalesce(func.sum(InventoryTransaction.quantity), 0)).where(
            InventoryTransaction.reference_type == "SALES_INVOICE",
            InventoryTransaction.reference_id == str(invoice.id),
            InventoryTransaction.transaction_type == TransactionType.RETURN.value,
            InventoryTransaction.batch_id == target_batch_id,
        )
    ) or 0

    sold_for_batch = matching_allocs[target_batch_id]
    if already_returned + quantity > sold_for_batch:
        raise SalesImportConflictError(
            f"Return quantity ({quantity}) exceeds remaining returnable quantity "
            f"({sold_for_batch - already_returned}) for batch {target_batch_id} on invoice '{invoice.invoice_number}'."
        )

    tx = record_stock_transaction(
        db,
        TransactionCreate(
            medicine_id=medicine_id,
            batch_id=target_batch_id,
            transaction_type=TransactionType.RETURN,
            quantity=quantity,
            reference_type="SALES_INVOICE",
            reference_id=str(invoice.id),
            notes=notes or f"Customer return against sales invoice {invoice.invoice_number}",
            idempotency_key=idempotency_key,
        ),
        commit=True,
    )
    return invoice, tx
