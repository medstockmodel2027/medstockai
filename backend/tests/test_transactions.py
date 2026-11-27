from datetime import date, datetime, timedelta
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.models.batch import Batch
from app.models.inventory_transaction import InventoryTransaction
from app.models.medicine import Medicine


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
def sample_medicine(db_session) -> Medicine:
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
def second_medicine(db_session) -> Medicine:
    med = Medicine(
        medicine_name="Azithromycin 500mg",
        brand_name="Azee 500",
        generic_name="Azithromycin",
        category="Antibiotics",
        unit="strip",
        reorder_level=10,
    )
    db_session.add(med)
    db_session.commit()
    db_session.refresh(med)
    return med


def _create_batch_via_api(client, medicine_id: int, batch_number: str = "B-100", qty: int = 50, exp_days: int = 180):
    res = client.post(
        "/api/batches",
        json={
            "medicine_id": medicine_id,
            "batch_number": batch_number,
            "expiry_date": (date.today() + timedelta(days=exp_days)).isoformat(),
            "quantity_received": qty,
            "purchase_price": "20.00",
            "mrp": "30.00",
            "supplier_name": "MedSupply Co",
        },
    )
    assert res.status_code == 201
    return res.json()


# ==============================================================================
# 1. Batch Creation Integration & Opening Stock Ledger Tests
# ==============================================================================

def test_batch_creation_records_opening_stock_once(client, sample_medicine):
    """Creating a batch with quantity_received > 0 creates exactly one opening PURCHASE ledger entry."""
    batch = _create_batch_via_api(client, sample_medicine.id, "OPEN-001", qty=40)

    tx_list = client.get(f"/api/transactions?batch_id={batch['id']}").json()
    assert tx_list["total"] == 1
    opening = tx_list["items"][0]
    assert opening["medicine_id"] == sample_medicine.id
    assert opening["batch_id"] == batch["id"]
    assert opening["transaction_type"] == "PURCHASE"
    assert opening["quantity"] == 40
    assert opening["stock_delta"] == 40
    assert opening["stock_before"] == 0
    assert opening["stock_after"] == 40
    assert opening["reference_type"] == "BATCH_OPENING"
    assert opening["reference_id"] == str(batch["id"])
    assert opening["idempotency_key"] == f"batch-opening-{batch['id']}"

    # Re-submitting the opening idempotency key via /api/transactions must be rejected
    dup_res = client.post(
        "/api/transactions",
        json={
            "medicine_id": sample_medicine.id,
            "batch_id": batch["id"],
            "transaction_type": "PURCHASE",
            "quantity": 40,
            "idempotency_key": f"batch-opening-{batch['id']}",
        },
    )
    assert dup_res.status_code == 409
    assert client.get(f"/api/batches/{batch['id']}").json()["current_stock"] == 40


def test_zero_quantity_batch_creates_no_opening_ledger_row(client, sample_medicine):
    """Creating a zero-stock batch emits no 0-quantity ledger entry; first PURCHASE starts from 0."""
    batch = _create_batch_via_api(client, sample_medicine.id, "OPEN-ZERO", qty=0)

    tx_list = client.get(f"/api/transactions?batch_id={batch['id']}").json()
    assert tx_list["total"] == 0

    purchase = client.post(
        "/api/transactions",
        json={
            "batch_id": batch["id"],
            "transaction_type": "PURCHASE",
            "quantity": 15,
            "reference_type": "PURCHASE_BILL",
            "reference_id": "PB-101",
        },
    )
    assert purchase.status_code == 201
    data = purchase.json()
    assert data["stock_before"] == 0
    assert data["stock_after"] == 15


# ==============================================================================
# 2. Core Transaction Types (PURCHASE, SALE, ADJUSTMENT, RETURN, EXPIRY)
# ==============================================================================

