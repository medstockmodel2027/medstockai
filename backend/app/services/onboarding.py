import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import io
import re
from typing import Dict, List, Optional, Set, Tuple
import xml.etree.ElementTree as ET
import zipfile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.batch import Batch
from app.models.inventory_transaction import TransactionType
from app.models.medicine import Medicine
from app.schemas.onboarding import (
    OnboardingConfirmRequest,
    OnboardingConfirmResponse,
    OnboardingImportSummary,
    OnboardingPreviewResponse,
    OnboardingRowInput,
    OnboardingRowPreview,
)
from app.schemas.transaction import TransactionCreate
from app.services.ledger import LedgerError, record_stock_transaction

MAX_ONBOARDING_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_ONBOARDING_ROWS = 5000

ONBOARDING_TEMPLATE_HEADERS = [
    "medicine_name",
    "brand_name",
    "generic_name",
    "category",
    "unit",
    "reorder_level",
    "max_stock_level",
    "pack_size",
    "supplier_lead_time_days",
    "preferred_supplier",
    "batch_number",
    "expiry_date",
    "opening_stock",
    "purchase_price",
    "mrp",
    "supplier_name",
    "storage_location",
]


class OnboardingValidationError(Exception):
    """Raised when uploaded file type, structure, or encoding is invalid."""


class OnboardingTooLargeError(Exception):
    """Raised when uploaded file exceeds size limits."""


def build_onboarding_csv_template_content() -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(ONBOARDING_TEMPLATE_HEADERS)
    return buf.getvalue()


