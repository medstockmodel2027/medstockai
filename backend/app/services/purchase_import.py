import csv
import hashlib
import io
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Dict, List, Optional, Tuple
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.database import sanitize_error
from app.models.batch import Batch
from app.models.inventory_transaction import TransactionType
from app.models.medicine import Medicine
from app.models.purchase import ImportStatus, PurchaseInvoice, PurchaseInvoiceLine
from app.schemas.purchase import (
    PurchaseImportConfirmRequest,
    PurchaseImportLineInput,
    PurchaseImportPreviewResponse,
    PurchaseImportRowPreview,
    UnmatchedMedicineItem,
)
from app.schemas.transaction import TransactionCreate
from app.services.ledger import LedgerError, record_stock_transaction


MAX_CSV_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_CSV_ROWS = 5000
NEAR_EXPIRY_WARNING_DAYS = 90

TEMPLATE_HEADERS = [
    "supplier_name",
    "invoice_number",
    "invoice_date",
    "medicine_name",
    "brand_name",
    "batch_number",
    "expiry_date",
    "quantity",
    "free_quantity",
    "purchase_price",
    "mrp",
    "gst_percent",
]

REQUIRED_CSV_HEADERS = {
    "supplier_name",
    "invoice_number",
    "invoice_date",
    "medicine_name",
    "batch_number",
    "expiry_date",
    "quantity",
    "purchase_price",
    "mrp",
}

ALLOWED_CSV_CONTENT_TYPES = {
    "text/csv",
    "application/csv",
    "application/vnd.ms-excel",
    "text/plain",
    "application/octet-stream",
}


class PurchaseImportError(Exception):
    """Base error for purchase invoice import operations."""


class PurchaseImportTooLargeError(PurchaseImportError):
    """Raised when uploaded CSV exceeds MAX_CSV_UPLOAD_BYTES."""


class PurchaseImportValidationError(PurchaseImportError):
    """Raised on invalid file format, headers, encoding, or confirm payload validation."""


class PurchaseImportConflictError(PurchaseImportError):
    """Raised on duplicate invoice, duplicate file checksum, or duplicate idempotency key."""


class PurchaseImportNotFoundError(PurchaseImportError):
    """Raised when a requested purchase invoice does not exist."""


