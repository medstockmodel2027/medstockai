from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.models.batch import Batch
from app.models.inventory_transaction import InventoryTransaction, TransactionType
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
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(db_session):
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


def _add_med(db, name: str, brand: str | None = None, reorder_level: int = 10, category: str = "Analgesics") -> Medicine:
    med = Medicine(
        medicine_name=name,
        brand_name=brand,
        category=category,
        unit="strip",
        reorder_level=reorder_level,
    )
    db.add(med)
    db.commit()
    db.refresh(med)
    return med


def _add_batch(
    db,
    med: Medicine,
    batch_number: str,
    stock: int,
    exp_days: int,
    purchase_price: str = "20.00",
    mrp: str = "35.00",
    received_days_ago: int = 10,
) -> Batch:
    today = date.today()
    b = Batch(
        medicine_id=med.id,
        batch_number=batch_number,
        expiry_date=today + timedelta(days=exp_days),
        received_date=today - timedelta(days=received_days_ago),
        quantity_received=stock,
        current_stock=stock,
        purchase_price=Decimal(purchase_price),
        mrp=Decimal(mrp),
    )
    db.add(b)
    db.commit()
    db.refresh(b)
    return b


def _add_tx(
    db,
    med: Medicine,
    batch: Batch,
    tx_type: TransactionType,
    qty: int,
    stock_before: int,
    stock_after: int,
    days_ago: int = 0,
    ref_type: str | None = None,
) -> InventoryTransaction:
    ts = datetime.now(timezone.utc) - timedelta(days=days_ago)
    tx = InventoryTransaction(
        medicine_id=med.id,
        batch_id=batch.id,
        transaction_type=tx_type.value,
        quantity=qty,
        stock_before=stock_before,
        stock_after=stock_after,
        reference_type=ref_type,
        created_at=ts,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)
    return tx


# ==============================================================================
# 1. Empty Inventory & Read-Only Guarantees
# ==============================================================================

def test_empty_inventory_returns_zero_risks(client):
    """Empty database returns 0 active risks, 0 exposure, and valid summary schema."""
    res_list = client.get("/api/risks")
    assert res_list.status_code == 200
    data = res_list.json()
    assert data["total"] == 0
    assert data["items"] == []
    assert data["insufficient_data_items"] == []

    res_sum = client.get("/api/risks/summary")
    assert res_sum.status_code == 200
    summary = res_sum.json()
    assert summary["total_active_risks"] == 0
    assert summary["critical_and_high_count"] == 0
    assert summary["total_financial_exposure"] == "0.00"
    assert summary["expiry_exposure_amount"] == "0.00"


# ==============================================================================
# 2. Expiry Risk Windows, Valuation, & Duplicate Prevention
# ==============================================================================

def test_expiry_risk_windows_scoring_and_duplicate_prevention(client, db_session):
    """
    Verify already expired (<0d), <=30d, <=60d, <=90d, >90d exclusion, zero-stock exclusion,
    and that a batch expiring in 15 days emits ONLY ONE risk (no 30/60/90 duplicates).
    """
    med = _add_med(db_session, "Paracetamol 650mg", "Dolo 650", reorder_level=0)
    b_exp = _add_batch(db_session, med, "EXP-PAST", stock=10, exp_days=-3, purchase_price="50.00")
    b_30 = _add_batch(db_session, med, "EXP-15D", stock=20, exp_days=15, purchase_price="40.00")
    b_60 = _add_batch(db_session, med, "EXP-45D", stock=10, exp_days=45, purchase_price="30.00")
    b_90 = _add_batch(db_session, med, "EXP-75D", stock=10, exp_days=75, purchase_price="20.00")
    _add_batch(db_session, med, "SAFE-120D", stock=50, exp_days=120, purchase_price="20.00")
    _add_batch(db_session, med, "EMPTY-EXP", stock=0, exp_days=-10, purchase_price="20.00")

    res = client.get("/api/risks?category=EXPIRY")
    assert res.status_code == 200
    items = res.json()["items"]
    assert len(items) == 4  # Exactly 1 risk per positive-stock <=90d batch

    by_batch = {i["batch_number"]: i for i in items}
    assert set(by_batch.keys()) == {"EXP-PAST", "EXP-15D", "EXP-45D", "EXP-75D"}

    assert by_batch["EXP-PAST"]["severity"] == "CRITICAL"
    assert by_batch["EXP-PAST"]["risk_score"] >= 90
    assert by_batch["EXP-PAST"]["estimated_financial_impact"] == "500.00"
    assert by_batch["EXP-PAST"]["metadata"]["expiry_window"] == "expired"

    assert by_batch["EXP-15D"]["severity"] == "HIGH"
    assert by_batch["EXP-15D"]["risk_score"] == 72
    assert by_batch["EXP-15D"]["estimated_financial_impact"] == "800.00"
    assert by_batch["EXP-15D"]["metadata"]["expiry_window"] == "within_30_days"

    assert by_batch["EXP-45D"]["severity"] == "MEDIUM"
    assert by_batch["EXP-45D"]["estimated_financial_impact"] == "300.00"

    assert by_batch["EXP-75D"]["severity"] == "LOW"
    assert by_batch["EXP-75D"]["estimated_financial_impact"] == "200.00"

    # Verify summary expiry exposure equals 500 + 800 + 300 + 200 = 1800.00
    summary = client.get("/api/risks/summary").json()
    assert summary["expiry_count"] == 4
    assert summary["expiry_exposure_amount"] == "1800.00"

    # Lookup by risk_id works and 404 on unknown risk_id
    r_id = by_batch["EXP-PAST"]["risk_id"]
    assert client.get(f"/api/risks/{r_id}").status_code == 200
    assert client.get("/api/risks/UNKNOWN-RISK-999").status_code == 404


