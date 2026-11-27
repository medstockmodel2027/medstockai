from datetime import date, timedelta
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.models.batch import Batch
from app.models.inventory_transaction import InventoryTransaction
from app.models.medicine import Medicine
from app.models.purchase import PurchaseInvoice, PurchaseInvoiceLine


TEST_DATABASE_URL = "sqlite:///:memory:"

test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


@pytest.fixture(autouse=True)
def setup_test_db():
    """Create fresh tables before each test and drop them after."""
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture
def db_session():
    """Provide a database session for setup and direct DB assertions."""
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(db_session):
    """TestClient with get_db overridden to the isolated in-memory test DB."""
    def override_get_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    test_client = TestClient(app, raise_server_exceptions=False)
    yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def med_dolo(db_session) -> Medicine:
    med = Medicine(
        medicine_name="Paracetamol 650mg",
        brand_name="Dolo 650",
        generic_name="Paracetamol",
        category="Analgesics",
        unit="strip",
        reorder_level=20,
    )
    db_session.add(med)
    db_session.commit()
    db_session.refresh(med)
    return med


@pytest.fixture
def med_mox(db_session) -> Medicine:
    med = Medicine(
        medicine_name="Amoxicillin 500mg",
        brand_name="Mox 500",
        generic_name="Amoxicillin Trihydrate",
        category="Antibiotics",
        unit="strip",
        reorder_level=15,
    )
    db_session.add(med)
    db_session.commit()
    db_session.refresh(med)
    return med