def compute_line_amount(
    quantity_purchased: int,
    purchase_price: Decimal,
    gst_percent: Decimal = Decimal("0.00"),
) -> Decimal:
    """
    Calculate billed line amount using Decimal precision.
    Free scheme units (free_quantity) add physical stock without increasing billed cost.
    """
    taxable = Decimal(quantity_purchased) * purchase_price
    gst_amount = (taxable * gst_percent) / Decimal("100")
    return (taxable + gst_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def build_csv_template_content() -> str:
    """Return standard UTF-8 CSV template with header row."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(TEMPLATE_HEADERS)
    return buf.getvalue()


def build_csv_sample_content() -> str:
    """Return a valid sample multi-line CSV invoice for reference/testing."""
    today = date.today()
    inv_date = today.isoformat()
    exp_1 = date(today.year + 2, today.month, min(today.day, 28)).isoformat()
    exp_2 = date(today.year + 1, today.month, min(today.day, 28)).isoformat()
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(TEMPLATE_HEADERS)
    writer.writerow([
        "Apex Pharma Distributors",
        "INV-2026-1001",
        inv_date,
        "Paracetamol 650mg",
        "Dolo 650",
        "DOLO-2026-A1",
        exp_1,
        "100",
        "10",
        "22.50",
        "32.00",
        "12.00",
    ])
    writer.writerow([
        "Apex Pharma Distributors",
        "INV-2026-1001",
        inv_date,
        "Amoxicillin 500mg",
        "Mox 500",
        "MOX-2026-B2",
        exp_2,
        "50",
        "0",
        "68.00",
        "95.00",
        "12.00",
    ])
    return buf.getvalue()


def _parse_iso_date(raw: Optional[str], field_name: str, errors: List[str]) -> Optional[date]:
    text = (raw or "").strip()
    if not text:
        errors.append(f"{field_name} is required.")
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        errors.append(f"Invalid {field_name} '{text}': expected YYYY-MM-DD format.")
        return None


def _parse_int(
    raw: Optional[str],
    field_name: str,
    errors: List[str],
    *,
    default: Optional[int] = None,
    min_value: int = 0,
) -> Optional[int]:
    text = (raw or "").strip()
    if not text:
        if default is not None:
            return default
        errors.append(f"{field_name} is required.")
        return None
    try:
        value = int(text)
    except ValueError:
        errors.append(f"Invalid {field_name} '{text}': must be an integer.")
        return None
    if value < min_value:
        comparator = "greater than 0" if min_value == 1 else f">= {min_value}"
        errors.append(f"Invalid {field_name} ({value}): must be {comparator}.")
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
        errors.append(f"Invalid {field_name} '{text}': must be a finite decimal number.")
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
    """
    Match a CSV row against Medicine Master without creating new medicines.
    Returns: (matched_medicine, match_status, errors, warnings)
    """
    clean_name = medicine_name.strip()
    clean_brand = brand_name.strip() if brand_name and brand_name.strip() else None
    canonical = Medicine.compute_canonical_key(clean_name, clean_brand)

    med = db.execute(select(Medicine).where(Medicine.canonical_key == canonical)).scalars().first()
    if med:
        if not med.is_active:
            return (
                med,
                "inactive",
                [f"Matched medicine '{med.medicine_name}' (ID {med.id}) is inactive and cannot receive stock."],
                [],
            )
        return med, "matched", [], []

    # When brand_name was omitted in CSV, allow unambiguous single-brand match on medicine_name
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
                    [f"Matched medicine '{med.medicine_name}' (ID {med.id}) is inactive and cannot receive stock."],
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


def _validate_and_decode_csv(
    file_bytes: bytes,
    filename: Optional[str],
    content_type: Optional[str],
) -> Tuple[List[str], List[Dict[str, str]]]:
    if len(file_bytes) == 0:
        raise PurchaseImportValidationError("Uploaded CSV file is empty.")
    if len(file_bytes) > MAX_CSV_UPLOAD_BYTES:
        raise PurchaseImportTooLargeError(
            f"Uploaded CSV exceeds the {MAX_CSV_UPLOAD_BYTES // (1024 * 1024)} MB size limit."
        )

    if filename:
        if not filename.strip().lower().endswith(".csv"):
            raise PurchaseImportValidationError("Invalid file type: only .csv files are accepted.")

    if content_type:
        base_ct = content_type.split(";", 1)[0].strip().lower()
        if base_ct and base_ct not in ALLOWED_CSV_CONTENT_TYPES:
            raise PurchaseImportValidationError(
                f"Unsupported content type '{base_ct}'. Upload a UTF-8 CSV file."
            )

    try:
        decoded = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise PurchaseImportValidationError(
            "Invalid file encoding: CSV file must be valid UTF-8 text."
        ) from exc

    if not decoded.strip():
        raise PurchaseImportValidationError("Uploaded CSV file contains no data.")

    reader = csv.DictReader(io.StringIO(decoded, newline=""))
    if not reader.fieldnames:
        raise PurchaseImportValidationError("CSV file is missing a header row.")

    normalized_headers: List[str] = []
    for col in reader.fieldnames:
        clean_col = (col or "").strip().lower()
        if not clean_col:
            raise PurchaseImportValidationError("CSV header contains an empty column name.")
        normalized_headers.append(clean_col)

    if len(normalized_headers) != len(set(normalized_headers)):
        raise PurchaseImportValidationError("CSV header contains duplicate column names.")

    missing_headers = REQUIRED_CSV_HEADERS - set(normalized_headers)
    if missing_headers:
        raise PurchaseImportValidationError(
            f"Missing required CSV columns: {', '.join(sorted(missing_headers))}."
        )

    reader.fieldnames = normalized_headers
    parsed_rows: List[Dict[str, str]] = []
    for idx, raw_row in enumerate(reader, start=1):
        if idx > MAX_CSV_ROWS:
            raise PurchaseImportValidationError(
                f"CSV exceeds maximum allowed {MAX_CSV_ROWS} rows per import."
            )
        # Skip completely blank trailing lines
        if all((v is None or str(v).strip() == "") for k, v in raw_row.items() if k is not None):
            continue
        parsed_rows.append(raw_row)

    if not parsed_rows:
        raise PurchaseImportValidationError("CSV file contains headers but no data rows.")

    return normalized_headers, parsed_rows


def preview_purchase_csv(
    db: Session,
    file_bytes: bytes,
    filename: Optional[str] = None,
    content_type: Optional[str] = None,
) -> PurchaseImportPreviewResponse:
    """
    Stage A: Validate and preview a purchase invoice CSV without mutating the database.
    """
    _, raw_rows = _validate_and_decode_csv(file_bytes, filename, content_type)
    file_checksum = hashlib.sha256(file_bytes).hexdigest()

    today = date.today()
    invoice_errors: List[str] = []
    invoice_warnings: List[str] = []
    unmatched_medicines: List[UnmatchedMedicineItem] = []
    row_previews: List[PurchaseImportRowPreview] = []
    confirm_lines: List[PurchaseImportLineInput] = []

    existing_file = db.execute(
        select(PurchaseInvoice).where(PurchaseInvoice.file_checksum == file_checksum)
    ).scalars().first()
    is_duplicate_file = existing_file is not None
    if existing_file:
        invoice_errors.append(
            f"This exact CSV file was already imported (invoice ID {existing_file.id}, "
            f"'{existing_file.supplier_invoice_number}')."
        )

    header_supplier: Optional[str] = None
    header_invoice_no: Optional[str] = None
    header_invoice_date: Optional[date] = None

    seen_row_keys: Dict[str, int] = {}
    total_qty = 0
    total_free = 0
    total_units = 0
    total_amount = Decimal("0.00")
    valid_count = 0
    error_count = 0

    for line_idx, raw_row in enumerate(raw_rows, start=1):
        row_errors: List[str] = []
        row_warnings: List[str] = []

        if None in raw_row:
            row_errors.append("Row has extra values beyond the CSV header columns.")

        row_supplier = (raw_row.get("supplier_name") or "").strip()
        row_invoice_no = (raw_row.get("invoice_number") or "").strip()
        if not row_supplier:
            row_errors.append("supplier_name is required.")
        if not row_invoice_no:
            row_errors.append("invoice_number is required.")

        row_inv_date = _parse_iso_date(raw_row.get("invoice_date"), "invoice_date", row_errors)
        if row_inv_date and row_inv_date > today:
            row_warnings.append(f"invoice_date ({row_inv_date.isoformat()}) is in the future.")

        # Ensure all rows belong to the same invoice
        if row_supplier:
            if header_supplier is None:
                header_supplier = row_supplier
            elif row_supplier.lower() != header_supplier.lower():
                row_errors.append(
                    f"Inconsistent supplier_name '{row_supplier}' (expected '{header_supplier}')."
                )
        if row_invoice_no:
            if header_invoice_no is None:
                header_invoice_no = row_invoice_no
            elif row_invoice_no.lower() != header_invoice_no.lower():
                row_errors.append(
                    f"Inconsistent invoice_number '{row_invoice_no}' (expected '{header_invoice_no}')."
                )
        if row_inv_date:
            if header_invoice_date is None:
                header_invoice_date = row_inv_date
            elif row_inv_date != header_invoice_date:
                row_errors.append(
                    f"Inconsistent invoice_date '{row_inv_date}' (expected '{header_invoice_date}')."
                )

        row_med_name = (raw_row.get("medicine_name") or "").strip()
        row_brand_name = (raw_row.get("brand_name") or "").strip() or None
        row_batch_num = (raw_row.get("batch_number") or "").strip()

        if not row_med_name:
            row_errors.append("medicine_name is required.")
        if not row_batch_num:
            row_errors.append("batch_number is required.")

        row_expiry = _parse_iso_date(raw_row.get("expiry_date"), "expiry_date", row_errors)
        if row_expiry:
            if row_expiry < today:
                row_errors.append(
                    f"Batch '{row_batch_num or '?'}' expiry_date ({row_expiry.isoformat()}) is already expired."
                )
            elif row_inv_date and row_expiry < row_inv_date:
                row_errors.append(
                    f"expiry_date ({row_expiry.isoformat()}) cannot be earlier than invoice_date ({row_inv_date.isoformat()})."
                )
            else:
                days_left = (row_expiry - today).days
                if days_left <= NEAR_EXPIRY_WARNING_DAYS:
                    row_warnings.append(f"Batch expires soon ({days_left} days remaining).")

        qty = _parse_int(raw_row.get("quantity"), "quantity", row_errors, min_value=1)
        free_qty = _parse_int(
            raw_row.get("free_quantity"),
            "free_quantity",
            row_errors,
            default=0,
            min_value=0,
        )
        purchase_price = _parse_decimal(
            raw_row.get("purchase_price"),
            "purchase_price",
            row_errors,
            min_value=Decimal("0.00"),
        )
        mrp = _parse_decimal(
            raw_row.get("mrp"),
            "mrp",
            row_errors,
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

        if purchase_price is not None and mrp is not None and mrp < purchase_price:
            row_warnings.append(f"MRP ({mrp}) is lower than purchase_price ({purchase_price}).")

        # Match medicine against Medicine Master
        matched_med: Optional[Medicine] = None
        match_status = "invalid"
        if row_med_name:
            matched_med, match_status, med_errs, med_warns = _match_medicine_for_row(
                db, row_med_name, row_brand_name
            )
            row_errors.extend(med_errs)
            row_warnings.extend(med_warns)
            if match_status in ("unmatched", "ambiguous", "inactive"):
                unmatched_medicines.append(
                    UnmatchedMedicineItem(
                        row_number=line_idx,
                        medicine_name=row_med_name,
                        brand_name=row_brand_name,
                        reason=med_errs[0] if med_errs else "Unmatched medicine",
                    )
                )

        # Detect duplicate (medicine, batch) lines inside the same CSV
        if row_med_name and row_batch_num:
            med_key = (
                f"id:{matched_med.id}"
                if matched_med
                else Medicine.compute_canonical_key(row_med_name, row_brand_name)
            )
            dup_key = f"{med_key}||{row_batch_num.lower()}"
            if dup_key in seen_row_keys:
                row_errors.append(
                    f"Duplicate row in CSV: medicine '{row_med_name}' and batch '{row_batch_num}' "
                    f"already appeared on row {seen_row_keys[dup_key]}."
                )
            else:
                seen_row_keys[dup_key] = line_idx

        # Inspect existing batch status (read-only)
        batch_action: Optional[str] = None
        existing_batch_id: Optional[int] = None
        existing_batch_stock: Optional[int] = None
        if matched_med and row_batch_num:
            canonical_batch = Batch.compute_canonical_key(matched_med.id, row_batch_num)
            existing_batch = db.execute(
                select(Batch).where(Batch.canonical_batch_key == canonical_batch)
            ).scalars().first()
            if existing_batch:
                batch_action = "update_existing"
                existing_batch_id = existing_batch.id
                existing_batch_stock = existing_batch.current_stock
                if row_expiry and existing_batch.expiry_date != row_expiry:
                    row_warnings.append(
                        f"Existing batch '{existing_batch.batch_number}' has stored expiry "
                        f"{existing_batch.expiry_date.isoformat()} (CSV has {row_expiry.isoformat()}); "
                        "existing batch expiry date will be preserved."
                    )
            else:
                batch_action = "create_new"

        row_total_units: Optional[int] = None
        row_line_amount: Optional[Decimal] = None
        if qty is not None and free_qty is not None:
            row_total_units = qty + free_qty
            total_qty += qty
            total_free += free_qty
            total_units += row_total_units

        if qty is not None and purchase_price is not None and gst_percent is not None:
            row_line_amount = compute_line_amount(qty, purchase_price, gst_percent)
            total_amount += row_line_amount

        if row_errors:
            error_count += 1
        else:
            valid_count += 1
            confirm_lines.append(
                PurchaseImportLineInput(
                    line_number=line_idx,
                    medicine_id=matched_med.id if matched_med else None,
                    medicine_name=matched_med.medicine_name if matched_med else row_med_name,
                    brand_name=matched_med.brand_name if matched_med else row_brand_name,
                    batch_number=row_batch_num,
                    expiry_date=row_expiry,
                    quantity=qty,
                    free_quantity=free_qty or 0,
                    purchase_price=purchase_price,
                    mrp=mrp,
                    gst_percent=gst_percent or Decimal("0.00"),
                )
            )

        row_previews.append(
            PurchaseImportRowPreview(
                row_number=line_idx,
                supplier_name=row_supplier or None,
                invoice_number=row_invoice_no or None,
                invoice_date=row_inv_date,
                medicine_name=row_med_name or None,
                brand_name=row_brand_name,
                matched_medicine_id=matched_med.id if matched_med else None,
                matched_medicine_name=matched_med.medicine_name if matched_med else None,
                matched_brand_name=matched_med.brand_name if matched_med else None,
                match_status=match_status,
                batch_number=row_batch_num or None,
                batch_action=batch_action,
                existing_batch_id=existing_batch_id,
                existing_batch_stock=existing_batch_stock,
                expiry_date=row_expiry,
                quantity=qty,
                free_quantity=free_qty if free_qty is not None else 0,
                total_units_to_add=row_total_units,
                purchase_price=purchase_price,
                mrp=mrp,
                gst_percent=gst_percent if gst_percent is not None else Decimal("0.00"),
                line_amount=row_line_amount,
                errors=row_errors,
                warnings=row_warnings,
            )
        )

    # Check duplicate supplier + invoice number
    is_duplicate_invoice = False
    suggested_idem_key: Optional[str] = None
    if header_supplier and header_invoice_no:
        canonical_inv = PurchaseInvoice.compute_canonical_invoice_key(
            header_supplier, header_invoice_no
        )
        existing_inv = db.execute(
            select(PurchaseInvoice).where(PurchaseInvoice.canonical_invoice_key == canonical_inv)
        ).scalars().first()
        if existing_inv:
            is_duplicate_invoice = True
            invoice_errors.append(
                f"Duplicate invoice: '{header_invoice_no}' from '{header_supplier}' was already "
                f"imported (invoice ID {existing_inv.id})."
            )
        suggested_idem_key = f"purchase-import-{file_checksum[:24]}"

    can_import = (
        error_count == 0
        and len(invoice_errors) == 0
        and header_supplier is not None
        and header_invoice_no is not None
        and header_invoice_date is not None
        and len(confirm_lines) == len(raw_rows)
    )

    confirm_payload: Optional[PurchaseImportConfirmRequest] = None
    if can_import and header_supplier and header_invoice_no and header_invoice_date:
        confirm_payload = PurchaseImportConfirmRequest(
            supplier_name=header_supplier,
            invoice_number=header_invoice_no,
            invoice_date=header_invoice_date,
            idempotency_key=suggested_idem_key,
            file_checksum=file_checksum,
            source_filename=filename,
            lines=confirm_lines,
        )

    total_amount = total_amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return PurchaseImportPreviewResponse(
        can_import=can_import,
        supplier_name=header_supplier,
        invoice_number=header_invoice_no,
        invoice_date=header_invoice_date,
        source_filename=filename,
        file_checksum=file_checksum,
        suggested_idempotency_key=suggested_idem_key,
        is_duplicate_invoice=is_duplicate_invoice,
        is_duplicate_file=is_duplicate_file,
        total_rows=len(row_previews),
        valid_rows=valid_count,
        error_rows=error_count,
        total_quantity=total_qty,
        total_free_quantity=total_free,
        total_units_to_add=total_units,
        total_invoice_amount=total_amount,
        errors=invoice_errors,
        warnings=invoice_warnings,
        unmatched_medicines=unmatched_medicines,
        rows=row_previews,
        confirm_payload=confirm_payload,
    )


def _resolve_medicine_for_confirm(db: Session, line: PurchaseImportLineInput) -> Medicine:
    if line.medicine_id is not None:
        med = db.get(Medicine, line.medicine_id)
        if not med:
            raise PurchaseImportValidationError(
                f"Medicine ID {line.medicine_id} does not exist in Medicine Master."
            )
        if not med.is_active:
            raise PurchaseImportValidationError(
                f"Medicine '{med.medicine_name}' (ID {med.id}) is inactive and cannot receive purchases."
            )
        return med

    assert line.medicine_name is not None
    med, _, errors, _ = _match_medicine_for_row(db, line.medicine_name, line.brand_name)
    if errors or med is None:
        raise PurchaseImportValidationError(
            errors[0] if errors else f"Unmatched medicine '{line.medicine_name}'."
        )
    return med


def confirm_purchase_import(
    db: Session,
    payload: PurchaseImportConfirmRequest,
) -> PurchaseInvoice:
    """
    Stage B: Atomically create PurchaseInvoice, PurchaseInvoiceLines, register/update Batches,
    and post PURCHASE transactions through the Inventory Transaction Ledger.
    Rolls back everything if any line fails.
    """
    canonical_inv_key = PurchaseInvoice.compute_canonical_invoice_key(
        payload.supplier_name,
        payload.invoice_number,
    )
    effective_idem_key = (
        payload.idempotency_key
        or f"purchase-import-{hashlib.sha256(canonical_inv_key.encode('utf-8')).hexdigest()[:32]}"
    )

    # Duplicate confirmation / idempotency / invoice / file guards
    dup_idem = db.execute(
        select(PurchaseInvoice).where(PurchaseInvoice.idempotency_key == effective_idem_key)
    ).scalars().first()
    if dup_idem:
        raise PurchaseImportConflictError(
            f"Duplicate confirmation rejected: idempotency_key '{effective_idem_key}' "
            f"was already processed (invoice ID {dup_idem.id})."
        )

    dup_inv = db.execute(
        select(PurchaseInvoice).where(PurchaseInvoice.canonical_invoice_key == canonical_inv_key)
    ).scalars().first()
    if dup_inv:
        raise PurchaseImportConflictError(
            f"Duplicate purchase invoice rejected: '{payload.invoice_number}' from "
            f"'{payload.supplier_name}' was already imported (invoice ID {dup_inv.id})."
        )

    if payload.file_checksum:
        dup_file = db.execute(
            select(PurchaseInvoice).where(PurchaseInvoice.file_checksum == payload.file_checksum)
        ).scalars().first()
        if dup_file:
            raise PurchaseImportConflictError(
                f"Duplicate file import rejected: CSV checksum already imported (invoice ID {dup_file.id})."
            )

    today = date.today()

    try:
        invoice = PurchaseInvoice(
            supplier_name=payload.supplier_name,
            supplier_invoice_number=payload.invoice_number,
            canonical_invoice_key=canonical_inv_key,
            invoice_date=payload.invoice_date,
            import_status=ImportStatus.IMPORTED.value,
            total_invoice_amount=Decimal("0.00"),
            idempotency_key=effective_idem_key,
            file_checksum=payload.file_checksum,
            source_filename=payload.source_filename,
            notes=payload.notes,
        )
        db.add(invoice)
        db.flush()

        seen_med_batch_keys = set()
        running_total = Decimal("0.00")

        for idx, line in enumerate(payload.lines, start=1):
            line_num = line.line_number or idx
            medicine = _resolve_medicine_for_confirm(db, line)

            if line.expiry_date < today:
                raise PurchaseImportValidationError(
                    f"Line {line_num}: batch '{line.batch_number}' expiry_date "
                    f"({line.expiry_date.isoformat()}) is already expired."
                )
            if line.expiry_date < payload.invoice_date:
                raise PurchaseImportValidationError(
                    f"Line {line_num}: expiry_date ({line.expiry_date.isoformat()}) cannot be earlier "
                    f"than invoice_date ({payload.invoice_date.isoformat()})."
                )

            clean_batch = line.batch_number.strip()
            med_batch_key = f"{medicine.id}||{clean_batch.lower()}"
            if med_batch_key in seen_med_batch_keys:
                raise PurchaseImportValidationError(
                    f"Line {line_num}: duplicate medicine/batch combination "
                    f"('{medicine.medicine_name}', '{clean_batch}') in invoice."
                )
            seen_med_batch_keys.add(med_batch_key)

            total_units = line.quantity + line.free_quantity
            line_amount = compute_line_amount(line.quantity, line.purchase_price, line.gst_percent)
            if line.expected_line_amount is not None and line_amount != line.expected_line_amount:
                raise PurchaseImportValidationError(
                    f"Line {line_num}: expected_line_amount ({line.expected_line_amount}) does not match "
                    f"computed line_amount ({line_amount})."
                )
            running_total += line_amount

            # Look up or create target batch (with row lock when existing)
            batch = db.execute(
                select(Batch)
                .where(Batch.canonical_batch_key == med_batch_key)
                .with_for_update()
            ).scalars().first()

            if batch is None:
                batch = Batch(
                    medicine_id=medicine.id,
                    batch_number=clean_batch,
                    expiry_date=line.expiry_date,
                    received_date=payload.invoice_date,
                    quantity_received=total_units,
                    current_stock=0,  # Ledger transaction below increments 0 -> total_units atomically
                    purchase_price=line.purchase_price,
                    mrp=line.mrp,
                    supplier_name=payload.supplier_name,
                )
                db.add(batch)
                db.flush()
            else:
                batch.quantity_received += total_units

            invoice_line = PurchaseInvoiceLine(
                purchase_invoice_id=invoice.id,
                line_number=line_num,
                medicine_id=medicine.id,
                batch_id=batch.id,
                batch_number=batch.batch_number,
                expiry_date=line.expiry_date,
                quantity_purchased=line.quantity,
                free_quantity=line.free_quantity,
                purchase_price=line.purchase_price,
                mrp=line.mrp,
                gst_percent=line.gst_percent,
                line_amount=line_amount,
            )
            db.add(invoice_line)
            db.flush()

            # Reuse existing ledger service inside this single atomic transaction
            record_stock_transaction(
                db,
                TransactionCreate(
                    medicine_id=medicine.id,
                    batch_id=batch.id,
                    transaction_type=TransactionType.PURCHASE,
                    quantity=total_units,
                    reference_type="PURCHASE_INVOICE",
                    reference_id=str(invoice.id),
                    notes=(
                        f"Purchase invoice {invoice.supplier_invoice_number} "
                        f"from {invoice.supplier_name} (paid={line.quantity}, free={line.free_quantity})"
                    ),
                    idempotency_key=f"purchase-inv-{invoice.id}-line-{line_num}",
                ),
                commit=False,
            )

        computed_total = running_total.quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if payload.expected_total_amount is not None and computed_total != payload.expected_total_amount:
            raise PurchaseImportValidationError(
                f"expected_total_amount ({payload.expected_total_amount}) does not match "
                f"computed total_invoice_amount ({computed_total})."
            )
        invoice.total_invoice_amount = computed_total
        db.commit()

        loaded = (
            db.query(PurchaseInvoice)
            .options(
                joinedload(PurchaseInvoice.lines).joinedload(PurchaseInvoiceLine.medicine)
            )
            .filter(PurchaseInvoice.id == invoice.id)
            .first()
        )
        return loaded or invoice

    except (PurchaseImportError, LedgerError):
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        sanitized = sanitize_error(str(exc.orig if hasattr(exc, "orig") and exc.orig else exc))
        lowered = sanitized.lower()
        if "unique" in lowered or "duplicate" in lowered or "idempotency" in lowered or "canonical" in lowered:
            raise PurchaseImportConflictError(
                "Duplicate purchase invoice or idempotency conflict detected."
            ) from exc
        raise PurchaseImportValidationError(f"Database constraint violation: {sanitized}") from exc
    except Exception:
        db.rollback()
        raise