# ==============================================================================
# 3. Low Stock Detection
# ==============================================================================

def test_low_stock_detection_excludes_expired_units(client, db_session):
    """Low stock checks usable non-expired stock < reorder_level."""
    med_zero = _add_med(db_session, "Med Zero", reorder_level=20)
    # 50 expired units do NOT count as usable stock -> available_stock = 0 -> CRITICAL
    _add_batch(db_session, med_zero, "EXPIRED-ONLY", stock=50, exp_days=-1)

    med_partial = _add_med(db_session, "Med Partial", reorder_level=20)
    _add_batch(db_session, med_partial, "PARTIAL-OK", stock=5, exp_days=120, purchase_price="10.00")

    med_healthy = _add_med(db_session, "Med Healthy", reorder_level=20)
    _add_batch(db_session, med_healthy, "HEALTHY-OK", stock=20, exp_days=120)

    res = client.get("/api/risks?category=LOW_STOCK").json()
    assert res["total"] == 2
    by_med = {i["medicine_name"]: i for i in res["items"]}

    assert by_med["Med Zero"]["severity"] == "CRITICAL"
    assert by_med["Med Zero"]["risk_score"] == 90
    assert by_med["Med Zero"]["current_quantity"] == 0

    assert by_med["Med Partial"]["severity"] == "HIGH"  # shortfall 15/20 = 0.75 -> 40 + 33 = 73
    assert by_med["Med Partial"]["risk_score"] == 73
    assert by_med["Med Partial"]["estimated_financial_impact"] == "150.00"
    assert "Med Healthy" not in by_med


# ==============================================================================
# 4. Stockout Risk & Insufficient Sales History
# ==============================================================================

def test_stockout_risk_velocity_and_insufficient_sales_history(client, db_session):
    """
    - Medicine with < 2 SALE transactions in lookback window is NOT predicted and appears in insufficient_data_items.
    - Medicine with >= 2 SALE transactions and rapid depletion triggers STOCKOUT risk.
    """
    med_sparse = _add_med(db_session, "Sparse History Med", reorder_level=5)
    b_sparse = _add_batch(db_session, med_sparse, "SPR-1", stock=15, exp_days=180)
    _add_tx(db_session, med_sparse, b_sparse, TransactionType.SALE, 2, 17, 15, days_ago=3)

    med_fast = _add_med(db_session, "Fast Mover Med", reorder_level=5)
    b_fast = _add_batch(db_session, med_fast, "FST-1", stock=10, exp_days=180, mrp="50.00")
    # 2 sales over 7-day span = 35 units sold -> velocity = 5.0/day -> 10/5 = 2.0 days left -> CRITICAL
    _add_tx(db_session, med_fast, b_fast, TransactionType.SALE, 20, 45, 25, days_ago=6)
    _add_tx(db_session, med_fast, b_fast, TransactionType.SALE, 15, 25, 10, days_ago=1)

    res = client.get("/api/risks?category=STOCKOUT").json()
    assert res["total"] == 1
    stockout_item = res["items"][0]
    assert stockout_item["medicine_name"] == "Fast Mover Med"
    assert stockout_item["severity"] == "CRITICAL"
    assert stockout_item["risk_score"] == 90
    assert stockout_item["metadata"]["days_of_supply"] == 2.0
    assert stockout_item["estimated_financial_impact"] is not None

    insufficient_names = [i["medicine_name"] for i in res["insufficient_data_items"]]
    assert "Sparse History Med" in insufficient_names
    assert "Fast Mover Med" not in insufficient_names


# ==============================================================================
# 5. Dead Stock Detection (30 / 60 / 90 day tiers)
# ==============================================================================

