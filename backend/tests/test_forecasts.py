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
from app.models.sales import SalesImportStatus, SalesInvoice, SalesInvoiceLine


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
    brand: str | None = None,
    generic: str | None = None,
    category: str | None = "Analgesic",
    reorder_level: int = 20,
    is_active: bool = True,
) -> Medicine:
    med = Medicine(
        medicine_name=name,
        brand_name=brand,
        generic_name=generic,
        category=category,
        unit="strip",
        reorder_level=reorder_level,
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
    stock: int = 100,
    received_days_ago: int = 35,
    exp_days: int = 180,
) -> Batch:
    today = datetime.now(timezone.utc).date()
    batch = Batch(
        medicine_id=med.id,
        batch_number=batch_no,
        expiry_date=today + timedelta(days=exp_days),
        received_date=today - timedelta(days=received_days_ago),
        quantity_received=max(stock, 1),
        current_stock=stock,
        purchase_price=Decimal("20.00"),
        mrp=Decimal("30.00"),
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return batch


def _add_sale_tx(
    db,
    med: Medicine,
    batch: Batch,
    qty: int,
    *,
    days_ago: int,
    ref_type: str = "MANUAL",
    ref_id: str | None = None,
) -> InventoryTransaction:
    ts = datetime.now(timezone.utc) - timedelta(days=days_ago)
    tx = InventoryTransaction(
        medicine_id=med.id,
        batch_id=batch.id,
        transaction_type=TransactionType.SALE.value,
        quantity=qty,
        stock_before=batch.current_stock + qty,
        stock_after=batch.current_stock,
        reference_type=ref_type,
        reference_id=ref_id,
        notes="Historical seeded sale",
        created_at=ts,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)
    return tx


def test_moving_average_and_horizon_periods_and_reproducibility(client, db_session):
    """Steady daily sales select MOVING_AVERAGE, scale across 7/15/30d, and do not alter stock."""
    med = _add_med(db_session, "Paracetamol Steady", brand="Dolo 650", reorder_level=30)
    batch = _add_batch(db_session, med, "STEADY-1", stock=80, received_days_ago=35)

    # 30 days of constant 5 units/day sales (days_ago 29..0)
    for d in range(29, -1, -1):
        _add_sale_tx(db_session, med, batch, 5, days_ago=d)

    res_7 = client.get(f"/api/forecasts/{med.id}?forecast_period=7&method=MOVING_AVERAGE")
    res_15 = client.get(f"/api/forecasts/{med.id}?forecast_period=15&method=AUTO")
    res_30 = client.get(f"/api/forecasts/{med.id}?forecast_period=30")
    res_30_repeat = client.get(f"/api/forecasts/{med.id}?forecast_period=30")

    assert res_7.status_code == 200
    d7 = res_7.json()
    d15 = res_15.json()
    d30 = res_30.json()

    assert d15["forecast_available"] is True
    assert d15["forecasting_method"] == "MOVING_AVERAGE"
    assert d15["reliability"] == "HIGH"
    assert d15["demand_trend"] == "STABLE"
    assert d15["historical_avg_daily_sales"] == 5.0
    assert d7["forecasted_quantity"] == pytest.approx(35.0, abs=0.2)
    assert d15["forecasted_quantity"] == pytest.approx(75.0, abs=0.2)
    assert d30["forecasted_quantity"] == pytest.approx(150.0, abs=0.2)
    assert len(d7["forecast_series"]) == 7
    assert len(d15["forecast_series"]) == 15
    assert len(d30["forecast_series"]) == 30

    # Reproducibility check
    assert d30["forecasted_quantity"] == res_30_repeat.json()["forecasted_quantity"]
    assert d30["method_estimates_daily"] == res_30_repeat.json()["method_estimates_daily"]

    # Read-only guarantee: batch stock unchanged
    db_session.refresh(batch)
    assert batch.current_stock == 80


def test_weighted_moving_average_tracks_rising_trend(client, db_session):
    """Rising recent 7-day demand triggers WEIGHTED_MOVING_AVERAGE > MOVING_AVERAGE."""
    med = _add_med(db_session, "Azithromycin Trend", category="Antibiotic")
    batch = _add_batch(db_session, med, "TREND-1", stock=60, received_days_ago=35)

    # Prior 23 days: 4/day; most recent 7 days: 10/day
    for d in range(29, 6, -1):
        _add_sale_tx(db_session, med, batch, 4, days_ago=d)
    for d in range(6, -1, -1):
        _add_sale_tx(db_session, med, batch, 10, days_ago=d)

    data = client.get(f"/api/forecasts/{med.id}?forecast_period=15&method=AUTO").json()
    assert data["forecast_available"] is True
    assert data["demand_trend"] == "RISING"
    assert data["trend_change_percent"] > 15.0
    assert data["forecasting_method"] == "WEIGHTED_MOVING_AVERAGE"

    sma = data["method_estimates_daily"]["moving_average"]
    wma = data["method_estimates_daily"]["weighted_moving_average"]
    assert wma > sma
    assert data["expected_15d_demand"] == pytest.approx(wma * 15, abs=0.5)


def test_exponential_smoothing_intermittent_and_zero_sales_tail(client, db_session):
    """Intermittent demand & trailing zero-sales period use EXPONENTIAL_SMOOTHING cleanly."""
    # Medicine 1: intermittent sales every 3rd day across 30 days
    med_int = _add_med(db_session, "Metformin Intermittent")
    b_int = _add_batch(db_session, med_int, "INT-1", stock=90, received_days_ago=32)
    for d in range(27, -1, -3):
        _add_sale_tx(db_session, med_int, b_int, 6, days_ago=d)

    # Medicine 2: steady sales followed by 8 trailing zero-sale days
    med_zero_tail = _add_med(db_session, "Cetirizine ZeroTail")
    b_zero = _add_batch(db_session, med_zero_tail, "ZERO-1", stock=90, received_days_ago=32)
    for d in range(29, 7, -1):
        _add_sale_tx(db_session, med_zero_tail, b_zero, 8, days_ago=d)

    int_res = client.get(f"/api/forecasts/{med_int.id}?forecast_period=15").json()
    assert int_res["forecast_available"] is True
    assert int_res["data_coverage"]["is_intermittent"] is True
    assert int_res["data_coverage"]["zero_sale_days"] >= 15
    assert int_res["forecasting_method"] == "EXPONENTIAL_SMOOTHING"
    assert int_res["method_estimates_daily"]["exponential_smoothing"] is not None

    tail_res = client.get(
        f"/api/forecasts/{med_zero_tail.id}?forecast_period=15&method=EXPONENTIAL_SMOOTHING"
    ).json()
    assert tail_res["forecast_available"] is True
    assert tail_res["demand_trend"] == "DECLINING"
    # Exponential smoothing should decay below unweighted historical mean after 8 zero days
    assert (
        tail_res["method_estimates_daily"]["exponential_smoothing"]
        < tail_res["method_estimates_daily"]["moving_average"]
    )


def test_no_sales_history_and_insufficient_data_withhold_forecast(client, db_session):
    """Medicines with 0 sales or < 3 active sale days return INSUFFICIENT without fake numbers."""
    med_none = _add_med(db_session, "No Sales Medicine")
    _add_batch(db_session, med_none, "NOSALE-1", stock=50, received_days_ago=25)

    med_sparse = _add_med(db_session, "Too Sparse Medicine")
    b_sp = _add_batch(db_session, med_sparse, "SP-1", stock=50, received_days_ago=20)
    _add_sale_tx(db_session, med_sparse, b_sp, 5, days_ago=10)
    _add_sale_tx(db_session, med_sparse, b_sp, 4, days_ago=2)

    for med in (med_none, med_sparse):
        res = client.get(f"/api/forecasts/{med.id}").json()
        assert res["reliability"] == "INSUFFICIENT"
        assert res["forecast_available"] is False
        assert res["forecasting_method"] == "INSUFFICIENT_DATA"
        assert res["forecasted_quantity"] is None
        assert res["expected_7d_demand"] is None
        assert res["expected_15d_demand"] is None
        assert res["expected_30d_demand"] is None
        assert res["forecast_series"] == []


def test_abnormal_sales_spike_detected_and_winsorized(client, db_session):
    """An isolated extreme bulk spike is flagged and winsorized so forecast isn't distorted."""
    med = _add_med(db_session, "ORS Spike Med")
    batch = _add_batch(db_session, med, "SPK-1", stock=100, received_days_ago=32)

    for d in range(29, -1, -1):
        qty = 60 if d == 12 else 4
        _add_sale_tx(db_session, med, batch, qty, days_ago=d)

    res = client.get(f"/api/forecasts/{med.id}?forecast_period=30").json()
    assert res["forecast_available"] is True
    assert len(res["abnormal_spikes"]) == 1
    assert res["abnormal_spikes"][0]["quantity_sold"] == 60
    assert res["historical_avg_daily_sales"] < res["raw_avg_daily_sales"]
    assert res["historical_avg_daily_sales"] < 4.5
    spike_points = [pt for pt in res["historical_series"] if pt["is_spike"]]
    assert len(spike_points) == 1
    assert spike_points[0]["quantity_sold"] == 60


def test_missing_dates_and_pre_stock_days_excluded_from_zeros(client, db_session):
    """Pre-stock days and store-wide unrecorded POS blackout gaps are NOT treated as zero sales."""
    # Case A: Newly stocked 10 days ago, selling consistently 8/day
    med_new = _add_med(db_session, "Newly Stocked Med")
    b_new = _add_batch(db_session, med_new, "NEW-1", stock=40, received_days_ago=9)
    for d in range(9, -1, -1):
        _add_sale_tx(db_session, med_new, b_new, 8, days_ago=d)

    new_res = client.get(f"/api/forecasts/{med_new.id}?lookback_days=30").json()
    cov = new_res["data_coverage"]
    assert cov["observed_days"] == 10
    assert cov["missing_days"] == 20
    assert cov["zero_sale_days"] == 0
    assert new_res["historical_avg_daily_sales"] == 8.0
    assert new_res["reliability"] == "LOW"  # < 14 observed days

    # Case B: Store-wide 8-day POS blackout (days_ago 18..11 missing across entire store)
    med_gap = _add_med(db_session, "Blackout Gap Med")
    b_gap = _add_batch(db_session, med_gap, "GAP-1", stock=100, received_days_ago=35)
    for d in range(29, 18, -1):
        _add_sale_tx(db_session, med_gap, b_gap, 6, days_ago=d)
    for d in range(10, -1, -1):
        _add_sale_tx(db_session, med_gap, b_gap, 6, days_ago=d)

    gap_res = client.get(f"/api/forecasts/{med_gap.id}?lookback_days=30").json()
    gap_cov = gap_res["data_coverage"]
    assert gap_cov["missing_days"] == 8
    assert gap_cov["observed_days"] == 22
    assert gap_cov["zero_sale_days"] == 0
    assert gap_res["historical_avg_daily_sales"] == 6.0


def test_pos_sales_invoice_dates_honored_and_cancelled_excluded(client, db_session):
    """Historical POS invoice_datetime drives daily buckets; CANCELLED invoices are ignored."""
    med = _add_med(db_session, "POS Invoice Med")
    batch = _add_batch(db_session, med, "POS-1", stock=200, received_days_ago=25)
    now = datetime.now(timezone.utc)

    # Create 10 completed historical invoices across distinct dates (4 units each)
    for i in range(10):
        inv_dt = now - timedelta(days=i * 2)
        inv = SalesInvoice(
            invoice_number=f"POS-HIST-{i}",
            invoice_datetime=inv_dt,
            total_amount=Decimal("120.00"),
            import_status=SalesImportStatus.COMPLETED.value,
            idempotency_key=f"pos-hist-{i}",
        )
        db_session.add(inv)
        db_session.flush()
        db_session.add(
            SalesInvoiceLine(
                sales_invoice_id=inv.id,
                line_number=1,
                medicine_id=med.id,
                quantity_sold=4,
                unit_selling_price=Decimal("30.00"),
                total_line_amount=Decimal("120.00"),
            )
        )
        db_session.add(
            InventoryTransaction(
                medicine_id=med.id,
                batch_id=batch.id,
                transaction_type=TransactionType.SALE.value,
                quantity=4,
                stock_before=200,
                stock_after=196,
                reference_type="SALES_INVOICE",
                reference_id=str(inv.id),
                created_at=now,  # imported today, historical invoice_datetime!
            )
        )

    # Plus 1 CANCELLED huge invoice that must be ignored
    canc_inv = SalesInvoice(
        invoice_number="POS-CANCEL-999",
        invoice_datetime=now - timedelta(days=1),
        total_amount=Decimal("3000.00"),
        import_status=SalesImportStatus.CANCELLED.value,
        idempotency_key="pos-canc-999",
    )
    db_session.add(canc_inv)
    db_session.flush()
    db_session.add(
        InventoryTransaction(
            medicine_id=med.id,
            batch_id=batch.id,
            transaction_type=TransactionType.SALE.value,
            quantity=100,
            stock_before=196,
            stock_after=96,
            reference_type="SALES_INVOICE",
            reference_id=str(canc_inv.id),
            created_at=now,
        )
    )
    db_session.commit()

    res = client.get(f"/api/forecasts/{med.id}?lookback_days=25").json()
    assert res["total_units_sold_in_window"] == 40
    assert res["data_coverage"]["active_sale_days"] == 10
    assert res["forecast_available"] is True


def test_forecast_endpoints_search_filter_sort_summary_and_404(client, db_session):
    """Verify GET /api/forecasts filters, sorting, /summary KPIs, 404, and 422."""
    med_high = _add_med(db_session, "High Demand Med", brand="Alpha", reorder_level=10)
    b_high = _add_batch(db_session, med_high, "H-1", stock=10, received_days_ago=32)
    for d in range(25, -1, -1):
        _add_sale_tx(db_session, med_high, b_high, 8, days_ago=d)

    med_none = _add_med(db_session, "Zero History Med", brand="Beta")
    _add_batch(db_session, med_none, "Z-1", stock=20, received_days_ago=10)

    list_res = client.get("/api/forecasts?forecast_period=15&sort_by=expected_demand")
    assert list_res.status_code == 200
    payload = list_res.json()
    assert payload["total"] == 2
    assert payload["backtesting_performed"] is False
    assert payload["items"][0]["medicine_name"] == "High Demand Med"
    assert payload["items"][1]["medicine_name"] == "Zero History Med"

    # Search filter
    search_res = client.get("/api/forecasts?search=Alpha").json()
    assert search_res["total"] == 1
    assert search_res["items"][0]["medicine_id"] == med_high.id

    # Reliability filter
    rel_res = client.get("/api/forecasts?reliability=INSUFFICIENT").json()
    assert rel_res["total"] == 1
    assert rel_res["items"][0]["medicine_id"] == med_none.id

    # Summary endpoint
    sum_res = client.get("/api/forecasts/summary?forecast_period=15")
    assert sum_res.status_code == 200
    sum_data = sum_res.json()
    assert sum_data["total_medicines_evaluated"] == 2
    assert sum_data["forecastable_medicines"] == 1
    assert sum_data["insufficient_data_count"] == 1
    assert sum_data["medicines_with_stock_deficit"] == 1
    assert sum_data["backtesting_performed"] is False

    # Error checks
    assert client.get("/api/forecasts/999999").status_code == 404
    assert client.get("/api/forecasts?method=INSUFFICIENT_DATA").status_code == 422