def test_purchase_sale_return_expiry_and_signed_adjustments(client, sample_medicine):
    """Verify stock arithmetic and ledger entries across all 5 transaction types."""
    batch = _create_batch_via_api(client, sample_medicine.id, "FLOW-01", qty=50)
    batch_id = batch["id"]

    # 1. PURCHASE (+25 -> 75)
    r_purchase = client.post(
        "/api/transactions",
        json={
            "medicine_id": sample_medicine.id,
            "batch_id": batch_id,
            "transaction_type": "PURCHASE",
            "quantity": 25,
            "reference_type": "PURCHASE_BILL",
            "reference_id": "BILL-2001",
            "notes": "Restock shipment",
        },
    )
    assert r_purchase.status_code == 201
    p_data = r_purchase.json()
    assert p_data["stock_before"] == 50
    assert p_data["stock_after"] == 75
    assert p_data["stock_delta"] == 25

    # 2. SALE (-20 -> 55)
    r_sale = client.post(
        "/api/transactions",
        json={
            "batch_id": batch_id,
            "transaction_type": "SALE",
            "quantity": 20,
            "reference_type": "POS_INVOICE",
            "reference_id": "INV-9001",
        },
    )
    assert r_sale.status_code == 201
    s_data = r_sale.json()
    assert s_data["medicine_id"] == sample_medicine.id
    assert s_data["stock_before"] == 75
    assert s_data["stock_after"] == 55
    assert s_data["stock_delta"] == -20

    # 3. RETURN (+5 -> 60)
    r_return = client.post(
        "/api/transactions",
        json={
            "batch_id": batch_id,
            "transaction_type": "RETURN",
            "quantity": 5,
            "reference_type": "CUSTOMER_RETURN",
            "reference_id": "RET-31",
            "notes": "Unopened strip returned by customer",
        },
    )
    assert r_return.status_code == 201
    ret_data = r_return.json()
    assert ret_data["stock_before"] == 55
    assert ret_data["stock_after"] == 60
    assert ret_data["stock_delta"] == 5

    # 4. POSITIVE ADJUSTMENT (+4 -> 64)
    r_adj_pos = client.post(
        "/api/transactions",
        json={
            "batch_id": batch_id,
            "transaction_type": "ADJUSTMENT",
            "quantity": 4,
            "reference_type": "AUDIT",
            "reference_id": "AUD-01",
            "notes": "Found extra strips on top shelf",
        },
    )
    assert r_adj_pos.status_code == 201
    assert r_adj_pos.json()["stock_before"] == 60
    assert r_adj_pos.json()["stock_after"] == 64
    assert r_adj_pos.json()["stock_delta"] == 4

    # 5. NEGATIVE ADJUSTMENT (-14 -> 50)
    r_adj_neg = client.post(
        "/api/transactions",
        json={
            "batch_id": batch_id,
            "transaction_type": "ADJUSTMENT",
            "quantity": -14,
            "reference_type": "AUDIT",
            "reference_id": "AUD-02",
            "notes": "Damaged blister packs removed",
        },
    )
    assert r_adj_neg.status_code == 201
    assert r_adj_neg.json()["stock_before"] == 64
    assert r_adj_neg.json()["stock_after"] == 50
    assert r_adj_neg.json()["stock_delta"] == -14

    # 6. EXPIRY (-10 -> 40)
    r_exp = client.post(
        "/api/transactions",
        json={
            "batch_id": batch_id,
            "transaction_type": "EXPIRY",
            "quantity": 10,
            "reference_type": "EXPIRY_WRITEOFF",
            "reference_id": "EXP-2026-11",
        },
    )
    assert r_exp.status_code == 201
    assert r_exp.json()["stock_before"] == 50
    assert r_exp.json()["stock_after"] == 40
    assert r_exp.json()["stock_delta"] == -10

    # Verify batch stock reflects final total
    batch_res = client.get(f"/api/batches/{batch_id}").json()
    assert batch_res["current_stock"] == 40


# ==============================================================================
# 3. Validation, Insufficient Stock, Mismatches, and Idempotency Tests
# ==============================================================================

