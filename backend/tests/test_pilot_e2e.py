from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import time
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app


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


def test_pilot_end_to_end_10_step_validation_workflow(client):
    """
    Executes the full 10-step Type C Retail Pharmacy Pilot workflow on anonymized
    Indian pharmacy records and verifies exact reconciliation and API performance.
    """
    t_start = time.perf_counter()

    # Steps 1-3: Import anonymized Medicine Master + Opening Stock + Batches + Expiries
    pilot_dir = Path(__file__).resolve().parent.parent / "samples" / "pilot"
    onboarding_bytes = (pilot_dir / "pilot_onboarding.csv").read_bytes()

    prev_onboard = client.post(
        "/api/onboarding/preview",
        files={"file": ("pilot_onboarding.csv", onboarding_bytes, "text/csv")},
    )
    assert prev_onboard.status_code == 200
    onboard_data = prev_onboard.json()
    assert onboard_data["summary"]["total_records"] == 6
    assert onboard_data["summary"]["successfully_imported_records"] == 6

    conf_onboard = client.post("/api/onboarding/confirm", json=onboard_data["confirm_payload"])
    assert conf_onboard.status_code == 201
    assert conf_onboard.json()["batches_created"] == 6
    assert conf_onboard.json()["opening_stock_units_recorded"] == 425

    # Step 4: Import distributor purchase invoices
    purchase_bytes = (pilot_dir / "pilot_purchases.csv").read_bytes()
    prev_purch = client.post(
        "/api/purchases/import/preview",
        files={"file": ("pilot_purchases.csv", purchase_bytes, "text/csv")},
    )
    assert prev_purch.status_code == 200
    assert prev_purch.json()["can_import"] is True
    conf_purch = client.post(
        "/api/purchases/import/confirm", json=prev_purch.json()["confirm_payload"]
    )
    assert conf_purch.status_code == 201
    # 60 + 5 free + 30 = +95 purchased units -> total 520

    # Duplicate purchase confirm rejected cleanly
    dup_purch = client.post(
        "/api/purchases/import/confirm", json=prev_purch.json()["confirm_payload"]
    )
    assert dup_purch.status_code == 409

    # Step 5: Import 20 days of anonymized daily POS sales (zero customer PII)
    today = datetime.now(timezone.utc).date()
    sales_rows = [
        "invoice_number,invoice_date,medicine_name,brand_name,quantity,selling_price,discount,gst_percent,customer_reference,import_source,status"
    ]
    total_paracetamol_sold = 0
    total_azi_sold = 0
    for day_offset in range(19, -1, -1):
        d_str = (today - timedelta(days=day_offset)).strftime("%Y-%m-%d 18:30:00")
        inv_no = f"ANON-POS-{20 - day_offset:03d}"
        sales_rows.append(
            f"{inv_no},{d_str},Paracetamol 650mg,Dolo 650,4,34.00,0.00,12.00,WALKIN-ANON,PILOT_POS,COMPLETED"
        )
        sales_rows.append(
            f"{inv_no},{d_str},Azithromycin 500mg,Azithral 500,2,118.00,0.00,12.00,WALKIN-ANON,PILOT_POS,COMPLETED"
        )
        total_paracetamol_sold += 4
        total_azi_sold += 2

    prev_sales = client.post(
        "/api/sales/import/preview",
        files={"file": ("pilot_sales_20d.csv", "\n".join(sales_rows).encode("utf-8"), "text/csv")},
    )
    assert prev_sales.status_code == 200
    assert prev_sales.json()["can_import"] is True

    conf_sales = client.post(
        "/api/sales/import/confirm", json=prev_sales.json()["confirm_payload"]
    )
    assert conf_sales.status_code == 201
    assert conf_sales.json()["imported_count"] == 20
    assert total_paracetamol_sold == 80
    assert total_azi_sold == 40

    # Step 6: Verify inventory & mathematical reconciliation (100% ledger consistency)
    recon = client.get("/api/reconciliation")
    assert recon.status_code == 200
    recon_data = recon.json()
    assert recon_data["total_medicines"] == 6
    assert recon_data["total_batches"] == 8
    assert recon_data["discrepancy_batches"] == 0
    assert recon_data["net_discrepancy"] == 0
    assert recon_data["total_opening_stock"] == 425
    assert recon_data["total_purchased_stock"] == 95
    assert recon_data["total_sold_stock"] == 120
    assert recon_data["total_current_system_stock"] == 400

    # Steps 7-8: Review Expiry & Low Stock Risks
    risks_summary = client.get("/api/risks/summary").json()
    assert risks_summary["total_active_risks"] >= 1
    expiry_risks = client.get("/api/risks?category=EXPIRY").json()
    # ORS batch expires 2026-12-12 (~15 days from 2026-11-27) -> flagged EXPIRY
    assert expiry_risks["total"] >= 1
    assert any(r["medicine_name"] == "ORS Sachet 21.8g" for r in expiry_risks["items"])

    # Step 9: Review Demand Forecasts (4/day & 2/day actual POS history recognized; zero-sale SKUs marked INSUFFICIENT)
    forecasts = client.get("/api/forecasts?forecast_period=15&lookback_days=30").json()
    assert forecasts["total"] == 6
    assert forecasts["backtesting_performed"] is False
    by_name = {f["medicine_name"]: f for f in forecasts["items"]}
    assert by_name["Paracetamol 650mg"]["forecast_available"] is True
    assert by_name["Paracetamol 650mg"]["historical_avg_daily_sales"] == pytest.approx(4.0, abs=0.1)
    assert by_name["Azithromycin 500mg"]["forecast_available"] is True
    assert by_name["Azithromycin 500mg"]["historical_avg_daily_sales"] == pytest.approx(2.0, abs=0.1)
    assert by_name["Metformin 500mg"]["reliability"] == "INSUFFICIENT"

    # Step 10: Review Purchase Recommendations
    recs = client.get("/api/purchase-recommendations?planning_horizon_days=30").json()
    assert recs["automatic_ordering_enabled"] is False
    assert recs["total"] == 6
    rec_map = {r["medicine_name"]: r for r in recs["items"]}
    # Azithromycin: 45 + 30 - 40 sold = 35 stock vs 30d demand ~60 + safety -> positive pack-5 rounded order
    assert rec_map["Azithromycin 500mg"]["suggested_purchase_quantity"] > 0
    assert rec_map["Azithromycin 500mg"]["suggested_purchase_quantity"] % 5 == 0
    assert rec_map["Metformin 500mg"]["urgency"] == "REVIEW_DATA"

    # Analytics remained 100% read-only
    recon_final = client.get("/api/reconciliation").json()
    assert recon_final["total_current_system_stock"] == 400

    elapsed_sec = time.perf_counter() - t_start
    assert elapsed_sec < 10.0