def _csv_bytes(rows: list[list[str]], header: list[str] | None = None) -> bytes:
    cols = header or [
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
    lines = [",".join(cols)] + [",".join(r) for r in rows]
    return ("\n".join(lines) + "\n").encode("utf-8")


# ==============================================================================
# 1. Valid Multi-Medicine / Multi-Batch Import & Free Quantity Handling
# ==============================================================================

def test_valid_purchase_invoice_preview_and_confirm_with_free_qty(client, db_session, med_dolo, med_mox):
    """
    Stage A preview does not mutate DB; Stage B confirm imports multiple medicines/batches,
    handles free scheme quantities (stock += paid + free; cost only on paid + GST),
    and posts ledger entries with PURCHASE_INVOICE reference.
    """
    today = date.today()
    exp1 = (today + timedelta(days=365)).isoformat()
    exp2 = (today + timedelta(days=240)).isoformat()
    inv_date = today.isoformat()

    csv_data = _csv_bytes([
        [
            "Apex Pharma Distributors", "INV-2026-101", inv_date,
            "Paracetamol 650mg", "Dolo 650", "DOLO-A1", exp1,
            "10", "2", "20.00", "30.00", "12.00",
        ],
        [
            "Apex Pharma Distributors", "INV-2026-101", inv_date,
            "Amoxicillin 500mg", "Mox 500", "MOX-B1", exp2,
            "20", "0", "50.00", "75.00", "5.00",
        ],
    ])

    # Stage A: Preview
    preview_res = client.post(
        "/api/purchases/import/preview",
        files={"file": ("invoice_101.csv", csv_data, "text/csv")},
    )
    assert preview_res.status_code == 200
    preview = preview_res.json()

    assert preview["can_import"] is True
    assert preview["total_rows"] == 2
    assert preview["valid_rows"] == 2
    assert preview["error_rows"] == 0
    assert preview["total_quantity"] == 30
    assert preview["total_free_quantity"] == 2
    assert preview["total_units_to_add"] == 32
    # Line 1: 10 * 20.00 * 1.12 = 224.00; Line 2: 20 * 50.00 * 1.05 = 1050.00; Total = 1274.00
    assert preview["total_invoice_amount"] == "1274.00"
    assert preview["rows"][0]["batch_action"] == "create_new"
    assert preview["rows"][0]["line_amount"] == "224.00"
    assert preview["rows"][1]["line_amount"] == "1050.00"

    # Confirm preview did NOT mutate DB
    assert db_session.query(PurchaseInvoice).count() == 0
    assert db_session.query(Batch).count() == 0
    assert db_session.query(InventoryTransaction).count() == 0

    # Stage B: Confirm
    confirm_res = client.post("/api/purchases/import/confirm", json=preview["confirm_payload"])
    assert confirm_res.status_code == 201
    inv = confirm_res.json()

    assert inv["supplier_name"] == "Apex Pharma Distributors"
    assert inv["supplier_invoice_number"] == "INV-2026-101"
    assert inv["import_status"] == "IMPORTED"
    assert inv["total_invoice_amount"] == "1274.00"
    assert len(inv["lines"]) == 2
    assert inv["lines"][0]["quantity_purchased"] == 10
    assert inv["lines"][0]["free_quantity"] == 2
    assert inv["lines"][0]["total_units_received"] == 12
    assert inv["lines"][0]["line_amount"] == "224.00"

    # Check batches & ledger transactions
    dolo_batch = db_session.query(Batch).filter_by(medicine_id=med_dolo.id, batch_number="DOLO-A1").one()
    mox_batch = db_session.query(Batch).filter_by(medicine_id=med_mox.id, batch_number="MOX-B1").one()
    assert dolo_batch.current_stock == 12
    assert dolo_batch.quantity_received == 12
    assert mox_batch.current_stock == 20

    txs = db_session.query(InventoryTransaction).order_by(InventoryTransaction.id.asc()).all()
    assert len(txs) == 2
    assert txs[0].transaction_type == "PURCHASE"
    assert txs[0].quantity == 12
    assert txs[0].stock_before == 0
    assert txs[0].stock_after == 12
    assert txs[0].reference_type == "PURCHASE_INVOICE"
    assert txs[0].reference_id == str(inv["id"])
    assert txs[1].quantity == 20
    assert txs[1].stock_before == 0
    assert txs[1].stock_after == 20

    # Verify list & get endpoints
    list_res = client.get("/api/purchases")
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 1
    get_res = client.get(f"/api/purchases/{inv['id']}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == inv["id"]


# ==============================================================================
# 2. Existing Batch Handling Across Multiple Purchase Invoices
# ==============================================================================

def test_existing_batch_receives_stock_via_ledger_across_multiple_invoices(client, db_session, med_dolo):
    """
    Importing a second purchase invoice for an existing (medicine, batch) adds stock
    via the Inventory Transaction Ledger without overwriting existing stock.
    """
    today = date.today()
    exp = (today + timedelta(days=300)).isoformat()

    # Pre-create existing batch via /api/batches (stock=25, opening ledger row created)
    b_res = client.post(
        "/api/batches",
        json={
            "medicine_id": med_dolo.id,
            "batch_number": "SHARED-BATCH-01",
            "expiry_date": exp,
            "quantity_received": 25,
            "purchase_price": "18.00",
            "mrp": "28.00",
        },
    )
    assert b_res.status_code == 201
    batch_id = b_res.json()["id"]

    # Import purchase invoice for the same medicine + batch (+15 paid + 5 free = +20)
    csv_data = _csv_bytes([[
        "MedLine Wholesale", "INV-2026-202", today.isoformat(),
        "Paracetamol 650mg", "Dolo 650", "SHARED-BATCH-01", exp,
        "15", "5", "18.50", "28.00", "12.00",
    ]])

    preview = client.post(
        "/api/purchases/import/preview",
        files={"file": ("inv202.csv", csv_data, "text/csv")},
    ).json()
    assert preview["can_import"] is True
    assert preview["rows"][0]["batch_action"] == "update_existing"
    assert preview["rows"][0]["existing_batch_id"] == batch_id
    assert preview["rows"][0]["existing_batch_stock"] == 25

    confirm_res = client.post("/api/purchases/import/confirm", json=preview["confirm_payload"])
    assert confirm_res.status_code == 201
    inv_id = confirm_res.json()["id"]

    # Import a SECOND invoice for the same medicine + batch (+10)
    csv_data_2 = _csv_bytes([[
        "Another Distributor", "INV-2026-303", today.isoformat(),
        "Paracetamol 650mg", "Dolo 650", "SHARED-BATCH-01", exp,
        "10", "0", "19.00", "28.00", "12.00",
    ]])
    preview_2 = client.post(
        "/api/purchases/import/preview",
        files={"file": ("inv303.csv", csv_data_2, "text/csv")},
    ).json()
    assert preview_2["can_import"] is True
    confirm_2 = client.post("/api/purchases/import/confirm", json=preview_2["confirm_payload"])
    assert confirm_2.status_code == 201

    # Verify cumulative batch stock (25 + 20 + 10 = 55) and 3 ledger rows (opening + 2 purchases)
    db_session.expire_all()
    batch_row = db_session.get(Batch, batch_id)
    assert batch_row.current_stock == 55
    assert batch_row.quantity_received == 55

    txs = (
        db_session.query(InventoryTransaction)
        .filter_by(batch_id=batch_id)
        .order_by(InventoryTransaction.id.asc())
        .all()
    )
    assert len(txs) == 3
    assert [(t.stock_before, t.stock_after, t.reference_type) for t in txs] == [
        (0, 25, "BATCH_OPENING"),
        (25, 45, "PURCHASE_INVOICE"),
        (45, 55, "PURCHASE_INVOICE"),
    ]
    assert txs[1].reference_id == str(inv_id)


# ==============================================================================
# 3. Validation Tests: Unmatched Medicines, Expiry, Quantities, Prices, Headers
# ==============================================================================

def test_unmatched_medicine_flagged_and_never_auto_created(client, db_session, med_dolo):
    """Unmatched medicines block import in preview and confirm without creating Medicine rows."""
    today = date.today()
    exp = (today + timedelta(days=180)).isoformat()
    csv_data = _csv_bytes([[
        "Apex Pharma", "INV-UNMATCHED-1", today.isoformat(),
        "Unknown Drug 999mg", "UnknownBrand", "UNK-1", exp,
        "10", "0", "12.00", "20.00", "5.00",
    ]])

    res = client.post(
        "/api/purchases/import/preview",
        files={"file": ("unmatched.csv", csv_data, "text/csv")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["can_import"] is False
    assert data["error_rows"] == 1
    assert len(data["unmatched_medicines"]) == 1
    assert data["unmatched_medicines"][0]["medicine_name"] == "Unknown Drug 999mg"
    assert data["confirm_payload"] is None

    # Attempting to confirm directly with unmatched name is rejected (422) and creates 0 medicines
    confirm_res = client.post(
        "/api/purchases/import/confirm",
        json={
            "supplier_name": "Apex Pharma",
            "invoice_number": "INV-UNMATCHED-1",
            "invoice_date": today.isoformat(),
            "lines": [
                {
                    "medicine_name": "Unknown Drug 999mg",
                    "brand_name": "UnknownBrand",
                    "batch_number": "UNK-1",
                    "expiry_date": exp,
                    "quantity": 10,
                    "free_quantity": 0,
                    "purchase_price": "12.00",
                    "mrp": "20.00",
                    "gst_percent": "5.00",
                }
            ],
        },
    )
    assert confirm_res.status_code == 422
    assert db_session.query(Medicine).count() == 1  # Only med_dolo


def test_invalid_expiry_quantities_prices_and_duplicate_rows(client, med_dolo):
    """Verify clear row-level errors for expired/invalid dates, bad quantities/prices, and duplicate rows."""
    today = date.today()
    past_date = (today - timedelta(days=5)).isoformat()
    valid_exp = (today + timedelta(days=180)).isoformat()

    csv_data = _csv_bytes([
        # Row 1: expired date + negative quantity + invalid price
        [
            "Apex Pharma", "INV-BAD-1", today.isoformat(),
            "Paracetamol 650mg", "Dolo 650", "B-EXP", past_date,
            "-5", "-1", "-10.00", "not-a-price", "120.00",
        ],
        # Row 2: malformed expiry date
        [
            "Apex Pharma", "INV-BAD-1", today.isoformat(),
            "Paracetamol 650mg", "Dolo 650", "B-BADDATE", "2026-99-99",
            "10", "0", "15.00", "25.00", "12.00",
        ],
        # Row 3: valid row
        [
            "Apex Pharma", "INV-BAD-1", today.isoformat(),
            "Paracetamol 650mg", "Dolo 650", "B-DUP", valid_exp,
            "10", "0", "15.00", "25.00", "12.00",
        ],
        # Row 4: duplicate (medicine, batch) in same CSV
        [
            "Apex Pharma", "INV-BAD-1", today.isoformat(),
            "Paracetamol 650mg", "Dolo 650", "b-dup", valid_exp,
            "5", "0", "15.00", "25.00", "12.00",
        ],
    ])

    res = client.post(
        "/api/purchases/import/preview",
        files={"file": ("bad_rows.csv", csv_data, "text/csv")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["can_import"] is False
    assert data["error_rows"] == 3

    row1_errs = " | ".join(data["rows"][0]["errors"])
    assert "already expired" in row1_errs
    assert "quantity" in row1_errs
    assert "free_quantity" in row1_errs
    assert "purchase_price" in row1_errs
    assert "mrp" in row1_errs
    assert "gst_percent" in row1_errs

    assert "Invalid expiry_date" in " | ".join(data["rows"][1]["errors"])
    assert "Duplicate row in CSV" in " | ".join(data["rows"][3]["errors"])


def test_csv_file_security_headers_encoding_and_size_limits(client):
    """Reject missing headers, non-UTF8 bytes, wrong extensions, and >2MB uploads."""
    # Missing required headers
    bad_header_csv = b"supplier_name,invoice_number\nApex,INV-1\n"
    res_hdr = client.post(
        "/api/purchases/import/preview",
        files={"file": ("bad_headers.csv", bad_header_csv, "text/csv")},
    )
    assert res_hdr.status_code == 422
    assert "Missing required CSV columns" in res_hdr.json()["detail"]

    # Non-UTF-8 binary payload
    res_enc = client.post(
        "/api/purchases/import/preview",
        files={"file": ("binary.csv", b"\xff\xfe\x00\x00", "text/csv")},
    )
    assert res_enc.status_code == 422
    assert "UTF-8" in res_enc.json()["detail"]

    # Non-CSV filename
    res_ext = client.post(
        "/api/purchases/import/preview",
        files={"file": ("payload.exe", b"MZ...", "application/octet-stream")},
    )
    assert res_ext.status_code == 422

    # Oversized (> 2 MB) upload -> 413
    oversized = b"a" * (2 * 1024 * 1024 + 10)
    res_big = client.post(
        "/api/purchases/import/preview",
        files={"file": ("huge.csv", oversized, "text/csv")},
    )
    assert res_big.status_code == 413


# ==============================================================================
# 4. Duplicate Invoice & Duplicate Confirmation Protection
# ==============================================================================

def test_duplicate_invoice_and_duplicate_confirm_rejected(client, db_session, med_dolo):
    """Prevent importing the same invoice number/supplier, same CSV file, or same idempotency_key twice."""
    today = date.today()
    exp = (today + timedelta(days=200)).isoformat()
    csv_data = _csv_bytes([[
        "Apex Pharma", "INV-DUP-900", today.isoformat(),
        "Paracetamol 650mg", "Dolo 650", "DUP-B1", exp,
        "10", "0", "20.00", "30.00", "12.00",
    ]])

    preview1 = client.post(
        "/api/purchases/import/preview",
        files={"file": ("dup900.csv", csv_data, "text/csv")},
    ).json()
    assert preview1["can_import"] is True

    confirm1 = client.post("/api/purchases/import/confirm", json=preview1["confirm_payload"])
    assert confirm1.status_code == 201

    # Re-confirm same payload -> 409 Conflict
    confirm_dup = client.post("/api/purchases/import/confirm", json=preview1["confirm_payload"])
    assert confirm_dup.status_code == 409

    # Re-confirm with different invoice number but same Idempotency-Key header -> 409 Conflict
    second_payload = {
        **preview1["confirm_payload"],
        "invoice_number": "INV-DUP-901",
        "idempotency_key": None,
        "file_checksum": None,
    }
    res_idem = client.post(
        "/api/purchases/import/confirm",
        headers={"Idempotency-Key": preview1["confirm_payload"]["idempotency_key"]},
        json=second_payload,
    )
    assert res_idem.status_code == 409

    # Previewing the same CSV file again flags duplicate invoice & duplicate file
    preview_again = client.post(
        "/api/purchases/import/preview",
        files={"file": ("dup900.csv", csv_data, "text/csv")},
    ).json()
    assert preview_again["can_import"] is False
    assert preview_again["is_duplicate_invoice"] is True
    assert preview_again["is_duplicate_file"] is True

    # Confirm stock was only added once (10 units)
    batch = db_session.query(Batch).filter_by(batch_number="DUP-B1").one()
    assert batch.current_stock == 10


# ==============================================================================
# 5. Atomic Rollback When One Line Fails
# ==============================================================================

def test_atomic_rollback_when_second_line_fails(client, db_session, med_dolo, med_mox):
    """
    If line 1 succeeds in-session and line 2 fails (either validation error or DB error),
    the entire invoice, all lines, any newly created batch, and all ledger stock updates
    must roll back completely.
    """
    today = date.today()
    valid_exp = (today + timedelta(days=200)).isoformat()
    past_exp = (today - timedelta(days=1)).isoformat()

    # Case A: Line 1 creates a new batch, Line 2 fails validation (expired date)
    res_fail = client.post(
        "/api/purchases/import/confirm",
        json={
            "supplier_name": "Apex Pharma",
            "invoice_number": "INV-ROLLBACK-1",
            "invoice_date": today.isoformat(),
            "lines": [
                {
                    "medicine_id": med_dolo.id,
                    "batch_number": "RB-BATCH-1",
                    "expiry_date": valid_exp,
                    "quantity": 25,
                    "free_quantity": 5,
                    "purchase_price": "20.00",
                    "mrp": "30.00",
                    "gst_percent": "12.00",
                },
                {
                    "medicine_id": med_mox.id,
                    "batch_number": "RB-BATCH-2",
                    "expiry_date": past_exp,
                    "quantity": 10,
                    "free_quantity": 0,
                    "purchase_price": "40.00",
                    "mrp": "60.00",
                    "gst_percent": "12.00",
                },
            ],
        },
    )
    assert res_fail.status_code == 422
    assert db_session.query(PurchaseInvoice).count() == 0
    assert db_session.query(PurchaseInvoiceLine).count() == 0
    assert db_session.query(Batch).count() == 0
    assert db_session.query(InventoryTransaction).count() == 0

    # Case B: Existing batch on line 1 + injected ledger insert failure on line 2
    b_res = client.post(
        "/api/batches",
        json={
            "medicine_id": med_dolo.id,
            "batch_number": "RB-EXISTING",
            "expiry_date": valid_exp,
            "quantity_received": 15,
            "purchase_price": "20.00",
            "mrp": "30.00",
        },
    )
    assert b_res.status_code == 201
    existing_batch_id = b_res.json()["id"]

    insert_count = {"n": 0}

    def fail_on_second_tx(mapper, connection, target):
        insert_count["n"] += 1
        if insert_count["n"] == 2:
            raise RuntimeError("Simulated mid-invoice ledger failure")

    event.listen(InventoryTransaction, "before_insert", fail_on_second_tx)
    try:
        res_crash = client.post(
            "/api/purchases/import/confirm",
            json={
                "supplier_name": "Apex Pharma",
                "invoice_number": "INV-ROLLBACK-2",
                "invoice_date": today.isoformat(),
                "lines": [
                    {
                        "medicine_id": med_dolo.id,
                        "batch_number": "RB-EXISTING",
                        "expiry_date": valid_exp,
                        "quantity": 10,
                        "free_quantity": 0,
                        "purchase_price": "20.00",
                        "mrp": "30.00",
                        "gst_percent": "12.00",
                    },
                    {
                        "medicine_id": med_mox.id,
                        "batch_number": "RB-NEW-FAIL",
                        "expiry_date": valid_exp,
                        "quantity": 12,
                        "free_quantity": 0,
                        "purchase_price": "40.00",
                        "mrp": "60.00",
                        "gst_percent": "12.00",
                    },
                ],
            },
        )
        assert res_crash.status_code == 500
    finally:
        event.remove(InventoryTransaction, "before_insert", fail_on_second_tx)

    db_session.expire_all()
    assert db_session.query(PurchaseInvoice).count() == 0
    assert db_session.query(PurchaseInvoiceLine).count() == 0
    assert db_session.query(Batch).count() == 1
    assert db_session.get(Batch, existing_batch_id).current_stock == 15
    assert db_session.query(InventoryTransaction).count() == 1  # Only initial BATCH_OPENING


# ==============================================================================
# 6. Template & Sample CSV Download Endpoints
# ==============================================================================

def test_download_csv_template_and_sample(client, med_dolo, med_mox):
    """Downloadable CSV template and sample invoice match standard format and preview cleanly."""
    tpl_res = client.get("/api/purchases/import/template")
    assert tpl_res.status_code == 200
    assert "text/csv" in tpl_res.headers["content-type"]
    assert "supplier_name,invoice_number,invoice_date" in tpl_res.text

    sample_res = client.get("/api/purchases/import/sample")
    assert sample_res.status_code == 200
    assert "text/csv" in sample_res.headers["content-type"]

    # Sample CSV previews as ready to import when matching medicines exist
    preview_res = client.post(
        "/api/purchases/import/preview",
        files={"file": ("purchase_invoice_sample.csv", sample_res.content, "text/csv")},
    )
    assert preview_res.status_code == 200
    assert preview_res.json()["can_import"] is True
    assert preview_res.json()["total_rows"] == 2


def test_mismatched_expected_line_or_invoice_total_rolls_back(client, db_session, med_dolo):
    """If caller supplies expected_line_amount or expected_total_amount that mismatches, reject and roll back."""
    today = date.today()
    exp = (today + timedelta(days=200)).isoformat()

    res_bad_line = client.post(
        "/api/purchases/import/confirm",
        json={
            "supplier_name": "Apex Pharma",
            "invoice_number": "INV-TOT-1",
            "invoice_date": today.isoformat(),
            "lines": [
                {
                    "medicine_id": med_dolo.id,
                    "batch_number": "TOT-B1",
                    "expiry_date": exp,
                    "quantity": 10,
                    "free_quantity": 0,
                    "purchase_price": "20.00",
                    "mrp": "30.00",
                    "gst_percent": "12.00",
                    "expected_line_amount": "999.00",
                }
            ],
        },
    )
    assert res_bad_line.status_code == 422
    assert "expected_line_amount" in res_bad_line.json()["detail"]

    res_bad_total = client.post(
        "/api/purchases/import/confirm",
        json={
            "supplier_name": "Apex Pharma",
            "invoice_number": "INV-TOT-2",
            "invoice_date": today.isoformat(),
            "expected_total_amount": "500.00",
            "lines": [
                {
                    "medicine_id": med_dolo.id,
                    "batch_number": "TOT-B2",
                    "expiry_date": exp,
                    "quantity": 10,
                    "free_quantity": 0,
                    "purchase_price": "20.00",
                    "mrp": "30.00",
                    "gst_percent": "12.00",
                }
            ],
        },
    )
    assert res_bad_total.status_code == 422
    assert "expected_total_amount" in res_bad_total.json()["detail"]
    assert db_session.query(PurchaseInvoice).count() == 0
    assert db_session.query(Batch).count() == 0
    assert db_session.query(InventoryTransaction).count() == 0