def test_insufficient_stock_rejected_for_sale_expiry_and_negative_adjustment(client, sample_medicine):
    """Any deduction exceeding current_stock must fail with 409 and leave stock/ledger untouched."""
    batch = _create_batch_via_api(client, sample_medicine.id, "LOW-01", qty=10)
    batch_id = batch["id"]

    for tx_type, qty in [("SALE", 11), ("EXPIRY", 15), ("ADJUSTMENT", -11)]:
        res = client.post(
            "/api/transactions",
            json={
                "batch_id": batch_id,
                "transaction_type": tx_type,
                "quantity": qty,
            },
        )
        assert res.status_code == 409, f"Expected 409 for {tx_type} qty={qty}, got {res.status_code}"
        assert "Insufficient stock" in res.json()["detail"]

    # Stock and ledger count remain unchanged (only opening tx exists)
    assert client.get(f"/api/batches/{batch_id}").json()["current_stock"] == 10
    assert client.get(f"/api/transactions?batch_id={batch_id}").json()["total"] == 1


def test_invalid_quantities_nonexistent_batch_and_mismatched_medicine(client, sample_medicine, second_medicine):
    """Reject 0 quantities, negative non-adjustment quantities, missing batch, and medicine mismatch."""
    batch = _create_batch_via_api(client, sample_medicine.id, "VAL-01", qty=25)

    # Zero quantity -> 422
    for tx_type in ["PURCHASE", "SALE", "ADJUSTMENT", "RETURN", "EXPIRY"]:
        res_zero = client.post(
            "/api/transactions",
            json={"batch_id": batch["id"], "transaction_type": tx_type, "quantity": 0},
        )
        assert res_zero.status_code == 422

    # Negative quantity on non-ADJUSTMENT -> 422
    for tx_type in ["PURCHASE", "SALE", "RETURN", "EXPIRY"]:
        res_neg = client.post(
            "/api/transactions",
            json={"batch_id": batch["id"], "transaction_type": tx_type, "quantity": -5},
        )
        assert res_neg.status_code == 422

    # Blank idempotency key -> 422
    res_blank_idem = client.post(
        "/api/transactions",
        json={
            "batch_id": batch["id"],
            "transaction_type": "SALE",
            "quantity": 1,
            "idempotency_key": "   ",
        },
    )
    assert res_blank_idem.status_code == 422

    # Nonexistent batch -> 404
    res_missing = client.post(
        "/api/transactions",
        json={"batch_id": 999999, "transaction_type": "SALE", "quantity": 1},
    )
    assert res_missing.status_code == 404
    assert "does not exist" in res_missing.json()["detail"]

    # Mismatched medicine_id vs batch.medicine_id -> 422
    res_mismatch = client.post(
        "/api/transactions",
        json={
            "medicine_id": second_medicine.id,
            "batch_id": batch["id"],
            "transaction_type": "SALE",
            "quantity": 2,
        },
    )
    assert res_mismatch.status_code == 422
    assert "does not match batch" in res_mismatch.json()["detail"]

    # Stock remains unchanged
    assert client.get(f"/api/batches/{batch['id']}").json()["current_stock"] == 25


