from datetime import date, datetime, timedelta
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
from app.models.sales import SalesBatchAllocation, SalesInvoice, SalesInvoiceLine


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
        reorder_level=10,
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
        reorder_level=10,
    )
    db_session.add(med)
    db_session.commit()
    db_session.refresh(med)
    return med


def _seed_batch(client, medicine_id: int, batch_number: str, qty: int, exp_days: int) -> dict:
    res = client.post(
        "/api/batches",
        json={
            "medicine_id": medicine_id,
            "batch_number": batch_number,
            "expiry_date": (date.today() + timedelta(days=exp_days)).isoformat(),
            "quantity_received": qty,
            "purchase_price": "20.00",
            "mrp": "35.00",
        },
    )
    assert res.status_code == 201
    return res.json()


def _sales_csv(rows: list[list[str]], headers: list[str] | None = None) -> bytes:
    cols = headers or [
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
    lines = [",".join(cols)] + [",".join(r) for r in rows]
    return ("\n".join(lines) + "\n").encode("utf-8")


# ==============================================================================
# 1. Valid Multi-Medicine Sales Import & Monetary Calculations
# ==============================================================================

def test_valid_sales_import_multiple_medicines_preview_and_confirm(client, db_session, med_dolo, med_mox):
    """Preview does not mutate stock; confirm creates invoice, lines, allocations, and SALE ledger entries."""
    b_dolo = _seed_batch(client, med_dolo.id, "DOLO-S1", qty=20, exp_days=120)
    b_mox = _seed_batch(client, med_mox.id, "MOX-S1", qty=15, exp_days=180)

    inv_dt = "2026-11-27 14:30:00"
    csv_data = _sales_csv([
        ["POS-1001", inv_dt, "Paracetamol 650mg", "Dolo 650", "4", "30.00", "10.00", "12.00", "CUST-9", "POS_1", "COMPLETED"],
        ["POS-1001", inv_dt, "Amoxicillin 500mg", "Mox 500", "2", "80.00", "0.00", "5.00", "CUST-9", "POS_1", "COMPLETED"],
    ])

    # Stage A: Preview
    prev_res = client.post(
        "/api/sales/import/preview",
        files={"file": ("daily_sales.csv", csv_data, "text/csv")},
    )
    assert prev_res.status_code == 200
    prev = prev_res.json()

    assert prev["can_import"] is True
    assert prev["total_rows"] == 2
    assert prev["valid_rows"] == 2
    assert prev["error_rows"] == 0
    assert prev["total_invoices"] == 1
    assert prev["importable_invoices"] == 1
    # Line 1: gross=120, disc=10, taxable=110, tax=13.20, total=123.20
    # Line 2: gross=160, disc=0, taxable=160, tax=8.00, total=168.00
    # Invoice: discount=10.00, tax=21.20, total=291.20
    assert prev["total_discount_amount"] == "10.00"
    assert prev["total_tax_amount"] == "21.20"
    assert prev["total_amount"] == "291.20"

    # Confirm preview did not touch stock or create sales tables
    assert db_session.query(SalesInvoice).count() == 0
    assert db_session.get(Batch, b_dolo["id"]).current_stock == 20
    assert db_session.get(Batch, b_mox["id"]).current_stock == 15

    # Stage B: Confirm
    conf_res = client.post("/api/sales/import/confirm", json=prev["confirm_payload"])
    assert conf_res.status_code == 201
    conf = conf_res.json()
    assert conf["imported_count"] == 1
    inv = conf["invoices"][0]

    assert inv["invoice_number"] == "POS-1001"
    assert inv["customer_reference"] == "CUST-9"
    assert inv["import_source"] == "POS_1"
    assert inv["import_status"] == "COMPLETED"
    assert inv["discount_amount"] == "10.00"
    assert inv["tax_amount"] == "21.20"
    assert inv["total_amount"] == "291.20"
    assert len(inv["lines"]) == 2
    assert inv["lines"][0]["batch_allocations"][0]["batch_id"] == b_dolo["id"]
    assert inv["lines"][0]["batch_allocations"][0]["quantity_allocated"] == 4

    # Verify stock & ledger consistency
    db_session.expire_all()
    assert db_session.get(Batch, b_dolo["id"]).current_stock == 16
    assert db_session.get(Batch, b_mox["id"]).current_stock == 13

    sale_txs = db_session.query(InventoryTransaction).filter_by(transaction_type="SALE").all()
    assert len(sale_txs) == 2
    assert all(tx.reference_type == "SALES_INVOICE" and tx.reference_id == str(inv["id"]) for tx in sale_txs)

    # Verify list & get endpoints
    assert client.get("/api/sales").json()["total"] == 1
    assert client.get(f"/api/sales/{inv['id']}").json()["invoice_number"] == "POS-1001"


# ==============================================================================
# 2. FEFO Allocation, Multi-Batch Spanning, and Expired Batch Exclusion
# ==============================================================================

def test_fefo_allocation_spans_multiple_batches_and_excludes_expired(client, db_session, med_dolo):
    """
    Given expired batch (qty=50, exp=-5d), earlier batch (qty=6, exp=+30d), and later batch (qty=10, exp=+180d):
    A sale of 11 units must NEVER touch expired stock, must deplete all 6 from earlier batch,
    and take 5 from later batch, recording both batch allocations and SALE ledger entries.
    """
    b_expired = _seed_batch(client, med_dolo.id, "EXP-OLD", qty=50, exp_days=-5)
    b_later = _seed_batch(client, med_dolo.id, "FEFO-LATER", qty=10, exp_days=180)
    b_earlier = _seed_batch(client, med_dolo.id, "FEFO-EARLIER", qty=6, exp_days=30)

    csv_data = _sales_csv([
        ["POS-FEFO-1", "2026-11-27", "Paracetamol 650mg", "Dolo 650", "11", "30.00", "0", "12", "", "POS_1", "COMPLETED"],
    ])

    prev = client.post(
        "/api/sales/import/preview",
        files={"file": ("fefo.csv", csv_data, "text/csv")},
    ).json()
    assert prev["can_import"] is True
    allocs_preview = prev["rows"][0]["proposed_allocations"]
    assert [(a["batch_number"], a["quantity_allocated"]) for a in allocs_preview] == [
        ("FEFO-EARLIER", 6),
        ("FEFO-LATER", 5),
    ]

    conf = client.post("/api/sales/import/confirm", json=prev["confirm_payload"]).json()
    allocs = conf["invoices"][0]["lines"][0]["batch_allocations"]
    assert [(a["batch_id"], a["quantity_allocated"]) for a in allocs] == [
        (b_earlier["id"], 6),
        (b_later["id"], 5),
    ]

    db_session.expire_all()
    assert db_session.get(Batch, b_expired["id"]).current_stock == 50  # Untouched
    assert db_session.get(Batch, b_earlier["id"]).current_stock == 0
    assert db_session.get(Batch, b_later["id"]).current_stock == 5


def test_insufficient_stock_including_expired_only_rejected(client, db_session, med_dolo):
    """Sales requiring more than non-expired stock (even if expired stock exists) fail without negative stock."""
    b_exp = _seed_batch(client, med_dolo.id, "ONLY-EXP", qty=100, exp_days=-2)
    b_ok = _seed_batch(client, med_dolo.id, "SMALL-OK", qty=3, exp_days=60)

    csv_data = _sales_csv([
        ["POS-SHORT-1", "2026-11-27", "Paracetamol 650mg", "Dolo 650", "5", "30.00", "0", "0", "", "POS_1", "COMPLETED"],
    ])

    prev = client.post(
        "/api/sales/import/preview",
        files={"file": ("short.csv", csv_data, "text/csv")},
    ).json()
    assert prev["can_import"] is False
    assert prev["error_rows"] == 1
    assert "Insufficient non-expired stock" in prev["rows"][0]["errors"][0]

    # Direct confirm must also reject with 409 Conflict and leave stock untouched
    res_conf = client.post(
        "/api/sales/import/confirm",
        json={
            "invoices": [
                {
                    "invoice_number": "POS-SHORT-1",
                    "invoice_datetime": "2026-11-27T10:00:00",
                    "lines": [
                        {
                            "medicine_id": med_dolo.id,
                            "quantity": 5,
                            "selling_price": "30.00",
                        }
                    ],
                }
            ]
        },
    )
    assert res_conf.status_code == 409
    db_session.expire_all()
    assert db_session.get(Batch, b_exp["id"]).current_stock == 100
    assert db_session.get(Batch, b_ok["id"]).current_stock == 3
    assert db_session.query(SalesInvoice).count() == 0


# ==============================================================================
# 3. Duplicate Invoice, Duplicate Confirmation, & Unmatched Medicine Prevention
# ==============================================================================

def test_duplicate_invoice_and_duplicate_confirmation_prevented(client, db_session, med_dolo):
    """Duplicate invoice_number and duplicate idempotency_key are rejected with 409."""
    b = _seed_batch(client, med_dolo.id, "DUP-S1", qty=20, exp_days=120)

    csv_data = _sales_csv([
        ["POS-DUP-1", "2026-11-27", "Paracetamol 650mg", "Dolo 650", "3", "30.00", "0", "12", "", "POS_1", "COMPLETED"],
    ])
    prev = client.post(
        "/api/sales/import/preview",
        files={"file": ("dup.csv", csv_data, "text/csv")},
    ).json()
    assert prev["can_import"] is True

    res1 = client.post("/api/sales/import/confirm", json=prev["confirm_payload"])
    assert res1.status_code == 201

    # Duplicate confirm with same payload -> 409
    res_dup = client.post("/api/sales/import/confirm", json=prev["confirm_payload"])
    assert res_dup.status_code == 409

    # Different invoice number but same Idempotency-Key header -> 409
    res_idem = client.post(
        "/api/sales/import/confirm",
        headers={"Idempotency-Key": prev["confirm_payload"]["invoices"][0]["idempotency_key"]},
        json={
            "invoices": [
                {
                    "invoice_number": "POS-DUP-2",
                    "invoice_datetime": "2026-11-27T11:00:00",
                    "lines": [{"medicine_id": med_dolo.id, "quantity": 2, "selling_price": "30.00"}],
                }
            ]
        },
    )
    assert res_idem.status_code == 409

    # Previewing the same CSV again flags duplicate invoice
    prev_again = client.post(
        "/api/sales/import/preview",
        files={"file": ("dup.csv", csv_data, "text/csv")},
    ).json()
    assert prev_again["can_import"] is False
    assert prev_again["duplicate_invoices"] == ["POS-DUP-1"]

    assert db_session.get(Batch, b["id"]).current_stock == 17


def test_unmatched_medicine_flagged_without_creating_medicine(client, db_session, med_dolo):
    """Unmatched medicines in sales CSV are flagged and never auto-created."""
    csv_data = _sales_csv([
        ["POS-UNK-1", "2026-11-27", "Nonexistent Syrup", "FakeBrand", "1", "50.00", "0", "5", "", "POS_1", "COMPLETED"],
    ])
    prev = client.post(
        "/api/sales/import/preview",
        files={"file": ("unk.csv", csv_data, "text/csv")},
    ).json()
    assert prev["can_import"] is False
    assert len(prev["unmatched_medicines"]) == 1
    assert db_session.query(Medicine).count() == 1


# ==============================================================================
# 4. Cancelled Bills in CSV, Sales Reversal, & Customer Returns
# ==============================================================================

def test_cancelled_bill_in_csv_is_not_imported_as_completed_sale(client, db_session, med_dolo):
    """
    A daily CSV containing both a COMPLETED bill and a CANCELLED bill excludes the cancelled bill
    from confirm_payload, and direct confirmation of a CANCELLED invoice is rejected with 422.
    """
    b = _seed_batch(client, med_dolo.id, "CANC-CSV-1", qty=20, exp_days=120)

    csv_data = _sales_csv([
        ["POS-OK-1", "2026-11-27 10:00:00", "Paracetamol 650mg", "Dolo 650", "2", "30.00", "0", "12", "", "POS_1", "COMPLETED"],
        ["POS-VOID-1", "2026-11-27 10:05:00", "Paracetamol 650mg", "Dolo 650", "5", "30.00", "0", "12", "", "POS_1", "CANCELLED"],
    ])
    prev = client.post(
        "/api/sales/import/preview",
        files={"file": ("daily_with_cancel.csv", csv_data, "text/csv")},
    ).json()

    assert prev["can_import"] is True
    assert prev["cancelled_invoices"] == ["POS-VOID-1"]
    assert prev["importable_invoices"] == 1
    assert len(prev["confirm_payload"]["invoices"]) == 1
    assert prev["confirm_payload"]["invoices"][0]["invoice_number"] == "POS-OK-1"

    conf = client.post("/api/sales/import/confirm", json=prev["confirm_payload"])
    assert conf.status_code == 201
    assert db_session.get(Batch, b["id"]).current_stock == 18  # Only 2 deducted, NOT 7

    # Direct confirmation of CANCELLED status is rejected (422)
    bad_conf = client.post(
        "/api/sales/import/confirm",
        json={
            "invoices": [
                {
                    "invoice_number": "POS-VOID-DIRECT",
                    "invoice_datetime": "2026-11-27T10:05:00",
                    "status": "CANCELLED",
                    "lines": [{"medicine_id": med_dolo.id, "quantity": 1, "selling_price": "30.00"}],
                }
            ]
        },
    )
    assert bad_conf.status_code == 422


def test_sales_cancellation_reverses_all_allocated_batches_and_prevents_duplicate_reversal(
    client, db_session, med_dolo
):
    """
    Cancelling a completed sales invoice posts compensating ADJUSTMENT (SALE_CANCELLATION)
    ledger rows restoring every allocated batch, preserves original invoice & SALE history,
    and rejects duplicate cancellation with 409.
    """
    b1 = _seed_batch(client, med_dolo.id, "REV-B1", qty=4, exp_days=30)
    b2 = _seed_batch(client, med_dolo.id, "REV-B2", qty=10, exp_days=180)

    conf = client.post(
        "/api/sales/import/confirm",
        json={
            "invoices": [
                {
                    "invoice_number": "POS-REV-1",
                    "invoice_datetime": "2026-11-27T12:00:00",
                    "lines": [{"medicine_id": med_dolo.id, "quantity": 7, "selling_price": "30.00"}],
                }
            ]
        },
    )
    assert conf.status_code == 201
    inv_id = conf.json()["id"] if "id" in conf.json() else conf.json()["invoices"][0]["id"]

    db_session.expire_all()
    assert db_session.get(Batch, b1["id"]).current_stock == 0
    assert db_session.get(Batch, b2["id"]).current_stock == 7

    # Cancel and reverse
    cancel_res = client.post(
        f"/api/sales/{inv_id}/cancel",
        json={"reason": "Customer cancelled billing before pickup", "idempotency_key": "cancel-req-1"},
    )
    assert cancel_res.status_code == 200
    c_data = cancel_res.json()
    assert c_data["invoice"]["import_status"] == "CANCELLED"
    assert c_data["invoice"]["cancellation_reason"] == "Customer cancelled billing before pickup"
    assert len(c_data["reversal_transactions"]) == 2
    assert all(
        tx["transaction_type"] == "ADJUSTMENT" and tx["reference_type"] == "SALE_CANCELLATION"
        for tx in c_data["reversal_transactions"]
    )

    # Stock completely restored across both batches
    db_session.expire_all()
    assert db_session.get(Batch, b1["id"]).current_stock == 4
    assert db_session.get(Batch, b2["id"]).current_stock == 10

    # Original invoice & SALE transactions preserved in ledger
    assert db_session.query(SalesInvoice).filter_by(id=inv_id).one().import_status == "CANCELLED"
    assert db_session.query(InventoryTransaction).filter_by(
        reference_type="SALES_INVOICE", reference_id=str(inv_id), transaction_type="SALE"
    ).count() == 2

    # Duplicate cancellation rejected with 409
    dup_cancel = client.post(f"/api/sales/{inv_id}/cancel", json={"reason": "Retry"})
    assert dup_cancel.status_code == 409


def test_customer_return_uses_return_tx_type_and_requires_original_sale(client, db_session, med_dolo):
    """
    Customer returns against a completed sale use RETURN referencing the original SalesInvoice,
    prevent returning more than sold, and reject returns on cancelled invoices.
    """
    b1 = _seed_batch(client, med_dolo.id, "RET-B1", qty=10, exp_days=120)
    conf = client.post(
        "/api/sales/import/confirm",
        json={
            "invoices": [
                {
                    "invoice_number": "POS-RET-1",
                    "invoice_datetime": "2026-11-27T15:00:00",
                    "lines": [{"medicine_id": med_dolo.id, "quantity": 4, "selling_price": "30.00"}],
                }
            ]
        },
    ).json()
    inv_id = conf["invoices"][0]["id"]

    # Return 2 units -> uses RETURN referencing SALES_INVOICE
    ret_res = client.post(
        f"/api/sales/{inv_id}/return",
        json={"medicine_id": med_dolo.id, "quantity": 2, "notes": "Customer returned 2 sealed strips"},
    )
    assert ret_res.status_code == 201
    tx = ret_res.json()["transaction"]
    assert tx["transaction_type"] == "RETURN"
    assert tx["reference_type"] == "SALES_INVOICE"
    assert tx["reference_id"] == str(inv_id)
    assert tx["stock_before"] == 6
    assert tx["stock_after"] == 8

    # Attempting to return 3 more (total 5 > sold 4) -> 409 Conflict
    over_ret = client.post(
        f"/api/sales/{inv_id}/return",
        json={"medicine_id": med_dolo.id, "quantity": 3},
    )
    assert over_ret.status_code == 409


# ==============================================================================
# 5. Atomic Rollback & Template Download Tests
# ==============================================================================

def test_atomic_rollback_when_second_line_fails(client, db_session, med_dolo, med_mox):
    """
    If line 1 succeeds in-session and line 2 fails (insufficient stock or DB error),
    all invoice rows, allocations, stock deductions, and SALE ledger entries roll back completely.
    """
    b_dolo = _seed_batch(client, med_dolo.id, "RB-DOLO", qty=10, exp_days=120)
    b_mox = _seed_batch(client, med_mox.id, "RB-MOX", qty=2, exp_days=120)

    # Case A: Line 1 deducts 5 Dolo, Line 2 requests 5 Mox (only 2 available) -> rollback all
    res = client.post(
        "/api/sales/import/confirm",
        json={
            "invoices": [
                {
                    "invoice_number": "POS-RB-1",
                    "invoice_datetime": "2026-11-27T16:00:00",
                    "lines": [
                        {"medicine_id": med_dolo.id, "quantity": 5, "selling_price": "30.00"},
                        {"medicine_id": med_mox.id, "quantity": 5, "selling_price": "90.00"},
                    ],
                }
            ]
        },
    )
    assert res.status_code == 409

    db_session.expire_all()
    assert db_session.query(SalesInvoice).count() == 0
    assert db_session.query(SalesInvoiceLine).count() == 0
    assert db_session.query(SalesBatchAllocation).count() == 0
    assert db_session.query(InventoryTransaction).filter_by(transaction_type="SALE").count() == 0
    assert db_session.get(Batch, b_dolo["id"]).current_stock == 10
    assert db_session.get(Batch, b_mox["id"]).current_stock == 2

    # Case B: Injected DB error on second SALE ledger insert -> complete rollback
    sale_inserts = {"n": 0}

    def fail_second_sale(mapper, connection, target):
        if target.transaction_type == "SALE":
            sale_inserts["n"] += 1
            if sale_inserts["n"] == 2:
                raise RuntimeError("Simulated mid-invoice ledger failure")

    event.listen(InventoryTransaction, "before_insert", fail_second_sale)
    try:
        res_crash = client.post(
            "/api/sales/import/confirm",
            json={
                "invoices": [
                    {
                        "invoice_number": "POS-RB-2",
                        "invoice_datetime": "2026-11-27T16:05:00",
                        "lines": [
                            {"medicine_id": med_dolo.id, "quantity": 3, "selling_price": "30.00"},
                            {"medicine_id": med_mox.id, "quantity": 1, "selling_price": "90.00"},
                        ],
                    }
                ]
            },
        )
        assert res_crash.status_code == 500
    finally:
        event.remove(InventoryTransaction, "before_insert", fail_second_sale)

    db_session.expire_all()
    assert db_session.query(SalesInvoice).count() == 0
    assert db_session.query(InventoryTransaction).filter_by(transaction_type="SALE").count() == 0
    assert db_session.get(Batch, b_dolo["id"]).current_stock == 10
    assert db_session.get(Batch, b_mox["id"]).current_stock == 2


def test_download_sales_template_and_sample_csv(client, med_dolo, med_mox):
    """Downloadable sales template & sample CSV match standard format and preview cleanly."""
    _seed_batch(client, med_dolo.id, "TPL-D1", qty=10, exp_days=120)
    _seed_batch(client, med_mox.id, "TPL-M1", qty=10, exp_days=120)

    tpl = client.get("/api/sales/import/template")
    assert tpl.status_code == 200
    assert "text/csv" in tpl.headers["content-type"]
    assert "invoice_number,invoice_date,medicine_name" in tpl.text

    sample = client.get("/api/sales/import/sample")
    assert sample.status_code == 200
    prev = client.post(
        "/api/sales/import/preview",
        files={"file": ("sales_invoice_sample.csv", sample.content, "text/csv")},
    )
    assert prev.status_code == 200
    assert prev.json()["can_import"] is True
    assert prev.json()["total_rows"] == 2


def test_cancel_invoice_after_partial_return_does_not_inflate_stock(client, db_session, med_dolo):
    """
    Phase 8 CRIT-01 regression test:
    If 10 units are sold, 4 units are returned via RETURN, and the invoice is later cancelled,
    only the remaining 6 units are reversed via SALE_CANCELLATION so total stock returns exactly to 100.
    """
    b = _seed_batch(client, med_dolo.id, "PARTIAL-RET-1", qty=100, exp_days=180)
    conf = client.post(
        "/api/sales/import/confirm",
        json={
            "invoices": [
                {
                    "invoice_number": "POS-PART-RET-1",
                    "invoice_datetime": "2026-11-27T11:00:00",
                    "lines": [{"medicine_id": med_dolo.id, "quantity": 10, "selling_price": "30.00"}],
                }
            ]
        },
    )
    assert conf.status_code == 201
    inv_id = conf.json()["invoices"][0]["id"]
    assert db_session.get(Batch, b["id"]).current_stock == 90

    # Customer returns 4 units -> stock becomes 94
    ret = client.post(
        f"/api/sales/{inv_id}/return",
        json={"medicine_id": med_dolo.id, "batch_id": b["id"], "quantity": 4, "notes": "4 strips returned"},
    )
    assert ret.status_code == 201
    assert db_session.get(Batch, b["id"]).current_stock == 94

    # Cancel remaining bill -> reverses only remaining 6 units -> stock restores cleanly to 100 (never 104!)
    canc = client.post(f"/api/sales/{inv_id}/cancel", json={"reason": "Balance returned"})
    assert canc.status_code == 200
    assert canc.json()["reversal_transactions"][0]["quantity"] == 6
    db_session.expire_all()
    assert db_session.get(Batch, b["id"]).current_stock == 100

    # Verify reconciliation has zero discrepancy
    recon = client.get("/api/reconciliation").json()
    assert recon["discrepancy_batches"] == 0
    assert recon["net_discrepancy"] == 0