def test_dead_stock_detection_respects_purchase_and_sale_history(client, db_session):
    """
    - Freshly purchased medicine (5d ago, 0 sales) is NOT flagged as dead stock.
    - Medicine with 0 sales for 100d since purchase -> DEAD_STOCK (HIGH/CRITICAL).
    - Medicine with last sale 45d ago -> DEAD_STOCK (LOW), excluded when dead_stock_days=60.
    """
    med_fresh = _add_med(db_session, "Fresh Stock Med", reorder_level=5)
    b_fresh = _add_batch(db_session, med_fresh, "FR-1", stock=30, exp_days=200, received_days_ago=5)
    _add_tx(db_session, med_fresh, b_fresh, TransactionType.PURCHASE, 30, 0, 30, days_ago=5)

    med_dead_90 = _add_med(db_session, "Old Dead 90d Med", reorder_level=5)
    b_90 = _add_batch(db_session, med_dead_90, "DD-90", stock=100, exp_days=200, purchase_price="60.00", received_days_ago=100)
    _add_tx(db_session, med_dead_90, b_90, TransactionType.PURCHASE, 100, 0, 100, days_ago=100)

    med_dead_45 = _add_med(db_session, "Slow 45d Med", reorder_level=5)
    b_45 = _add_batch(db_session, med_dead_45, "DD-45", stock=20, exp_days=200, purchase_price="25.00", received_days_ago=60)
    _add_tx(db_session, med_dead_45, b_45, TransactionType.SALE, 5, 25, 20, days_ago=45)

    res_30 = client.get("/api/risks?category=DEAD_STOCK&dead_stock_days=30").json()
    assert res_30["total"] == 2
    by_name = {i["medicine_name"]: i for i in res_30["items"]}
    assert "Fresh Stock Med" not in by_name
    assert by_name["Old Dead 90d Med"]["severity"] == "CRITICAL"  # 75 + 10 (>= ₹5000) = 85
    assert by_name["Old Dead 90d Med"]["estimated_financial_impact"] == "6000.00"
    assert by_name["Slow 45d Med"]["severity"] == "LOW"

    # Filter with dead_stock_days=60 excludes the 45-day item
    res_60 = client.get("/api/risks?category=DEAD_STOCK&dead_stock_days=60").json()
    assert res_60["total"] == 1
    assert res_60["items"][0]["medicine_name"] == "Old Dead 90d Med"


# ==============================================================================
# 6. Abnormal Inventory Movement & Neutral Audit Language
# ==============================================================================

def test_abnormal_movement_detects_repeated_and_large_adjustments_without_fraud_labels(
    client, db_session
):
    """
    Detect repeated manual adjustments and large stock reductions while excluding
    compensating SALE_CANCELLATION reversals and never claiming theft/fraud.
    """
    med_abn = _add_med(db_session, "Audit Target Med", reorder_level=5)
    b_abn = _add_batch(db_session, med_abn, "ABN-1", stock=40, exp_days=200, purchase_price="30.00")
    _add_tx(db_session, med_abn, b_abn, TransactionType.ADJUSTMENT, -25, 100, 75, days_ago=4)
    _add_tx(db_session, med_abn, b_abn, TransactionType.ADJUSTMENT, 5, 75, 80, days_ago=3)
    _add_tx(db_session, med_abn, b_abn, TransactionType.ADJUSTMENT, -10, 80, 70, days_ago=1)

    med_cancel_only = _add_med(db_session, "Normal Cancel Med", reorder_level=5)
    b_canc = _add_batch(db_session, med_cancel_only, "CNC-1", stock=50, exp_days=200)
    # 3 SALE_CANCELLATION adjustments must NOT trigger abnormal movement
    for d in [3, 2, 1]:
        _add_tx(
            db_session,
            med_cancel_only,
            b_canc,
            TransactionType.ADJUSTMENT,
            25,
            25,
            50,
            days_ago=d,
            ref_type="SALE_CANCELLATION",
        )

    res = client.get("/api/risks?category=ABNORMAL_MOVEMENT").json()
    assert res["total"] == 1
    item = res["items"][0]
    assert item["medicine_name"] == "Audit Target Med"
    assert item["severity"] == "CRITICAL"
    assert "theft" not in item["explanation"].lower()
    assert "fraud" not in item["explanation"].lower()
    assert "audit physical" in item["recommended_action"].lower()

    # Verify read-only: stock and tx count untouched
    db_session.expire_all()
    assert db_session.get(Batch, b_abn.id).current_stock == 40
    assert db_session.query(InventoryTransaction).count() == 6


# ==============================================================================
# 7. Filters & Date Range Validation
# ==============================================================================

def test_risk_filtering_by_severity_medicine_and_date_range(client, db_session):
    """Verify medicine_id, severity, and date range filters on /api/risks and /api/risks/summary."""
    med1 = _add_med(db_session, "Filter Med 1", reorder_level=10)
    _add_batch(db_session, med1, "FM-1", stock=5, exp_days=-2)  # CRITICAL expiry + HIGH low stock

    med2 = _add_med(db_session, "Filter Med 2", reorder_level=10)
    _add_batch(db_session, med2, "FM-2", stock=20, exp_days=75)  # LOW expiry only

    res_crit = client.get("/api/risks?severity=CRITICAL").json()
    assert all(r["severity"] == "CRITICAL" for r in res_crit["items"])
    assert len(res_crit["items"]) >= 1

    res_med2 = client.get(f"/api/risks?medicine_id={med2.id}").json()
    assert res_med2["total"] == 1
    assert res_med2["items"][0]["medicine_id"] == med2.id

    today_str = date.today().isoformat()
    tomorrow_str = (date.today() + timedelta(days=1)).isoformat()
    assert client.get(f"/api/risks?start_date={tomorrow_str}&end_date={today_str}").status_code == 422