def test_duplicate_idempotency_key_rejected_via_body_and_header(client, sample_medicine):
    """Duplicate submissions sharing an idempotency_key are rejected with 409 without double-deduction."""
    batch = _create_batch_via_api(client, sample_medicine.id, "IDEM-01", qty=30)

    # First submission with body idempotency_key
    res1 = client.post(
        "/api/transactions",
        json={
            "batch_id": batch["id"],
            "transaction_type": "SALE",
            "quantity": 5,
            "idempotency_key": "pos-inv-1001",
        },
    )
    assert res1.status_code == 201
    assert res1.json()["stock_after"] == 25

    # Duplicate submission with same body idempotency_key -> 409
    res2 = client.post(
        "/api/transactions",
        json={
            "batch_id": batch["id"],
            "transaction_type": "SALE",
            "quantity": 5,
            "idempotency_key": "pos-inv-1001",
        },
    )
    assert res2.status_code == 409
    assert "Duplicate submission rejected" in res2.json()["detail"]

    # Duplicate submission via Idempotency-Key header -> 409
    res3 = client.post(
        "/api/transactions",
        headers={"Idempotency-Key": "pos-inv-1001"},
        json={
            "batch_id": batch["id"],
            "transaction_type": "SALE",
            "quantity": 5,
        },
    )
    assert res3.status_code == 409

    # New submission via Idempotency-Key header succeeds once
    res4 = client.post(
        "/api/transactions",
        headers={"Idempotency-Key": "pos-inv-1002"},
        json={
            "batch_id": batch["id"],
            "transaction_type": "SALE",
            "quantity": 3,
        },
    )
    assert res4.status_code == 201
    assert res4.json()["idempotency_key"] == "pos-inv-1002"
    assert res4.json()["stock_after"] == 22

    # Confirm final stock and total ledger count (1 opening + 2 sales = 3)
    assert client.get(f"/api/batches/{batch['id']}").json()["current_stock"] == 22
    assert client.get(f"/api/transactions?batch_id={batch['id']}").json()["total"] == 3


# ==============================================================================
# 4. Atomic Rollback & Append-Only Immutability Tests
# ==============================================================================

def test_transaction_rollback_on_ledger_insert_failure(client, db_session, sample_medicine):
    """
    If appending the InventoryTransaction row fails mid-transaction, the batch's
    current_stock update must roll back completely so batch stock and ledger never diverge.
    """
    batch = _create_batch_via_api(client, sample_medicine.id, "ROLLBACK-01", qty=50)
    batch_id = batch["id"]

    def fail_on_insert(mapper, connection, target):
        raise IntegrityError("INSERT INTO inventory_transactions ...", {}, Exception("forced failure"))

    event.listen(InventoryTransaction, "before_insert", fail_on_insert)
    try:
        res = client.post(
            "/api/transactions",
            json={
                "batch_id": batch_id,
                "transaction_type": "SALE",
                "quantity": 12,
            },
        )
        assert res.status_code in (409, 422, 500)
    finally:
        event.remove(InventoryTransaction, "before_insert", fail_on_insert)

    # Verify in a fresh DB session that current_stock stayed 50 and no SALE tx was persisted
    db_session.expire_all()
    persisted_batch = db_session.get(Batch, batch_id)
    assert persisted_batch.current_stock == 50
    tx_count = db_session.query(InventoryTransaction).filter_by(batch_id=batch_id).count()
    assert tx_count == 1  # Only the original BATCH_OPENING row


def test_batch_creation_rolls_back_if_opening_ledger_fails(client, db_session, sample_medicine):
    """If opening ledger insertion fails during POST /api/batches, the batch itself is rolled back."""
    def fail_on_opening(mapper, connection, target):
        raise RuntimeError("Simulated ledger write crash")

    event.listen(InventoryTransaction, "before_insert", fail_on_opening)
    try:
        res = client.post(
            "/api/batches",
            json={
                "medicine_id": sample_medicine.id,
                "batch_number": "ROLLBACK-BATCH",
                "expiry_date": (date.today() + timedelta(days=90)).isoformat(),
                "quantity_received": 25,
                "purchase_price": "10.00",
                "mrp": "15.00",
            },
        )
        assert res.status_code == 500
    finally:
        event.remove(InventoryTransaction, "before_insert", fail_on_opening)

    assert db_session.query(Batch).filter_by(batch_number="ROLLBACK-BATCH").first() is None
    assert db_session.query(InventoryTransaction).count() == 0


