from datetime import datetime, timedelta, timezone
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
from app.models.purchase import ImportStatus, PurchaseInvoice, PurchaseInvoiceLine


SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db_session():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def client(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _add_med(
    db,
    name: str,
    *,
    reorder_level: int = 10,
    max_stock_level: int | None = None,
    pack_size: int = 1,
    lead_time_days: int | None = None,
    preferred_supplier: str | None = None,
    is_active: bool = True,
) -> Medicine:
    med = Medicine(
        medicine_name=name,
        unit="strip",
        reorder_level=reorder_level,
        max_stock_level=max_stock_level,
        pack_size=pack_size,
        supplier_lead_time_days=lead_time_days,
        preferred_supplier=preferred_supplier,
        is_active=is_active,
    )
    db.add(med)
    db.commit()
    db.refresh(med)
    return med


def _add_batch(
    db,
    med: Medicine,
    batch_no: str,
    *,
    stock: int,
    exp_days: int,
    received_days_ago: int = 35,
    purchase_price: str | None = "25.00",
    supplier_name: str | None = None,
) -> Batch:
    today = datetime.now(timezone.utc).date()
    batch = Batch(
        medicine_id=med.id,
        batch_number=batch_no,
        expiry_date=today + timedelta(days=exp_days),
        received_date=today - timedelta(days=received_days_ago),
        quantity_received=max(stock, 1),
        current_stock=stock,
        purchase_price=Decimal(purchase_price) if purchase_price is not None else Decimal("0.00"),
        mrp=Decimal("40.00"),
        supplier_name=supplier_name,
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return batch


def _seed_daily_sales(db, med: Medicine, batch: Batch, daily_qty: int, *, days: int = 30):
    now = datetime.now(timezone.utc)
    for d in range(days - 1, -1, -1):
        db.add(
            InventoryTransaction(
                medicine_id=med.id,
                batch_id=batch.id,
                transaction_type=TransactionType.SALE.value,
                quantity=daily_qty,
                stock_before=100,
                stock_after=100 - daily_qty,
                reference_type="MANUAL",
                created_at=now - timedelta(days=d),
            )
        )
    db.commit()


def test_reorder_point_safety_stock_and_planning_horizons(client, db_session):
    """Verify exact ROP = Lead-Time Demand + Safety Stock and scaling across 7/15/30d horizons."""
    med = _add_med(
        db_session,
        "Paracetamol Plan",
        reorder_level=15,
        lead_time_days=4,
        preferred_supplier="Apex Pharma",
    )
    batch = _add_batch(db_session, med, "P-1", stock=15, exp_days=180, purchase_price="20.00")
    _seed_daily_sales(db_session, med, batch, daily_qty=5, days=30)

    # lead_time_demand = 5 * 4 = 20, safety_stock = 5 * 3 = 15, ROP = 35.0
    # usable stock = 15 <= lead_time_demand (20) -> URGENT
    r7 = client.get(f"/api/purchase-recommendations/{med.id}?planning_horizon_days=7&safety_stock_days=3").json()
    r15 = client.get(f"/api/purchase-recommendations/{med.id}?planning_horizon_days=15&safety_stock_days=3").json()
    r30 = client.get(f"/api/purchase-recommendations/{med.id}?planning_horizon_days=30&safety_stock_days=3").json()

    assert r15["supplier_lead_time_days"] == 4
    assert r15["lead_time_is_default"] is False
    assert r15["lead_time_demand"] == pytest.approx(20.0, abs=0.5)
    assert r15["safety_stock"] == pytest.approx(15.0, abs=0.5)
    assert r15["reorder_point"] == pytest.approx(35.0, abs=0.5)
    assert r15["urgency"] == "URGENT"

    # 7d target=50, deficit=35; 15d target=90, deficit=75; 30d target=165, deficit=150
    assert r7["suggested_purchase_quantity"] < r15["suggested_purchase_quantity"] < r30["suggested_purchase_quantity"]
    assert r15["suggested_purchase_quantity"] == 75
    assert Decimal(r15["estimated_purchase_cost"]) == Decimal("1500.00")

    # Medicine with sufficient stock never recommends negative quantity
    med_ok = _add_med(db_session, "Sufficient Med", reorder_level=10, lead_time_days=2)
    b_ok = _add_batch(db_session, med_ok, "OK-1", stock=120, exp_days=200)
    _seed_daily_sales(db_session, med_ok, b_ok, daily_qty=5, days=30)

    ok_res = client.get(f"/api/purchase-recommendations/{med_ok.id}?planning_horizon_days=15").json()
    assert ok_res["suggested_purchase_quantity"] == 0
    assert ok_res["raw_recommended_quantity"] == 0.0
    assert ok_res["urgency"] == "NO_PURCHASE_REQUIRED"


def test_expired_stock_excluded_and_near_expiry_adjusted(client, db_session):
    """Expired stock is excluded from supply and unconsumable near-expiry stock increases order."""
    med = _add_med(db_session, "Expiry Sensitive Med", reorder_level=10, lead_time_days=3)
    # 50 expired units (ignored!) + 30 near-expiry units expiring in 4 days (only ~10 usable at 2/day)
    _add_batch(db_session, med, "EXP-OLD", stock=50, exp_days=-10)
    b_near = _add_batch(db_session, med, "NEAR-1", stock=30, exp_days=4, purchase_price="10.00")
    _seed_daily_sales(db_session, med, b_near, daily_qty=2, days=30)

    res = client.get(
        f"/api/purchase-recommendations/{med.id}?planning_horizon_days=15&safety_stock_days=3&near_expiry_days=30"
    ).json()

    assert res["current_usable_stock"] == 30
    assert res["expired_stock"] == 50
    assert res["near_expiry_stock"] == 30
    assert res["likely_to_expire_units"] == 20
    assert res["effective_available_stock"] == 10
    assert "EXPIRED_STOCK_EXCLUDED" in res["missing_data_flags"]
    assert "NEAR_EXPIRY_STOCK" in res["missing_data_flags"]
    # 15d target = 30 + 6 = 36, effective = 10 -> suggested = 26
    assert res["suggested_purchase_quantity"] == 26


def test_incoming_pending_purchase_orders_reduce_recommendation(client, db_session):
    """Pending incoming PurchaseInvoices reduce or satisfy required reorder quantity."""
    med = _add_med(db_session, "Incoming PO Med", reorder_level=10, lead_time_days=3)
    b = _add_batch(db_session, med, "INC-1", stock=10, exp_days=180, purchase_price="15.00")
    _seed_daily_sales(db_session, med, b, daily_qty=4, days=30)

    # Without incoming PO: target 15d = 60 + 12 = 72, stock = 10 -> need 62
    before = client.get(f"/api/purchase-recommendations/{med.id}?planning_horizon_days=15").json()
    assert before["incoming_stock"] == 0
    assert before["suggested_purchase_quantity"] == 62

    # Add PENDING incoming PO of 65 units (60 + 5 free)
    today = datetime.now(timezone.utc).date()
    inv = PurchaseInvoice(
        supplier_name="MedLine Distributors",
        supplier_invoice_number="PO-PENDING-1",
        invoice_date=today,
        import_status=ImportStatus.PENDING.value,
        total_invoice_amount=Decimal("900.00"),
        idempotency_key="po-pending-test-1",
    )
    db_session.add(inv)
    db_session.flush()
    db_session.add(
        PurchaseInvoiceLine(
            purchase_invoice_id=inv.id,
            line_number=1,
            medicine_id=med.id,
            batch_number="INC-NEW",
            expiry_date=today + timedelta(days=365),
            quantity_purchased=60,
            free_quantity=5,
            purchase_price=Decimal("15.00"),
            mrp=Decimal("22.00"),
            line_amount=Decimal("900.00"),
        )
    )
    db_session.commit()

    after = client.get(f"/api/purchase-recommendations/{med.id}?planning_horizon_days=15").json()
    assert after["incoming_stock"] == 65
    assert after["effective_available_stock"] == 75
    assert after["suggested_purchase_quantity"] == 0
    assert after["urgency"] == "NO_PURCHASE_REQUIRED"


def test_overstock_and_dead_stock_suppress_recommendations(client, db_session):
    """Dead stock and overstock medicines are flagged and never recommended for purchase."""
    med_dead = _add_med(db_session, "Dead Stock Syrup", reorder_level=10)
    _add_batch(db_session, med_dead, "DEAD-1", stock=45, exp_days=180, received_days_ago=65)

    med_over = _add_med(db_session, "Overstock Tablet", reorder_level=10, max_stock_level=100, lead_time_days=3)
    b_over = _add_batch(db_session, med_over, "OVR-1", stock=220, exp_days=180, received_days_ago=35)
    _seed_daily_sales(db_session, med_over, b_over, daily_qty=3, days=30)

    dead_res = client.get(f"/api/purchase-recommendations/{med_dead.id}").json()
    assert dead_res["is_dead_stock"] is True
    assert dead_res["suggested_purchase_quantity"] == 0
    assert dead_res["urgency"] == "NO_PURCHASE_REQUIRED"

    over_res = client.get(f"/api/purchase-recommendations/{med_over.id}").json()
    assert over_res["is_overstock"] is True
    assert over_res["suggested_purchase_quantity"] == 0
    assert over_res["urgency"] == "NO_PURCHASE_REQUIRED"


def test_pack_size_rounding_and_max_stock_cap(client, db_session):
    """Suggested purchase quantities round up to valid pack_size multiples and respect max_stock_level."""
    med = _add_med(
        db_session,
        "Pack Rounded Antibiotic",
        reorder_level=10,
        max_stock_level=65,
        pack_size=10,
        lead_time_days=3,
    )
    b = _add_batch(db_session, med, "PK-1", stock=12, exp_days=180, purchase_price="50.00")
    _seed_daily_sales(db_session, med, b, daily_qty=5, days=30)

    # Uncapped 15d target = 75 + 15 = 90, capped by max_stock_level = 65 -> deficit = 53 -> rounded to pack 10 = 60
    res = client.get(f"/api/purchase-recommendations/{med.id}?planning_horizon_days=15&safety_stock_days=3").json()
    assert res["target_stock"] == 65.0
    assert res["raw_recommended_quantity"] == 53.0
    assert res["suggested_purchase_quantity"] == 60
    assert res["suggested_purchase_quantity"] % 10 == 0


def test_missing_lead_time_cost_and_insufficient_history_rules(client, db_session):
    """Missing lead time uses labeled default; missing price sets None; insufficient history requires manual rule."""
    # No sales history, recent batch (<30d so not dead stock), reorder_level = 0 -> REVIEW_DATA
    med_review = _add_med(db_session, "No History No Rule", reorder_level=0)
    _add_batch(db_session, med_review, "REV-1", stock=5, exp_days=180, received_days_ago=5, purchase_price="0.00")

    rev = client.get(
        f"/api/purchase-recommendations/{med_review.id}?default_lead_time_days=5"
    ).json()
    assert rev["urgency"] == "REVIEW_DATA"
    assert rev["suggested_purchase_quantity"] == 0
    assert rev["lead_time_is_default"] is True
    assert rev["supplier_lead_time_days"] == 5
    assert rev["cost_available"] is False
    assert rev["estimated_purchase_cost"] is None
    assert "MISSING_SUPPLIER_LEAD_TIME" in rev["missing_data_flags"]
    assert "MISSING_PURCHASE_COST" in rev["missing_data_flags"]
    assert "INSUFFICIENT_SALES_HISTORY" in rev["missing_data_flags"]

    # Manual reorder rule active when reorder_level > usable_stock despite insufficient history
    med_manual = _add_med(db_session, "Manual Threshold Med", reorder_level=25, max_stock_level=40)
    _add_batch(db_session, med_manual, "MAN-1", stock=5, exp_days=180, received_days_ago=3, purchase_price="12.00")

    man = client.get(f"/api/purchase-recommendations/{med_manual.id}").json()
    assert man["manual_rule_applied"] is True
    assert man["suggested_purchase_quantity"] == 35
    assert man["urgency"] == "PURCHASE_SOON"

    # Zero-demand medicine (trailing 10 days zero after earlier sales -> very low or zero demand)
    med_zero = _add_med(db_session, "Declined To Zero Med", reorder_level=5)
    b_zero = _add_batch(db_session, med_zero, "Z-1", stock=30, exp_days=180, received_days_ago=35)
    now = datetime.now(timezone.utc)
    for d in [29, 28, 27]:
        db_session.add(
            InventoryTransaction(
                medicine_id=med_zero.id,
                batch_id=b_zero.id,
                transaction_type=TransactionType.SALE.value,
                quantity=2,
                stock_before=32,
                stock_after=30,
                created_at=now - timedelta(days=d),
            )
        )
    db_session.commit()
    zero_res = client.get(f"/api/purchase-recommendations/{med_zero.id}").json()
    assert zero_res["suggested_purchase_quantity"] == 0
    assert zero_res["urgency"] == "NO_PURCHASE_REQUIRED"


def test_recommendation_endpoints_filters_summary_and_read_only(client, db_session):
    """Verify urgency/supplier/value filters, /summary, 404, 422, and no stock mutation."""
    med1 = _add_med(
        db_session,
        "Urgent High Cost",
        reorder_level=10,
        lead_time_days=4,
        preferred_supplier="HealthCorp",
    )
    b1 = _add_batch(db_session, med1, "U-1", stock=2, exp_days=180, purchase_price="100.00")
    _seed_daily_sales(db_session, med1, b1, daily_qty=4, days=30)

    med2 = _add_med(
        db_session,
        "Low Cost Review",
        reorder_level=0,
        preferred_supplier="OtherSupply",
    )
    _add_batch(db_session, med2, "L-1", stock=10, exp_days=180, received_days_ago=5, purchase_price="5.00")

    res = client.get("/api/purchase-recommendations?supplier=Health&min_estimated_value=1000")
    assert res.status_code == 200
    payload = res.json()
    assert payload["automatic_ordering_enabled"] is False
    assert payload["total"] == 1
    assert payload["items"][0]["medicine_id"] == med1.id

    sum_res = client.get("/api/purchase-recommendations/summary")
    assert sum_res.status_code == 200
    sum_data = sum_res.json()
    assert sum_data["total_medicines_evaluated"] == 2
    assert sum_data["medicines_requiring_purchase"] == 1
    assert sum_data["urgent_count"] == 1
    assert sum_data["review_data_count"] == 1
    assert sum_data["automatic_ordering_enabled"] is False

    assert client.get("/api/purchase-recommendations/999999").status_code == 404
    assert (
        client.get(
            "/api/purchase-recommendations?min_estimated_value=500&max_estimated_value=100"
        ).status_code
        == 422
    )

    # Confirm read-only
    db_session.refresh(b1)
    assert b1.current_stock == 2
