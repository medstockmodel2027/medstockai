import io
import zipfile
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.models.batch import Batch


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


def _build_minimal_xlsx(rows: list[list[str]]) -> bytes:
    """Create a valid minimal Office Open XML (.xlsx) workbook in memory using stdlib zipfile."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="xl/worksheets/sheet1.xml"/>'
            "</Relationships>",
        )
        row_xml = []
        for r_idx, row in enumerate(rows, start=1):
            cells = []
            for c_idx, val in enumerate(row):
                col = chr(ord("A") + c_idx)
                cells.append(
                    f'<c r="{col}{r_idx}" t="inlineStr"><is><t>{val}</t></is></c>'
                )
            row_xml.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(row_xml)}</sheetData></worksheet>'
        )
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def test_onboarding_csv_summary_duplicates_rejects_and_confirm(client):
    """Validate onboarding CSV summary accurately counts ready, rejected, duplicate, and missing metadata rows."""
    csv_content = "\n".join([
        "medicine_name,brand_name,generic_name,unit,reorder_level,batch_number,expiry_date,opening_stock,purchase_price,mrp,supplier_name",
        "Paracetamol 650mg,Dolo 650,Paracetamol,strip,20,OB-1,2027-06-30,100,24.00,32.00,Apollo Distributors",
        "Ibuprofen 400mg,,,strip,15,OB-2,2027-05-01,50,,,",
        "Paracetamol 650mg,Dolo 650,Paracetamol,strip,20,OB-1,2027-06-30,100,24.00,32.00,Apollo Distributors",
        "Bad Negative Stock,Test,,strip,10,BAD-1,2027-05-01,-5,10.00,15.00,SupplierA",
        "Missing Expiry Row,Test,,strip,10,BAD-2,,20,10.00,15.00,SupplierA",
    ])

    prev = client.post(
        "/api/onboarding/preview",
        files={"file": ("pilot_init.csv", csv_content.encode("utf-8"), "text/csv")},
    )
    assert prev.status_code == 200
    data = prev.json()
    summary = data["summary"]
    assert data["file_format"] == "csv"
    assert summary["total_records"] == 5
    assert summary["successfully_imported_records"] == 2
    assert summary["duplicate_records"] == 1
    assert summary["rejected_records"] == 2
    assert summary["missing_information_records"] == 5  # supplier_lead_time_days omitted across rows, plus missing prices/generics

    conf = client.post("/api/onboarding/confirm", json=data["confirm_payload"])
    assert conf.status_code == 201
    conf_data = conf.json()
    assert conf_data["medicines_created"] == 2
    assert conf_data["batches_created"] == 2
    assert conf_data["opening_stock_units_recorded"] == 150

    # Re-uploading same CSV flags both valid rows as duplicates against DB
    prev2 = client.post(
        "/api/onboarding/preview",
        files={"file": ("pilot_init.csv", csv_content.encode("utf-8"), "text/csv")},
    ).json()
    assert prev2["summary"]["duplicate_records"] == 3
    assert prev2["can_confirm_valid_rows"] is False


def test_onboarding_xlsx_import_and_template_download(client):
    """Support real .xlsx workbooks and downloadable CSV template."""
    tpl = client.get("/api/onboarding/template")
    assert tpl.status_code == 200
    assert "medicine_name,brand_name" in tpl.text

    xlsx_bytes = _build_minimal_xlsx([
        ["medicine_name", "brand_name", "batch_number", "expiry_date", "opening_stock", "purchase_price", "mrp", "supplier_name"],
        ["Azithromycin 500mg", "Azithral", "XL-01", "2027-09-15", "60", "80.00", "110.00", "Keimed"],
    ])
    prev = client.post(
        "/api/onboarding/preview",
        files={
            "file": (
                "pilot.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert prev.status_code == 200
    pdata = prev.json()
    assert pdata["file_format"] == "xlsx"
    assert pdata["summary"]["successfully_imported_records"] == 1

    conf = client.post("/api/onboarding/confirm", json=pdata["confirm_payload"])
    assert conf.status_code == 201
    assert conf.json()["opening_stock_units_recorded"] == 60


def test_reconciliation_detects_discrepancy_and_requires_auditable_adjustment(client, db_session):
    """
    Verify ledger-vs-batch reconciliation, read-only physical count compare,
    discrepancy visibility, and mandatory-reason ADJUSTMENT audit trail.
    """
    csv_content = "\n".join([
        "medicine_name,brand_name,unit,reorder_level,batch_number,expiry_date,opening_stock,purchase_price,mrp,supplier_name",
        "Pantoprazole 40mg,Pan 40,strip,10,REC-1,2027-08-01,80,90.00,130.00,Apollo",
    ])
    prev = client.post(
        "/api/onboarding/preview",
        files={"file": ("rec.csv", csv_content.encode("utf-8"), "text/csv")},
    ).json()
    client.post("/api/onboarding/confirm", json=prev["confirm_payload"])

    # Clean match right after onboarding
    rep1 = client.get("/api/reconciliation").json()
    assert rep1["total_batches"] == 1
    assert rep1["matched_batches"] == 1
    assert rep1["discrepancy_batches"] == 0
    assert rep1["total_opening_stock"] == 80
    assert rep1["total_current_system_stock"] == 80
    batch_id = rep1["batches"][0]["batch_id"]

    # Read-only physical comparison shows shortage (76 vs 80) WITHOUT modifying system stock
    cmp_res = client.post(
        "/api/reconciliation/physical-compare",
        json={"counts": [{"batch_id": batch_id, "physical_count": 76, "notes": "Shelf audit"}]},
    )
    assert cmp_res.status_code == 200
    cdata = cmp_res.json()
    assert cdata["stock_modified"] is False
    assert cdata["shortage_count"] == 1
    assert cdata["items"][0]["variance"] == -4

    rep_after_cmp = client.get("/api/reconciliation").json()
    assert rep_after_cmp["total_current_system_stock"] == 80

    # Short/blank reason rejected
    bad_adj = client.post(
        "/api/reconciliation/adjust",
        json={"batch_id": batch_id, "physical_count": 76, "reason": "no"},
    )
    assert bad_adj.status_code == 422

    # Auditable adjustment updates stock to 76 through immutable ledger
    adj = client.post(
        "/api/reconciliation/adjust",
        json={
            "batch_id": batch_id,
            "physical_count": 76,
            "reason": "Physical shelf recount shortage verified by pharmacist",
            "idempotency_key": "recon-adj-1",
        },
    )
    assert adj.status_code == 200
    adata = adj.json()
    assert adata["stock_before"] == 80
    assert adata["stock_after"] == 76
    assert adata["adjustment_quantity"] == -4
    assert adata["transaction_id"] is not None

    rep_after_adj = client.get("/api/reconciliation").json()
    assert rep_after_adj["total_adjustment_net"] == -4
    assert rep_after_adj["total_current_system_stock"] == 76
    assert rep_after_adj["discrepancy_batches"] == 0

    # Simulate direct DB corruption bypassing ledger -> reconciliation MUST expose discrepancy without auto-fixing
    db_session.execute(update(Batch).where(Batch.id == batch_id).values(current_stock=99))
    db_session.commit()
    rep_corrupt = client.get("/api/reconciliation").json()
    assert rep_corrupt["discrepancy_batches"] == 1
    assert rep_corrupt["net_discrepancy"] == 23
    assert rep_corrupt["batches"][0]["status"] == "DISCREPANCY"