def test_append_only_ledger_blocks_edit_and_delete(client, db_session, sample_medicine):
    """Verify ledger entries cannot be edited or deleted via HTTP API or SQLAlchemy ORM."""
    batch = _create_batch_via_api(client, sample_medicine.id, "IMMUTABLE-01", qty=20)
    tx_id = client.get(f"/api/transactions?batch_id={batch['id']}").json()["items"][0]["id"]

    # HTTP PATCH / PUT / DELETE are not allowed
    assert client.patch(f"/api/transactions/{tx_id}", json={"notes": "tampered"}).status_code == 405
    assert client.put(f"/api/transactions/{tx_id}", json={"quantity": 999}).status_code == 405
    assert client.delete(f"/api/transactions/{tx_id}").status_code == 405

    # Direct batch PATCH cannot bypass the ledger either
    assert client.patch(f"/api/batches/{batch['id']}", json={"current_stock": 999}).status_code == 422

    # ORM-level update & delete are blocked
    tx_row = db_session.get(InventoryTransaction, tx_id)
    tx_row.notes = "Attempted mutation"
    with pytest.raises(ValueError, match="append-only"):
        db_session.commit()
    db_session.rollback()

    tx_row = db_session.get(InventoryTransaction, tx_id)
    db_session.delete(tx_row)
    with pytest.raises(ValueError, match="append-only"):
        db_session.commit()
    db_session.rollback()


# ==============================================================================
# 5. Retrieval, Filtering, Pagination, and Current Stock Endpoints
# ==============================================================================