def _col_letters_to_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def _parse_xlsx_rows(file_bytes: bytes) -> List[Dict[str, str]]:
    """Zero-dependency OOXML .xlsx worksheet reader using stdlib zipfile & ElementTree."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(file_bytes))
    except zipfile.BadZipFile as exc:
        raise OnboardingValidationError(
            "Invalid .xlsx file (not a valid Office Open XML archive). Legacy binary .xls is unsupported; save as .xlsx or UTF-8 .csv."
        ) from exc

    with zf:
        names = set(zf.namelist())
        sheet_candidates = sorted(
            n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)
        )
        if not sheet_candidates:
            raise OnboardingValidationError("Uploaded .xlsx workbook contains no worksheets.")

        shared_strings: List[str] = []
        if "xl/sharedStrings.xml" in names:
            root_ss = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root_ss.iter():
                if si.tag.endswith("}si") or si.tag == "si":
                    parts = [t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"]
                    shared_strings.append("".join(parts))

        root_sheet = ET.fromstring(zf.read(sheet_candidates[0]))
        raw_table: List[List[str]] = []
        for row_el in root_sheet.iter():
            if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                continue
            row_map: Dict[int, str] = {}
            max_col = -1
            for cell in row_el:
                if not (cell.tag.endswith("}c") or cell.tag == "c"):
                    continue
                ref = cell.attrib.get("r", "")
                col_idx = _col_letters_to_index(ref) if ref else (max_col + 1)
                max_col = max(max_col, col_idx)
                cell_type = cell.attrib.get("t", "")

                val_str = ""
                if cell_type == "inlineStr":
                    val_str = "".join(
                        t.text or "" for t in cell.iter() if t.tag.endswith("}t") or t.tag == "t"
                    )
                else:
                    v_el = next((c for c in cell if c.tag.endswith("}v") or c.tag == "v"), None)
                    if v_el is not None and v_el.text is not None:
                        if cell_type == "s":
                            try:
                                val_str = shared_strings[int(v_el.text)]
                            except (ValueError, IndexError):
                                val_str = v_el.text
                        elif cell_type == "b":
                            val_str = "true" if v_el.text == "1" else "false"
                        else:
                            val_str = v_el.text
                row_map[col_idx] = val_str.strip()

            if max_col >= 0:
                row_list = [row_map.get(i, "") for i in range(max_col + 1)]
                if any(v != "" for v in row_list):
                    raw_table.append(row_list)

    if not raw_table:
        raise OnboardingValidationError("Uploaded .xlsx worksheet is empty.")

    headers = [h.strip().lower() for h in raw_table[0]]
    rows: List[Dict[str, str]] = []
    for row_vals in raw_table[1:]:
        record: Dict[str, str] = {}
        for idx, header in enumerate(headers):
            if header:
                record[header] = row_vals[idx].strip() if idx < len(row_vals) else ""
        if any(v != "" for v in record.values()):
            rows.append(record)
    return rows


def _parse_csv_rows(file_bytes: bytes) -> List[Dict[str, str]]:
    if b"\x00" in file_bytes:
        raise OnboardingValidationError("CSV upload contains null bytes and is invalid.")
    try:
        text = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise OnboardingValidationError("File must be UTF-8 encoded CSV.") from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise OnboardingValidationError("CSV file is missing a header row.")
    normalized_headers = [h.strip().lower() for h in reader.fieldnames if h is not None]
    reader.fieldnames = normalized_headers

    rows: List[Dict[str, str]] = []
    for raw in reader:
        clean = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items() if k is not None}
        if any(v != "" for v in clean.values()):
            rows.append(clean)
    return rows


def _parse_flexible_date(raw: str) -> Optional[date]:
    s = (raw or "").strip()
    if not s:
        return None
    # Excel numeric serial date support (e.g. "46380")
    if re.fullmatch(r"\d+(\.0+)?", s):
        days_num = int(float(s))
        if 30000 <= days_num <= 90000:
            return date(1899, 12, 30) + timedelta(days=days_num)
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _parse_int(raw: str, field: str, errors: List[str], *, default: Optional[int] = None, min_v: int = 0) -> Optional[int]:
    s = (raw or "").strip()
    if not s:
        return default
    try:
        # Handle float strings coming from Excel like "10.0"
        f_val = float(s)
        if not f_val.is_integer():
            errors.append(f"'{field}' must be a whole integer (got '{s}').")
            return None
        val = int(f_val)
    except ValueError:
        errors.append(f"'{field}' must be an integer (got '{s}').")
        return None
    if val < min_v:
        errors.append(f"'{field}' must be >= {min_v} (got {val}).")
        return None
    return val


def _parse_dec(raw: str, field: str, errors: List[str], *, default: Optional[Decimal] = None) -> Optional[Decimal]:
    s = (raw or "").strip()
    if not s:
        return default
    try:
        val = Decimal(s)
    except InvalidOperation:
        errors.append(f"'{field}' must be a valid decimal number (got '{s}').")
        return None
    if val < 0:
        errors.append(f"'{field}' must be >= 0 (got {val}).")
        return None
    return val


def preview_onboarding_file(
    db: Session,
    *,
    file_bytes: bytes,
    filename: Optional[str],
) -> OnboardingPreviewResponse:
    if len(file_bytes) == 0:
        raise OnboardingValidationError("Uploaded onboarding file is empty.")
    if len(file_bytes) > MAX_ONBOARDING_UPLOAD_BYTES:
        raise OnboardingTooLargeError(
            f"Upload exceeds {MAX_ONBOARDING_UPLOAD_BYTES // (1024 * 1024)} MB maximum."
        )

    fname = (filename or "onboarding.csv").strip()
    lower_name = fname.lower()
    if lower_name.endswith(".xlsx"):
        file_format = "xlsx"
        raw_rows = _parse_xlsx_rows(file_bytes)
    elif lower_name.endswith(".csv"):
        file_format = "csv"
        raw_rows = _parse_csv_rows(file_bytes)
    else:
        raise OnboardingValidationError(
            "Unsupported file extension. Upload UTF-8 .csv or .xlsx workbook."
        )

    if not raw_rows:
        raise OnboardingValidationError("Onboarding file contains no data rows.")
    if len(raw_rows) > MAX_ONBOARDING_ROWS:
        raise OnboardingValidationError(f"Maximum {MAX_ONBOARDING_ROWS} rows permitted per onboarding upload.")

    headers_present = set(raw_rows[0].keys())
    if "medicine_name" not in headers_present:
        raise OnboardingValidationError("Missing required column 'medicine_name'.")

    existing_meds = db.execute(select(Medicine)).scalars().all()
    existing_med_map: Dict[str, Medicine] = {m.canonical_key: m for m in existing_meds}
    existing_batches = db.execute(select(Batch)).scalars().all()
    existing_batch_keys: Set[str] = {b.canonical_batch_key for b in existing_batches}

    seen_med_only_keys: Set[str] = set()
    seen_batch_keys: Set[Tuple[str, str]] = set()

    previews: List[OnboardingRowPreview] = []
    ready_inputs: List[OnboardingRowInput] = []

    rejected_count = 0
    duplicate_count = 0
    missing_info_count = 0

    for row_num, raw in enumerate(raw_rows, start=2):
        errors: List[str] = []
        missing_fields: List[str] = []
        warnings: List[str] = []

        med_name = (raw.get("medicine_name") or "").strip()
        brand_name = (raw.get("brand_name") or "").strip() or None
        generic_name = (raw.get("generic_name") or "").strip() or None
        category = (raw.get("category") or "").strip() or None
        unit = (raw.get("unit") or "").strip() or "strip"
        preferred_supplier = (raw.get("preferred_supplier") or "").strip() or None
        supplier_name = (raw.get("supplier_name") or "").strip() or preferred_supplier
        storage_location = (raw.get("storage_location") or "").strip() or None
        batch_number = (raw.get("batch_number") or "").strip() or None

        if not med_name:
            errors.append("Missing required field 'medicine_name'.")

        reorder_level = _parse_int(raw.get("reorder_level", ""), "reorder_level", errors, default=10, min_v=0)
        max_stock_level = _parse_int(raw.get("max_stock_level", ""), "max_stock_level", errors, default=None, min_v=0)
        pack_size = _parse_int(raw.get("pack_size", ""), "pack_size", errors, default=1, min_v=1)
        lead_time = _parse_int(
            raw.get("supplier_lead_time_days", ""), "supplier_lead_time_days", errors, default=None, min_v=0
        )
        opening_stock = _parse_int(raw.get("opening_stock", ""), "opening_stock", errors, default=0, min_v=0)
        purchase_price = _parse_dec(raw.get("purchase_price", ""), "purchase_price", errors, default=None)
        mrp = _parse_dec(raw.get("mrp", ""), "mrp", errors, default=None)

        raw_exp = (raw.get("expiry_date") or "").strip()
        expiry_date = _parse_flexible_date(raw_exp)
        if raw_exp and expiry_date is None:
            errors.append(f"Invalid expiry_date '{raw_exp}'. Expected YYYY-MM-DD or DD-MM-YYYY.")

        has_batch_info = bool(batch_number or expiry_date or (opening_stock and opening_stock > 0))
        if has_batch_info:
            if not batch_number:
                errors.append("Batch rows with opening_stock or expiry require 'batch_number'.")
            if expiry_date is None:
                errors.append("Batch rows require a valid 'expiry_date'.")
            elif expiry_date < date.today():
                warnings.append("Imported batch expiry_date is already in the past; stock will be flagged EXPIRED.")
            if purchase_price is not None and mrp is not None and purchase_price > mrp and mrp > 0:
                errors.append(f"purchase_price ({purchase_price}) cannot exceed mrp ({mrp}).")

        # Track missing optional operational metadata explicitly (never hide)
        if not generic_name:
            missing_fields.append("generic_name")
        if not supplier_name and has_batch_info:
            missing_fields.append("supplier_name")
        if lead_time is None:
            missing_fields.append("supplier_lead_time_days")
        if has_batch_info and purchase_price is None:
            missing_fields.append("purchase_price")
        if has_batch_info and mrp is None:
            missing_fields.append("mrp")
        if missing_fields:
            missing_info_count += 1

        # Duplicate detection (both intra-file and existing DB)
        is_duplicate = False
        if med_name:
            canon_med = Medicine.compute_canonical_key(med_name, brand_name)
            existing_med = existing_med_map.get(canon_med)

            if has_batch_info and batch_number:
                b_pair = (canon_med, batch_number.strip().lower())
                if b_pair in seen_batch_keys:
                    is_duplicate = True
                    errors.append(
                        f"Duplicate row in upload: medicine '{med_name}' + batch '{batch_number}' appears twice."
                    )
                elif existing_med is not None:
                    b_canon = Batch.compute_canonical_key(existing_med.id, batch_number)
                    if b_canon in existing_batch_keys:
                        is_duplicate = True
                        errors.append(
                            f"Duplicate batch already exists in database: '{med_name}' batch '{batch_number}'."
                        )
                seen_batch_keys.add(b_pair)
            else:
                if canon_med in seen_med_only_keys:
                    is_duplicate = True
                    errors.append(f"Duplicate medicine row in upload: '{med_name}'.")
                elif existing_med is not None:
                    is_duplicate = True
                    errors.append(f"Medicine '{med_name}' already exists in Medicine Master.")
                seen_med_only_keys.add(canon_med)

        if is_duplicate:
            status_val = "DUPLICATE"
            duplicate_count += 1
        elif errors:
            status_val = "REJECTED"
            rejected_count += 1
        else:
            status_val = "READY"
            ready_inputs.append(
                OnboardingRowInput(
                    row_number=row_num,
                    medicine_name=med_name,
                    brand_name=brand_name,
                    generic_name=generic_name,
                    category=category,
                    unit=unit,
                    reorder_level=reorder_level if reorder_level is not None else 10,
                    max_stock_level=max_stock_level,
                    pack_size=pack_size if pack_size is not None else 1,
                    supplier_lead_time_days=lead_time,
                    preferred_supplier=preferred_supplier,
                    batch_number=batch_number,
                    expiry_date=expiry_date,
                    opening_stock=opening_stock if opening_stock is not None else 0,
                    purchase_price=purchase_price,
                    mrp=mrp,
                    supplier_name=supplier_name,
                    storage_location=storage_location,
                )
            )

        previews.append(
            OnboardingRowPreview(
                row_number=row_num,
                status=status_val,
                medicine_name=med_name or "(missing)",
                brand_name=brand_name,
                generic_name=generic_name,
                category=category,
                unit=unit,
                reorder_level=reorder_level if reorder_level is not None else 10,
                max_stock_level=max_stock_level,
                pack_size=pack_size if pack_size is not None else 1,
                supplier_lead_time_days=lead_time,
                preferred_supplier=preferred_supplier,
                batch_number=batch_number,
                expiry_date=expiry_date,
                opening_stock=opening_stock if opening_stock is not None else 0,
                purchase_price=purchase_price,
                mrp=mrp,
                supplier_name=supplier_name,
                storage_location=storage_location,
                errors=errors,
                missing_fields=missing_fields,
                warnings=warnings,
            )
        )

    summary = OnboardingImportSummary(
        total_records=len(previews),
        successfully_imported_records=len(ready_inputs),
        rejected_records=rejected_count,
        duplicate_records=duplicate_count,
        missing_information_records=missing_info_count,
    )
    confirm_payload = (
        OnboardingConfirmRequest(filename=fname, rows=ready_inputs)
        if ready_inputs
        else None
    )
    return OnboardingPreviewResponse(
        filename=fname,
        file_format=file_format,
        can_confirm_valid_rows=len(ready_inputs) > 0,
        summary=summary,
        rows=previews,
        confirm_payload=confirm_payload,
    )


def confirm_onboarding_rows(
    db: Session,
    payload: OnboardingConfirmRequest,
) -> OnboardingConfirmResponse:
    """
    Persist validated onboarding medicines, batches, and opening stock ledger transactions.
    Any row hitting a conflict/validation error during confirmation is captured explicitly in
    `rejected_details` rather than silently discarded.
    """
    medicines_created = 0
    medicines_reused = 0
    batches_created = 0
    opening_units = 0
    rejected_count = 0
    duplicate_count = 0
    missing_info_count = 0
    rejected_details: List[str] = []
    imported_count = 0

    existing_meds = {
        m.canonical_key: m for m in db.execute(select(Medicine)).scalars().all()
    }
    today = date.today()
    upload_token = payload.idempotency_key or hashlib.sha256(
        f"{payload.filename or 'pilot'}-{len(payload.rows)}".encode("utf-8")
    ).hexdigest()[:16]

    for row in payload.rows:
        missing_here = (
            not row.generic_name
            or row.supplier_lead_time_days is None
            or (bool(row.batch_number) and (not row.supplier_name or row.purchase_price is None or row.mrp is None))
        )
        if missing_here:
            missing_info_count += 1

        canon_med = Medicine.compute_canonical_key(row.medicine_name, row.brand_name)
        try:
            med = existing_meds.get(canon_med)
            if med is None:
                med = Medicine(
                    medicine_name=row.medicine_name.strip(),
                    brand_name=row.brand_name,
                    generic_name=row.generic_name,
                    category=row.category,
                    unit=row.unit.strip(),
                    reorder_level=row.reorder_level,
                    max_stock_level=row.max_stock_level,
                    pack_size=row.pack_size,
                    supplier_lead_time_days=row.supplier_lead_time_days,
                    preferred_supplier=row.preferred_supplier or row.supplier_name,
                    is_active=True,
                )
                db.add(med)
                db.flush()
                existing_meds[canon_med] = med
                medicines_created += 1
            elif not row.batch_number:
                duplicate_count += 1
                rejected_details.append(
                    f"Row {row.row_number}: Medicine '{row.medicine_name}' already exists (skipped)."
                )
                continue
            else:
                medicines_reused += 1

            if row.batch_number and row.expiry_date is not None:
                b_canon = Batch.compute_canonical_key(med.id, row.batch_number)
                dup_batch = db.execute(
                    select(Batch).where(Batch.canonical_batch_key == b_canon)
                ).scalars().first()
                if dup_batch is not None:
                    duplicate_count += 1
                    rejected_details.append(
                        f"Row {row.row_number}: Batch '{row.batch_number}' for '{row.medicine_name}' already exists."
                    )
                    continue

                batch = Batch(
                    medicine_id=med.id,
                    batch_number=row.batch_number.strip(),
                    expiry_date=row.expiry_date,
                    received_date=today,
                    quantity_received=row.opening_stock,
                    current_stock=0,
                    purchase_price=row.purchase_price if row.purchase_price is not None else Decimal("0.00"),
                    mrp=row.mrp if row.mrp is not None else Decimal("0.00"),
                    supplier_name=row.supplier_name,
                    storage_location=row.storage_location,
                )
                db.add(batch)
                db.flush()
                batches_created += 1

                if row.opening_stock > 0:
                    record_stock_transaction(
                        db,
                        TransactionCreate(
                            medicine_id=med.id,
                            batch_id=batch.id,
                            transaction_type=TransactionType.PURCHASE,
                            quantity=row.opening_stock,
                            reference_type="OPENING_STOCK",
                            reference_id=f"pilot-row-{row.row_number}",
                            notes=f"Pilot onboarding opening stock ({payload.filename or 'CSV/XLSX'})",
                            idempotency_key=f"onboard-{upload_token}-r{row.row_number}-b{batch.id}",
                        ),
                        commit=False,
                    )
                    opening_units += row.opening_stock

            db.commit()
            imported_count += 1
        except (LedgerError, ValueError) as exc:
            db.rollback()
            rejected_count += 1
            rejected_details.append(f"Row {row.row_number} ('{row.medicine_name}'): {exc}")

    return OnboardingConfirmResponse(
        medicines_created=medicines_created,
        medicines_reused=medicines_reused,
        batches_created=batches_created,
        opening_stock_units_recorded=opening_units,
        rejected_count=rejected_count,
        duplicate_count=duplicate_count,
        summary=OnboardingImportSummary(
            total_records=len(payload.rows),
            successfully_imported_records=imported_count,
            rejected_records=rejected_count,
            duplicate_records=duplicate_count,
            missing_information_records=missing_info_count,
        ),
        rejected_details=rejected_details,
        imported_at=datetime.now(timezone.utc),
    )