def test_list_transactions_filtering_pagination_and_get_by_id(client, db_session, sample_medicine, second_medicine):
    """Test filtering by medicine, batch, type, date range, pagination, and GET /api/transactions/{id}."""
    b1 = _create_batch_via_api(client, sample_medicine.id, "FLT-1", qty=50)
    b2 = _create_batch_via_api(client, second_medicine.id, "FLT-2", qty=30)

    r_sale = client.post(
        "/api/transactions",
        json={"batch_id": b1["id"], "transaction_type": "SALE", "quantity": 10},
    )
    assert r_sale.status_code == 201
    sale_id = r_sale.json()["id"]

    r_ret = client.post(
        "/api/transactions",
        json={"batch_id": b2["id"], "transaction_type": "RETURN", "quantity": 5},
    )
    assert r_ret.status_code == 201

    # Retrieve by ID
    get_res = client.get(f"/api/transactions/{sale_id}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == sale_id
    assert get_res.json()["batch_number"] == "FLT-1"
    assert get_res.json()["medicine_name"] == sample_medicine.medicine_name

    # Missing ID -> 404
    assert client.get("/api/transactions/999999").status_code == 404

    # Filter by medicine_id
    res_med = client.get(f"/api/transactions?medicine_id={sample_medicine.id}")
    assert res_med.status_code == 200
    assert res_med.json()["total"] == 2  # opening + sale

    # Filter by batch_id
    res_batch = client.get(f"/api/transactions?batch_id={b2['id']}")
    assert res_batch.status_code == 200
    assert res_batch.json()["total"] == 2  # opening + return

    # Filter by transaction_type
    res_type = client.get("/api/transactions?transaction_type=SALE")
    assert res_type.status_code == 200
    assert res_type.json()["total"] == 1
    assert res_type.json()["items"][0]["id"] == sale_id

    # Pagination
    res_page = client.get("/api/transactions?skip=1&limit=2")
    assert res_page.status_code == 200
    assert res_page.json()["total"] == 4
    assert len(res_page.json()["items"]) == 2

    # Date range filter (create an older timestamped entry via DB setup? Actually all 4 are today)
    today_str = date.today().isoformat()
    tomorrow_str = (date.today() + timedelta(days=1)).isoformat()
    yesterday_str = (date.today() - timedelta(days=1)).isoformat()

    res_today = client.get(f"/api/transactions?start_date={today_str}&end_date={today_str}")
    assert res_today.status_code == 200
    assert res_today.json()["total"] == 4

    res_future = client.get(f"/api/transactions?start_date={tomorrow_str}")
    assert res_future.status_code == 200
    assert res_future.json()["total"] == 0

    res_past = client.get(f"/api/transactions?end_date={yesterday_str}")
    assert res_past.status_code == 200
    assert res_past.json()["total"] == 0

    # Invalid date range -> 422
    res_bad_range = client.get(f"/api/transactions?start_date={tomorrow_str}&end_date={today_str}")
    assert res_bad_range.status_code == 422


def test_view_current_stock_for_medicine_and_batch(client, sample_medicine):
    """Test GET /api/medicines/{id}/stock and GET /api/batches/{id}/stock aggregation."""
    b_active = _create_batch_via_api(client, sample_medicine.id, "STK-ACTIVE", qty=30, exp_days=120)
    b_expired = _create_batch_via_api(client, sample_medicine.id, "STK-EXPIRED", qty=12, exp_days=-5)

    # Deduct 15 from active batch (remaining = 15, below reorder_level=20)
    client.post(
        "/api/transactions",
        json={"batch_id": b_active["id"], "transaction_type": "SALE", "quantity": 15},
    )

    # Batch stock endpoint
    b_stock = client.get(f"/api/batches/{b_active['id']}/stock")
    assert b_stock.status_code == 200
    b_data = b_stock.json()
    assert b_data["batch_id"] == b_active["id"]
    assert b_data["current_stock"] == 15
    assert b_data["quantity_received"] == 30
    assert b_data["last_transaction_at"] is not None

    # Medicine stock endpoint aggregates active vs expired
    m_stock = client.get(f"/api/medicines/{sample_medicine.id}/stock")
    assert m_stock.status_code == 200
    m_data = m_stock.json()
    assert m_data["medicine_id"] == sample_medicine.id
    assert m_data["total_stock"] == 27
    assert m_data["available_stock"] == 15
    assert m_data["expired_stock"] == 12
    assert m_data["is_low_stock"] is True
    assert m_data["batch_count"] == 2
    assert [b["batch_number"] for b in m_data["batches"]] == ["STK-EXPIRED", "STK-ACTIVE"]

    # Missing medicine / batch -> 404
    assert client.get("/api/medicines/999999/stock").status_code == 404
    assert client.get("/api/batches/999999/stock").status_code == 404


def test_is_low_stock_matches_risk_engine_threshold_boundary_and_bulk_stocks(
    client, db_session
):
    """
    Phase 8 HIGH-01 & HIGH-02 regression tests:
    - is_low_stock is strictly `available_stock < reorder_level` (when active and reorder_level > 0),
      matching /api/risks?category=LOW_STOCK consistently.
    - GET /api/medicines/stocks returns bulk summaries identical to per-medicine endpoints.
    """
    from app.models.medicine import Medicine

    med_at_threshold = Medicine(
        medicine_name="At Threshold Med", unit="strip", reorder_level=10, is_active=True
    )
    med_zero_opt_out = Medicine(
        medicine_name="No Reorder Rule Med", unit="strip", reorder_level=0, is_active=True
    )
    med_below = Medicine(
        medicine_name="Below Threshold Med", unit="strip", reorder_level=10, is_active=True
    )
    db_session.add_all([med_at_threshold, med_zero_opt_out, med_below])
    db_session.commit()

    _create_batch_via_api(client, med_at_threshold.id, "EQ-10", qty=10, exp_days=120)
    _create_batch_via_api(client, med_below.id, "LOW-9", qty=9, exp_days=120)

    bulk = client.get("/api/medicines/stocks")
    assert bulk.status_code == 200
    by_id = {item["medicine_id"]: item for item in bulk.json()}

    assert by_id[med_at_threshold.id]["is_low_stock"] is False
    assert by_id[med_zero_opt_out.id]["is_low_stock"] is False
    assert by_id[med_below.id]["is_low_stock"] is True

    # Must match Risk Engine LOW_STOCK alerts 1:1
    risks = client.get("/api/risks?category=LOW_STOCK").json()
    risk_med_ids = {r["medicine_id"] for r in risks["items"]}
    assert risk_med_ids == {med_below.id}
    assert by_id[med_below.id] == client.get(f"/api/medicines/{med_below.id}/stock").json()
