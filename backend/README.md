# MedStock AI — Backend (Phase 2 - MySQL Architecture)

Minimal, reliable Python + FastAPI + SQLAlchemy backend foundation for MedStock AI, connecting the existing Type C Pharmacy Dashboard to a local **MySQL** database.

---

## 🏗️ Architecture & Technology Stack

- **Framework:** FastAPI (Python 3.12+)
- **Server:** Uvicorn ASGI
- **ORM & Database Toolkit:** SQLAlchemy 2.0+
- **Driver:** `PyMySQL` (Pure-Python MySQL client) + `cryptography` (for modern `caching_sha2_password` authentication)
- **Configuration & Validation:** Pydantic 2.0+ and `pydantic-settings`
- **Testing:** `pytest` + `httpx` (FastAPI TestClient)
- **Database:** Local MySQL 8.0 Server (Default: `127.0.0.1:3306`)

---

## 📁 Directory Structure

```text
backend/
├── alembic/
│   └── versions/
│       ├── 0001_create_medicines_table.py
│       ├── 0002_add_canonical_key_to_medicines.py
│       ├── 0003_create_batches_table.py
│       ├── 0004_create_inventory_transactions_table.py
│       ├── 0005_create_purchase_invoices_tables.py
│       ├── 0006_create_sales_invoices_tables.py
│       └── 0007_add_planning_fields_to_medicines.py
├── app/
│   ├── __init__.py               # Package metadata and version (v0.1.0)
│   ├── main.py                   # FastAPI app factory, CORS, exception handlers, lifespan
│   ├── api/
│   │   ├── __init__.py
│   │   ├── router.py             # Root API router aggregator (/api)
│   │   └── routes/
│   │       ├── __init__.py
│   │       ├── batches.py        # Batch & expiry endpoints + batch stock summary
│   │       ├── forecasts.py      # Phase 5 statistical Demand Forecasting endpoints (/api/forecasts)
│   │       ├── health.py         # GET /api/health and GET /api/health/db
│   │       ├── medicines.py      # Medicine Master CRUD + medicine stock summary
│   │       ├── purchase_recommendations.py # Phase 6 Purchase Recommendation endpoints
│   │       ├── purchases.py      # Purchase Invoice CSV preview, confirm, & template endpoints
│   │       ├── risks.py          # Phase 4 Pharmacy Risk Detection Engine endpoints (/api/risks)
│   │       ├── sales.py          # Sales / POS CSV import, FEFO allocation, cancel & return endpoints
│   │       └── transactions.py   # Append-only Inventory Transaction Ledger endpoints
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py             # Pydantic Settings (MYSQL_* settings, CORS origins)
│   │   └── database.py           # Engine, SessionLocal, get_db, init_db schema initialization
│   ├── models/
│   │   ├── __init__.py
│   │   ├── batch.py              # SQLAlchemy Batch model
│   │   ├── inventory_transaction.py  # SQLAlchemy append-only InventoryTransaction model
│   │   ├── medicine.py           # SQLAlchemy Medicine model
│   │   ├── purchase.py           # SQLAlchemy PurchaseInvoice & PurchaseInvoiceLine models
│   │   └── sales.py              # SQLAlchemy SalesInvoice, SalesInvoiceLine, & SalesBatchAllocation
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── batch.py              # Batch request/response schemas
│   │   ├── forecast.py           # Statistical Demand Forecast & coverage schemas
│   │   ├── health.py             # Health response schemas
│   │   ├── medicine.py           # Medicine Master request/response schemas
│   │   ├── purchase.py           # Purchase CSV preview, confirm, & invoice response schemas
│   │   ├── purchase_recommendation.py # Phase 6 Purchase Recommendation schemas
│   │   ├── risk.py               # Pharmacy Risk Detection response & summary schemas
│   │   ├── sales.py              # Sales CSV preview, confirm, FEFO, cancel, & return schemas
│   │   └── transaction.py        # Ledger transaction & stock summary schemas
│   └── services/
│       ├── __init__.py
│       ├── forecast_engine.py    # Deterministic Phase 5 Demand Forecasting Engine
│       ├── ledger.py             # Atomic stock locking, validation, and ledger posting
│       ├── purchase_import.py    # Two-stage purchase CSV preview & atomic import confirmation
│       ├── purchase_recommendations.py # Phase 6 Intelligent Purchase Recommendation Engine
│       ├── risk_engine.py        # Deterministic Phase 4 Pharmacy Risk Detection Engine
│       └── sales_import.py       # Two-stage sales CSV preview, FEFO allocation, cancel & return
├── samples/
│   ├── forecast_sample_data.json      # Sample demand forecasting scenarios across patterns
│   ├── purchase_invoice_sample.csv    # Sample valid multi-line purchase invoice CSV
│   ├── purchase_invoice_template.csv  # Standard UTF-8 purchase CSV header template
│   ├── purchase_recommendation_sample_data.json # Sample replenishment planning scenarios
│   ├── risk_sample_data.json          # Sample test dataset across all 5 risk categories
│   ├── sales_invoice_sample.csv       # Sample valid POS sales CSV
│   └── sales_invoice_template.csv     # Standard UTF-8 sales CSV header template
├── tests/
│   ├── __init__.py
│   ├── test_batches.py           # Batch registration, FEFO, expiry, & immutability tests
│   ├── test_forecasts.py         # Phase 5 MA, WMA, SES, intermittent, spike, & missing-date tests
│   ├── test_health.py            # Unit & integration tests for health, CORS, & credential masking
│   ├── test_medicines.py         # Medicine Master CRUD, validation, & duplicate tests
│   ├── test_migrations.py        # Alembic upgrade, backfill, & legacy batch preservation tests
│   ├── test_onboarding_reconciliation.py # Phase 7 CSV/XLSX onboarding, reconciliation, & audit adjust tests
│   ├── test_pilot_e2e.py         # Phase 7 10-step anonymized pilot validation workflow test
│   ├── test_purchase_imports.py  # Purchase CSV preview, confirm, free qty, idempotency, & rollback tests
│   ├── test_purchase_recommendations.py # Phase 6 ROP, safety stock, incoming PO, pack rounding, & overstock tests
│   ├── test_risks.py             # Phase 4 Risk Engine tests across all 5 categories & filtering
│   ├── test_sales_imports.py     # Sales CSV preview, FEFO, expired exclusion, cancel & return tests
│   └── test_transactions.py      # Phase 4 ledger, locking/rollback, idempotency, & stock tests
├── .env.example                  # Environment configuration template with placeholders
├── .env                          # Local environment file (gitignored)
├── alembic.ini                   # Alembic configuration
├── requirements.txt              # Pinned Python dependencies (PyMySQL, FastAPI, SQLAlchemy, etc.)
└── README.md                     # Backend documentation and MySQL setup guide
```

---

## ⚙️ Configuration & Environment Variables

Environment variables are loaded automatically from `backend/.env`. A template is provided in `backend/.env.example`.

### Key Variables

| Variable | Description | Default |
|---|---|---|
| `ENVIRONMENT` | Runtime mode (`development`, `staging`, `production`) | `development` |
| `PROJECT_NAME` | Name displayed in docs and metadata | `MedStock AI Backend` |
| `API_V1_STR` | Root path prefix for API endpoints | `/api` |
| `HOST` | Backend bind address | `127.0.0.1` |
| `PORT` | Backend listening port | `8000` |
| `CORS_ORIGINS` | Comma-separated allowlist of origins permitted to call the API | `http://localhost:5173,http://127.0.0.1:5173` |
| `MYSQL_HOST` | MySQL server hostname or IP | `127.0.0.1` |
| `MYSQL_PORT` | MySQL TCP port | `3306` |
| `MYSQL_USER` | MySQL username | `root` |
| `MYSQL_PASSWORD` | MySQL password | *(Set locally in backend/.env)* |
| `MYSQL_DATABASE` | Target database name | `medstock_ai` |
| `DATABASE_URL` | *(Optional)* Direct connection URI override | `mysql+pymysql://USER:PASS@HOST:PORT/DB?charset=utf8mb4` |

> **Security Note:** Secrets and passwords are never hardcoded. All error logs and health probe outputs automatically mask database credentials (e.g., `mysql+pymysql://root:***@127.0.0.1:3306/medstock_ai?charset=utf8mb4`) to prevent credential leakage.

---

## 🚀 Quick Start Guide

### 1. Prerequisites
- **Python 3.10+** (Python 3.12 verified)
- **Node.js 18+** (for existing frontend)
- **MySQL 8.0 Server** (running locally on port 3306)

---

### 2. Setting Up MySQL Database

If MySQL 8.0 is running on your computer:
```sql
-- Connect via MySQL Command Line or MySQL Workbench:
mysql -u root -p

-- Create the database:
CREATE DATABASE IF NOT EXISTS medstock_ai CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

-- Optionally create a dedicated user (or use root):
CREATE USER IF NOT EXISTS 'medstock_user'@'localhost' IDENTIFIED BY 'your_password_here';
GRANT ALL PRIVILEGES ON medstock_ai.* TO 'medstock_user'@'localhost';
FLUSH PRIVILEGES;
```

---

### 3. Setting Up the Backend

#### Step 3.1: Create & Activate Virtual Environment
```powershell
# From the project root:
cd backend

# Create virtual environment (if not already created)
python -m venv venv

# Activate virtual environment
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
# Linux / macOS:
# source venv/bin/activate
```

#### Step 3.2: Install Dependencies
```powershell
pip install -r requirements.txt
```

#### Step 3.3: Configure Local Environment
```powershell
# Copy the example configuration template
cp .env.example .env

# Edit .env and enter your local MySQL password:
# MYSQL_PASSWORD=your_actual_password
```

---

### 4. Running the Backend Server

```powershell
# Option A: From backend/ directory with activated venv:
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Option B: Directly from project root:
$env:PYTHONPATH="backend"
.\backend\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

The backend is live at:
- **API Root & Welcome:** `http://127.0.0.1:8000/`
- **Interactive Swagger Docs:** `http://127.0.0.1:8000/docs`
- **ReDoc Documentation:** `http://127.0.0.1:8000/redoc`
- **API Health Check:** `http://127.0.0.1:8000/api/health`
- **MySQL Database Health Check:** `http://127.0.0.1:8000/api/health/db`

---

### 5. Running the Existing Frontend

In a separate terminal window:
```powershell
# From project root:
npm run dev
```
The React frontend will be accessible at `http://localhost:5173/`.

---

## 🩺 Dual Health Check & Diagnostics

### 1. `GET /api/health` (FastAPI Service Status)
Confirms that the FastAPI server is running without blocking on the database:
```json
{
  "status": "ok",
  "project": "MedStock AI Backend",
  "version": "0.1.0",
  "environment": "development",
  "timestamp": "2026-10-27T17:56:56.539789Z",
  "message": "MedStock AI Backend API is running.",
  "db_check_url": "/api/health/db"
}
```

### 2. `GET /api/health/db` (MySQL Live Connection Status)
Executes a live SQL probe (`SELECT 1;`) against MySQL:

#### When MySQL is connected:
```json
{
  "status": "ok",
  "connected": true,
  "dialect": "mysql",
  "driver": "pymysql",
  "host": "127.0.0.1",
  "port": 3306,
  "database": "medstock_ai",
  "message": "MySQL database connection is active and healthy.",
  "error_detail": null,
  "timestamp": "2026-10-27T17:57:16.714520Z"
}
```

#### When MySQL credentials require configuration:
```json
{
  "status": "degraded",
  "connected": false,
  "dialect": "mysql",
  "driver": "pymysql",
  "host": "127.0.0.1",
  "port": 3306,
  "database": "medstock_ai",
  "message": "MySQL connection failed. Ensure MySQL service is running locally on port 3306 and credentials in .env are valid.",
  "error_detail": "(1045, \"Access denied for user 'root'@'localhost' (using password: NO)\")",
  "timestamp": "2026-10-27T17:57:16.714520Z"
}
```

---

## 💊 Medicine Master REST API (`/api/medicines`)

The Medicine Master provides catalog management for drug formulations. Calculated stock quantities are excluded from this catalog master; inventory movements and batch-level tracking will be implemented separately in subsequent steps.

| Method | Endpoint | Description | Status Code |
|---|---|---|---|
| `POST` | `/api/medicines` | Create a new medicine record (validates duplicate `name + brand`) | `201 Created` / `409 Conflict` |
| `GET` | `/api/medicines` | List medicines with pagination (`skip`, `limit`), search, and category filters | `200 OK` |
| `GET` | `/api/medicines/{id}` | Retrieve details of a single medicine by integer ID | `200 OK` / `404 Not Found` |
| `PATCH` | `/api/medicines/{id}` | Partially update editable fields with duplicate conflict validation | `200 OK` / `404 Not Found` / `409 Conflict` |
| `DELETE` | `/api/medicines/{id}` | Soft-deactivate a medicine (`is_active = False`) to preserve historical ledger records | `200 OK` / `404 Not Found` |

### Query Parameters for `GET /api/medicines`:
- `search` *(string, optional)*: Case-insensitive search across `medicine_name`, `brand_name`, `generic_name`, and `category`.
- `category` *(string, optional)*: Filter by exact therapeutic category.
- `is_active` *(boolean, optional)*: Filter by active status (default: returns all).
- `skip` *(integer, default 0)*: Number of records to skip.
- `limit` *(integer, default 20, max 100)*: Page size limit.

## 📦 Batch & Expiry Management REST API (`/api/batches`)

The Batch Management API enables tracking of individual drug shipments, manufacturer batch numbers, unit pricing (Numeric purchase price and MRP), and real-time calculated shelf-life analytics.

| Method | Endpoint | Description | Status Code |
|---|---|---|---|
| `POST` | `/api/batches` | Register a new batch (initializes `current_stock` from `quantity_received`) | `201 Created` / `404 Not Found` / `409 Conflict` / `422 Unprocessable` |
| `GET` | `/api/batches` | List batches sorted FEFO (earliest expiry first) with pagination and filters | `200 OK` |
| `GET` | `/api/batches/{id}` | Retrieve detailed batch metrics and calculated shelf-life status | `200 OK` / `404 Not Found` |
| `PATCH` | `/api/batches/{id}` | Partially update permitted metadata (pricing, rack, supplier, dates) | `200 OK` / `404 Not Found` / `422 Unprocessable` |

### Query Parameters for `GET /api/batches`:
- `skip` *(integer, default 0)*: Pagination offset.
- `limit` *(integer, default 20, max 100)*: Maximum batches to return.
- `medicine_id` *(integer, optional)*: Filter batches by specific medicine catalog ID.
- `search` *(string, optional)*: Case-insensitive search across `batch_number`, `medicine_name`, or `brand_name`.
- `expired` *(boolean, optional)*: `true` returns only expired batches; `false` returns only non-expired active batches.
- `expiring_days` *(integer, optional)*: Filters batches expiring within `N` days from today (near-expiry horizon).

### Shelf-Life Analytics & Computed Attributes:
- `days_until_expiry`: Exact days remaining computed dynamically against reference date (`(expiry_date - date.today()).days`).
- `is_expired`: Boolean flag indicating if expiry date is in the past.
- `expiry_status`: Operational category:
  - `"expired"`: Past expiration date (`< 0` days).
  - `"near_expiry"`: Expiring within 90 days (`0 to 90` days).
  - `"normal"`: Standard shelf life (`> 90` days).

### Financial Precision & Immutability Rules:
- **Numeric Precision:** `purchase_price` and `mrp` use SQLAlchemy `Numeric(10, 2)` to eliminate IEEE 754 floating-point inaccuracies.
- **Stock Immutability:** `current_stock` and `quantity_received` cannot be modified via metadata PATCH. Stock movements are managed strictly through the inventory transaction ledger (`POST /api/transactions`) and initial batch registration (`POST /api/batches`).
- **Duplicate Protection:** Duplicate batch numbers for the same medicine are rejected via application check and database-level `canonical_batch_key` unique index (`f"{medicine_id}||{clean_batch_number}"`).

---

## 📒 Phase 4: Inventory Transaction Ledger (`/api/transactions`)

The Inventory Transaction Ledger provides an **append-only**, auditable record of every stock movement across pharmacy batches. Every stock change updates `batches.current_stock` and appends an `inventory_transactions` row inside a **single atomic database transaction** using row-level locking (`SELECT ... FOR UPDATE` on MySQL InnoDB).

### Transaction Types & Stock Direction Rules

| Transaction Type | Direction | Quantity Rule | Typical Use Case |
|---|---|---|---|
| `PURCHASE` | Increases stock (`+quantity`) | Strictly positive (`> 0`) | Distributor shipment / opening batch stock |
| `RETURN` | Increases stock (`+quantity`) | Strictly positive (`> 0`) | Customer return restocked into batch |
| `SALE` | Decreases stock (`-quantity`) | Strictly positive (`> 0`) | Retail POS dispensing |
| `EXPIRY` | Decreases stock (`-quantity`) | Strictly positive (`> 0`) | Expired or damaged stock write-off |
| `ADJUSTMENT` | Signed (`+quantity` or `-quantity`) | Non-zero (`!= 0`) | Physical shelf audit reconciliation |

### Ledger Endpoints & Stock Views

| Method | Endpoint | Description | Status Codes |
|---|---|---|---|
| `POST` | `/api/transactions` | Record a stock movement atomically (supports `idempotency_key` body field or `Idempotency-Key` header) | `201 Created` / `404` / `409` / `422` |
| `GET` | `/api/transactions` | List ledger entries (newest first) with pagination and filters | `200 OK` / `422` |
| `GET` | `/api/transactions/{transaction_id}` | Retrieve a single immutable ledger entry by ID | `200 OK` / `404` |
| `GET` | `/api/batches/{batch_id}/stock` | View current stock, expiry status, and latest transaction timestamp for a batch | `200 OK` / `404` |
| `GET` | `/api/medicines/{medicine_id}/stock` | View aggregated `total_stock`, `available_stock`, `expired_stock`, `is_low_stock`, and FEFO batch breakdown | `200 OK` / `404` |

### Query Parameters for `GET /api/transactions`
- `skip` *(integer, default `0`)*: Pagination offset.
- `limit` *(integer, default `20`, max `100`)*: Page size limit.
- `medicine_id` *(integer, optional)*: Filter by medicine ID.
- `batch_id` *(integer, optional)*: Filter by batch ID.
- `transaction_type` *(enum, optional)*: Filter by `PURCHASE`, `SALE`, `ADJUSTMENT`, `RETURN`, or `EXPIRY`.
- `start_date` *(date `YYYY-MM-DD`, optional)*: Inclusive start date filter on `created_at`.
- `end_date` *(date `YYYY-MM-DD`, optional)*: Inclusive end date filter on `created_at`.

### Append-Only, Idempotency & Batch Integration Protections
- **Opening Stock Recorded Once:** `POST /api/batches` with `quantity_received > 0` atomically inserts one `PURCHASE` ledger entry (`reference_type="BATCH_OPENING"`, `stock_before=0`, `stock_after=quantity_received`, `idempotency_key="batch-opening-{batch_id}"`). Zero-quantity batches emit no opening ledger row.
- **No Editing or Deletion:** `PUT`, `PATCH`, and `DELETE` endpoints are omitted on `/api/transactions` (`405 Method Not Allowed`), and SQLAlchemy `before_update` / `before_delete` hooks block ORM-level mutations.
- **Duplicate Request Protection:** Submitting a duplicate `idempotency_key` (in the JSON body or `Idempotency-Key` header) returns `409 Conflict` without modifying stock.
- **Insufficient Stock & Validation Guards:** Negative resulting stock (`409 Conflict`), nonexistent batches (`404 Not Found`), mismatched `medicine_id`/`batch_id` (`422`), and invalid quantities (`422`) are rejected with full transaction rollback.

### Windows PowerShell API Examples

```powershell
# 1. Record a SALE transaction with an idempotency key
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/transactions" `
  -ContentType "application/json" `
  -Body '{
    "medicine_id": 1,
    "batch_id": 1,
    "transaction_type": "SALE",
    "quantity": 5,
    "reference_type": "POS_INVOICE",
    "reference_id": "INV-2026-0042",
    "notes": "Counter #1 retail sale",
    "idempotency_key": "pos-inv-2026-0042-line-1"
  }'

# 2. Record a signed negative ADJUSTMENT (audit shrinkage)
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/transactions" `
  -ContentType "application/json" `
  -Body '{
    "batch_id": 1,
    "transaction_type": "ADJUSTMENT",
    "quantity": -2,
    "reference_type": "AUDIT",
    "reference_id": "AUD-2026-11",
    "notes": "Physical count reconciliation"
  }'

# 3. Filter transactions by medicine, type, and date range
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/transactions?medicine_id=1&transaction_type=SALE&start_date=2026-11-01&end_date=2026-11-30&skip=0&limit=20"

# 4. Retrieve a single transaction by ID
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/transactions/1"

# 5. View current stock for a medicine and for a batch
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/medicines/1/stock"
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/batches/1/stock"
```

---

## 🧾 Phase 2, Step 5: Purchase Invoice CSV Import (`/api/purchases`)

Imports distributor purchase invoices exported from pharmacy billing software using a safe two-stage workflow (**Preview → Confirm**) backed by the Inventory Transaction Ledger.

### Standard UTF-8 CSV Format
Template & sample files:
- Template: `backend/samples/purchase_invoice_template.csv` (or `GET /api/purchases/import/template`)
- Sample valid invoice: `backend/samples/purchase_invoice_sample.csv` (or `GET /api/purchases/import/sample`)

| Column | Required | Format / Rule |
|---|---|---|
| `supplier_name` | Yes | Distributor name (must match across rows in the invoice CSV) |
| `invoice_number` | Yes | Supplier invoice number (unique per supplier) |
| `invoice_date` | Yes | `YYYY-MM-DD` |
| `medicine_name` | Yes | Matched against Medicine Master (`canonical_key`) |
| `brand_name` | Optional | Recommended to disambiguate medicines sharing a generic/name |
| `batch_number` | Yes | Manufacturer batch identifier |
| `expiry_date` | Yes | `YYYY-MM-DD` (must not be expired or earlier than `invoice_date`) |
| `quantity` | Yes | Paid quantity purchased (integer `> 0`) |
| `free_quantity` | Optional | Free scheme quantity (integer `>= 0`, default `0`) — increases stock without adding billed cost |
| `purchase_price` | Yes | Unit purchase price (`Decimal >= 0.00`) |
| `mrp` | Yes | Unit MRP (`Decimal >= 0.00`) |
| `gst_percent` | Optional | GST percentage (`Decimal 0.00–100.00`, default `0.00`) |

### Two-Stage Import Workflow & Endpoints

| Method | Endpoint | Description | Status Codes |
|---|---|---|---|
| `GET` | `/api/purchases/import/template` | Download empty standard CSV header template | `200 OK` |
| `GET` | `/api/purchases/import/sample` | Download sample valid multi-line CSV invoice | `200 OK` |
| `POST` | `/api/purchases/import/preview` | **Stage A:** Upload UTF-8 CSV (`<= 2 MB`), validate headers/dates/numbers, match Medicine Master, detect duplicate invoices/files/rows, and return `confirm_payload` without writing to DB | `200 OK` / `413` / `422` |
| `POST` | `/api/purchases/import/confirm` | **Stage B:** Atomically create `PurchaseInvoice`, `PurchaseInvoiceLine` rows, register/update batches, and post `PURCHASE` ledger movements (`reference_type="PURCHASE_INVOICE"`) | `201 Created` / `409` / `422` |
| `GET` | `/api/purchases` | List imported purchase invoices with pagination (`skip`, `limit`, `supplier_name`) | `200 OK` |
| `GET` | `/api/purchases/{invoice_id}` | Retrieve an imported purchase invoice and its line items | `200 OK` / `404` |

### Key Pharmacy & Reliability Rules
- **Unmatched Medicines:** Never auto-created during preview or confirm; flagged cleanly in `unmatched_medicines`.
- **Free Scheme Quantities:** Physical stock increases by `quantity + free_quantity`, while `line_amount` is calculated strictly with `Decimal` (`ROUND_HALF_UP`) on paid `quantity * purchase_price * (1 + gst_percent / 100)`.
- **Atomic Rollback:** If any line fails validation or ledger posting during `confirm`, the entire invoice, all lines, any new batch, and all stock changes roll back together.
- **Duplicate Protection:** Enforced on `canonical_invoice_key` (`supplier_name + invoice_number`), `idempotency_key` (body or `Idempotency-Key` header), and CSV `file_checksum` (SHA-256).

### Windows PowerShell Examples

```powershell
# 1. Stage A: Preview a purchase invoice CSV (PowerShell curl.exe)
curl.exe -s -X POST "http://127.0.0.1:8000/api/purchases/import/preview" `
  -F "file=@backend/samples/purchase_invoice_sample.csv;type=text/csv"

# 2. Stage B: Confirm import using JSON payload returned in preview.confirm_payload
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/purchases/import/confirm" `
  -ContentType "application/json" `
  -Body '{
    "supplier_name": "Apex Pharma Distributors",
    "invoice_number": "INV-2026-1001",
    "invoice_date": "2026-11-27",
    "idempotency_key": "purchase-import-demo-1001",
    "lines": [
      {
        "line_number": 1,
        "medicine_id": 1,
        "batch_number": "DOLO-2026-A1",
        "expiry_date": "2028-11-27",
        "quantity": 100,
        "free_quantity": 10,
        "purchase_price": "22.50",
        "mrp": "32.00",
        "gst_percent": "12.00"
      }
    ]
  }'

# 3. List imported invoices
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/purchases?skip=0&limit=20"
```

#### Example Preview Response (`POST /api/purchases/import/preview` — `200 OK`)
```json
{
  "can_import": true,
  "supplier_name": "Apex Pharma Distributors",
  "invoice_number": "INV-2026-1001",
  "invoice_date": "2026-11-27",
  "source_filename": "purchase_invoice_sample.csv",
  "file_checksum": "3f8c...",
  "suggested_idempotency_key": "purchase-import-3f8c...",
  "is_duplicate_invoice": false,
  "is_duplicate_file": false,
  "total_rows": 2,
  "valid_rows": 2,
  "error_rows": 0,
  "total_quantity": 150,
  "total_free_quantity": 10,
  "total_units_to_add": 160,
  "total_invoice_amount": "6328.00",
  "errors": [],
  "warnings": [],
  "unmatched_medicines": [],
  "rows": [
    {
      "row_number": 1,
      "medicine_name": "Paracetamol 650mg",
      "brand_name": "Dolo 650",
      "matched_medicine_id": 1,
      "match_status": "matched",
      "batch_number": "DOLO-2026-A1",
      "batch_action": "create_new",
      "quantity": 100,
      "free_quantity": 10,
      "total_units_to_add": 110,
      "purchase_price": "22.50",
      "mrp": "32.00",
      "gst_percent": "12.00",
      "line_amount": "2520.00",
      "errors": [],
      "warnings": []
    }
  ]
}
```

#### Example Confirm Response (`POST /api/purchases/import/confirm` — `201 Created`)
```json
{
  "id": 1,
  "supplier_name": "Apex Pharma Distributors",
  "supplier_invoice_number": "INV-2026-1001",
  "invoice_date": "2026-11-27",
  "import_status": "IMPORTED",
  "total_invoice_amount": "2520.00",
  "idempotency_key": "purchase-import-demo-1001",
  "lines": [
    {
      "id": 1,
      "line_number": 1,
      "medicine_id": 1,
      "medicine_name": "Paracetamol 650mg",
      "brand_name": "Dolo 650",
      "batch_id": 1,
      "batch_number": "DOLO-2026-A1",
      "expiry_date": "2028-11-27",
      "quantity_purchased": 100,
      "free_quantity": 10,
      "total_units_received": 110,
      "purchase_price": "22.50",
      "mrp": "32.00",
      "gst_percent": "12.00",
      "line_amount": "2520.00"
    }
  ]
}
```

---

## 🛒 Phase 2: Sales / POS CSV Import & FEFO Allocation (`/api/sales`)

Imports daily pharmacy billing / POS sales exports using a two-stage workflow (**Preview → Confirm**) with automatic **FEFO (First Expiry, First Out)** batch allocation, strict expired-batch exclusion, atomic per-invoice processing, compensating cancellation reversals, and customer returns referencing original sales.

### Standard UTF-8 Sales CSV Format
Template & sample files:
- Template: `backend/samples/sales_invoice_template.csv` (or `GET /api/sales/import/template`)
- Sample valid export: `backend/samples/sales_invoice_sample.csv` (or `GET /api/sales/import/sample`)

| Column | Required | Format / Rule |
|---|---|---|
| `invoice_number` | Yes | POS invoice identifier (unique across completed/cancelled sales) |
| `invoice_date` | Yes | `YYYY-MM-DD` or `YYYY-MM-DD HH:MM:SS` |
| `medicine_name` | Yes | Matched against Medicine Master (`canonical_key`) |
| `brand_name` | Optional | Recommended when multiple brands share a formulation name |
| `quantity` | Yes | Quantity sold (integer `> 0`) |
| `selling_price` | Yes | Unit selling price (`Decimal >= 0.00`) |
| `discount` | Optional | Line monetary discount (`Decimal >= 0.00`, `<= quantity * selling_price`, default `0.00`) |
| `gst_percent` | Optional | GST percentage (`Decimal 0.00–100.00`, default `0.00`) |
| `customer_reference` | Optional | Optional patient/customer reference |
| `import_source` | Optional | Billing counter/source (default `CSV_IMPORT`) |
| `status` | Optional | `COMPLETED` (default) or `CANCELLED` / `VOID` (cancelled bills are excluded from import) |

### Sales Endpoints

| Method | Endpoint | Description | Status Codes |
|---|---|---|---|
| `GET` | `/api/sales/import/template` | Download empty standard sales CSV template | `200 OK` |
| `GET` | `/api/sales/import/sample` | Download sample valid sales CSV export | `200 OK` |
| `POST` | `/api/sales/import/preview` | **Stage A:** Validate CSV, match Medicine Master, simulate FEFO allocation excluding expired batches, detect duplicates/cancelled bills, and return `confirm_payload` without DB changes | `200 OK` / `413` / `422` |
| `POST` | `/api/sales/import/confirm` | **Stage B:** Atomically allocate FEFO batches, post `SALE` ledger movements, and persist `SalesInvoice`, `SalesInvoiceLine`, and `SalesBatchAllocation` rows | `201 Created` / `409` / `422` |
| `GET` | `/api/sales` | List sales invoices with pagination and `import_status` / date filters | `200 OK` |
| `GET` | `/api/sales/{invoice_id}` | Retrieve a single sales invoice with lines and FEFO batch allocations | `200 OK` / `404` |
| `POST` | `/api/sales/{invoice_id}/cancel` | Cancel a `COMPLETED` invoice and post compensating `ADJUSTMENT` (`SALE_CANCELLATION`) ledger reversals for every allocated batch | `200 OK` / `404` / `409` |
| `POST` | `/api/sales/{invoice_id}/return` | Record a customer `RETURN` transaction referencing the original `SalesInvoice` (`reference_type="SALES_INVOICE"`) | `201 Created` / `404` / `409` / `422` |

### Cancelled Invoices vs. Customer Returns
- **Cancelled Bills in CSV:** Rows marked `CANCELLED` or `VOID` are flagged in `cancelled_invoices` during preview and excluded from `confirm_payload` (never imported as completed sales). Direct confirmation of `status="CANCELLED"` is rejected (`422`).
- **Post-Import Sales Cancellation (`POST /api/sales/{id}/cancel`):** Marks the invoice `CANCELLED`, preserves the original invoice and `SALE` ledger entries for audit history, restores stock to the exact allocated batches via compensating `ADJUSTMENT` (`reference_type="SALE_CANCELLATION"`) ledger entries, and rejects duplicate reversals (`409`).
- **Customer Returns (`POST /api/sales/{id}/return`):** Uses `TransactionType.RETURN` referencing the original `SalesInvoice` (`reference_type="SALES_INVOICE"`, `reference_id=str(invoice_id)`), enforces that cumulative returns do not exceed sold batch allocations, and disallows returns against cancelled invoices.

### Windows PowerShell Examples

```powershell
# 1. Stage A: Preview a POS sales CSV
curl.exe -s -X POST "http://127.0.0.1:8000/api/sales/import/preview" `
  -F "file=@backend/samples/sales_invoice_sample.csv;type=text/csv"

# 2. Stage B: Confirm sales import
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/sales/import/confirm" `
  -ContentType "application/json" `
  -Body '{
    "invoices": [
      {
        "invoice_number": "POS-2026-5001",
        "invoice_datetime": "2026-11-27T10:15:00",
        "customer_reference": "WALKIN-01",
        "import_source": "MARG_POS_1",
        "lines": [
          {
            "medicine_id": 1,
            "quantity": 2,
            "selling_price": "32.00",
            "discount": "0.00",
            "gst_percent": "12.00"
          }
        ]
      }
    ]
  }'

# 3. Cancel an imported sales invoice and reverse stock via compensating ledger entries
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/sales/1/cancel" `
  -ContentType "application/json" `
  -Body '{"reason": "Customer cancelled order at counter"}'

# 4. Record a customer return referencing an original completed sale
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/sales/1/return" `
  -ContentType "application/json" `
  -Body '{"medicine_id": 1, "quantity": 1, "notes": "Unopened strip returned"}'
```

---

## 🛡️ Phase 4: Pharmacy Risk Detection Engine (`/api/risks`)

Read-only, deterministic risk evaluation engine powered directly by `Medicine`, `Batch`, and `InventoryTransaction` records (`backend/app/services/risk_engine.py`). It never modifies stock, never uses ML/black-box guesses, and never labels inventory activity as theft or fraud.

### Detected Categories & Deterministic Scoring (`0–100`)

| Category | Scope & Evaluation Rule | Severity Thresholds |
| :--- | :--- | :--- |
| **`EXPIRY`** | Evaluates each batch with `current_stock > 0` expiring within `expiry_days` (default `90`). Uses the tightest bucket per batch (`<=0`, `<=30`, `<=60`, `<=90` days) to emit a single `EXPIRY-BATCH-{batch_id}` alert. Financial impact = `current_stock * purchase_price`. | `>= 85`: `CRITICAL`<br>`65–84`: `HIGH`<br>`40–64`: `MEDIUM`<br>`1–39`: `LOW` |
| **`LOW_STOCK`** | Active medicines with `reorder_level > 0` whose usable (non-expired) `available_stock < reorder_level`. Zero usable stock scores `92` (`CRITICAL`); higher deficit ratios increase score and impact is valued using average batch purchase price. | Same scale |
| **`STOCKOUT`** | Net 30-day `SALE` velocity (`(SALE - SALE_CANCELLATION) / 30`) vs usable `available_stock`. Requires at least `2` `SALE` transactions and `net_sold_units > 0` in the lookback window; otherwise records an explicit entry in `insufficient_data_items` instead of guessing. | Same scale |
| **`DEAD_STOCK`** | Active medicines with `available_stock > 0` and no `SALE` transactions for `>= 30`, `>= 60`, or `>= 90` days (honoring `dead_stock_days`, default `30`), checked against earliest purchase/batch acquisition date so newly stocked medicines are not falsely flagged. | Same scale |
| **`ABNORMAL_MOVEMENT`** | Flags multiple (`>= 3`) manual `ADJUSTMENT` entries (excluding `SALE_CANCELLATION`), large single adjustments (`>= 20` units or `>= 25%` of pre-transaction stock), large `SALE`/`EXPIRY` reductions, or oscillating `+`/`-` adjustments on the same batch — always framed neutrally for audit verification. | Same scale |

### Risk Endpoints & Sample Calls (Windows PowerShell)

```powershell
# 1. List active risks (optional filters: category, severity, medicine_id, start_date, end_date, expiry_days, dead_stock_days)
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/risks?severity=CRITICAL"

# 2. Fetch dashboard summary KPIs and insufficient-data notices
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/risks/summary"

# 3. Inspect a single deterministic risk item by ID
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/risks/EXPIRY-BATCH-1"
```

Sample dataset scenarios for testing all 5 categories are documented in `backend/samples/risk_sample_data.json`.

---

## 📈 Phase 5: Medicine Demand Forecasting Engine (`/api/forecasts`)

Read-only, explainable statistical forecasting (`backend/app/services/forecast_engine.py`) built from actual imported POS `SalesInvoice` dates (`import_status == 'COMPLETED'`) and `InventoryTransaction` (`SALE`) history. Formal walk-forward historical backtesting has **not** been executed in this phase (`backtesting_performed: false`).

### Methods, Missing Data & Reliability Rules
- **Statistical Baselines:** Simple Moving Average (`MOVING_AVERAGE`), Linearly Weighted Moving Average (`WEIGHTED_MOVING_AVERAGE`), and Simple Exponential Smoothing (`EXPONENTIAL_SMOOTHING`, `alpha = 0.30` regular / `0.25` intermittent) with Mon–Sun day-of-week normalization when `>= 14` observed days exist.
- **Missing Dates & Pre-Stock Exclusion:** Pre-stock days and store-wide interior blackout gaps (`>= 5` consecutive days with zero store-wide sales) are excluded from the observed denominator rather than treated as zero sales.
- **Spike Winsorization:** Isolated single-day surges (`>= 10` units and `>= 3x` median/mean baseline) are flagged in `abnormal_spikes` and winsorized before forecasting.
- **Documented Reliability Tiers:** `INSUFFICIENT` (`< 3` sale days or `< 7` observed days — forecast withheld), `HIGH` (`>= 21` observed days, `>= 12` sale days, `>= 80%` coverage, `CV < 0.75`), `MEDIUM` (`>= 14` observed days, `>= 6` sale days, `>= 50%` coverage), and `LOW` (all other forecastable series).

### Forecast Endpoints (Windows PowerShell)

```powershell
# 1. List 15-day forecasts sorted by highest expected demand
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/forecasts?forecast_period=15&sort_by=expected_demand"

# 2. Fetch summary KPIs across reliability tiers and horizons
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/forecasts/summary?forecast_period=30"

# 3. Inspect single medicine forecast & time series
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/forecasts/1?forecast_period=7&method=AUTO"
```

Sample scenarios are documented in `backend/samples/forecast_sample_data.json`.

---

## 🛒 Phase 6: Intelligent Purchase Recommendation Engine (`/api/purchase-recommendations`)

Advisory replenishment proposal engine (`backend/app/services/purchase_recommendations.py`) combining usable non-expired batch stock, unconsumable near-expiry adjustments, incoming `PENDING` purchase orders, statistical demand forecasts, supplier lead time, and risk flags. **Never places automated orders or mutates inventory.**

### Replenishment Formulas & Rules
- **Safety Stock:** `average_daily_demand * safety_stock_days` (default `3` days).
- **Reorder Point (ROP):** `max((average_daily_demand * supplier_lead_time_days) + Safety Stock, medicine.reorder_level)`. When `medicine.supplier_lead_time_days` is unset, applies configurable `default_lead_time_days` (default `3`) and sets `lead_time_is_default = true`.
- **Target Stock:** `Expected Demand + Safety Stock`, capped at `medicine.max_stock_level` when configured.
- **Effective Available Stock:** `(current_usable_stock - likely_to_expire_units) + incoming_pending_po_stock` (strictly excludes expired batches).
- **Suggested Quantity:** `max(0, Target Stock - Effective Stock)` rounded up to `medicine.pack_size`; suppressed (`0`) for inactive SKUs, dead stock, overstock, or zero demand, and withheld (`REVIEW_DATA`) on insufficient sales history unless a manual `reorder_level` threshold deficit triggers replenishment.

### Endpoints (Windows PowerShell)

```powershell
# 1. List 15-day purchase recommendations (configurable lead time & safety stock defaults)
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/purchase-recommendations?planning_horizon_days=15&default_lead_time_days=3&safety_stock_days=3"

# 2. Fetch replenishment KPIs & estimated spend summary
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/purchase-recommendations/summary"

# 3. Inspect single-medicine calculation breakdown
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/purchase-recommendations/1"
```

Sample scenarios are in `backend/samples/purchase_recommendation_sample_data.json` and migration `0007_medicine_planning_fields` adds optional `max_stock_level`, `pack_size`, `supplier_lead_time_days`, and `preferred_supplier` columns on `medicines`.

---

## 🩺 Phase 7: Controlled Pilot Onboarding, Reconciliation & Readiness

- **Pilot Onboarding (`/api/onboarding/template`, `/api/onboarding/preview`, `/api/onboarding/confirm`):** Supports UTF-8 CSV and `.xlsx` workbooks (`backend/app/services/onboarding.py`) to import Medicine Master, batch numbers, expiry dates, suppliers, and `OPENING_STOCK` ledger rows with explicit summary counts (`total_records`, `successfully_imported_records`, `rejected_records`, `duplicate_records`, `missing_information_records`).
- **Inventory Reconciliation (`/api/reconciliation`, `/api/reconciliation/physical-compare`, `/api/reconciliation/adjust`):** Compares opening, purchases, returns, sales, expiry write-offs, and adjustments against `Batch.current_stock` without hiding discrepancies; records verified fixes strictly as auditable `ADJUSTMENT` ledger transactions with mandatory reasons.
- **MySQL Pilot Backup Script:** `backend/scripts/backup_mysql.ps1` runs `mysqldump` using `backend/.env` credentials and writes a SHA-256 checksum alongside each `.sql` snapshot.
- **Readiness Report:** See `docs/PILOT_READINESS_REPORT.md` for full module audit, security blockers, and pilot launch checklist.

---

## 🗄️ Database Schema Evolution & Alembic Migrations

MedStock AI uses **Alembic** to manage database schema evolution safely across development and production environments.

### Migration Revisions:
1. `0001_create_medicines`: Initial schema establishing the `medicines` catalog table.
2. `0002_add_canonical_key`: Upgrades existing databases to add `canonical_key VARCHAR(512)`:
   - **Duplicate Safety Check:** Prior to schema alteration, inspects table for colliding rows. If pre-existing duplicate medicines are detected, the migration **aborts safely with a detailed `RuntimeError`** without deleting, modifying, or losing any records.
   - **Backfill:** Automatically computes and populates `f"{lower(name)}||{lower(brand)}"` for existing rows, then alters the column to `NOT NULL` with a `UNIQUE` index.
3. `0003_create_batches`: Creates the `batches` table with foreign-key constraint to `medicines.id`, check constraints, and unique compound index `canonical_batch_key`.
4. `0004_inventory_transactions`: Creates the append-only `inventory_transactions` table with foreign keys to `medicines.id` and `batches.id`, check constraints (`chk_inv_tx_type`, `chk_inv_tx_quantity_nonzero`, `chk_inv_tx_non_adj_positive`, `chk_inv_tx_stock_before_non_negative`, `chk_inv_tx_stock_after_non_negative`), unique `idempotency_key` index, and composite `(medicine_id, created_at)` / `(batch_id, created_at)` indexes.
   - **Existing Batch Preservation (No Stock Duplication):** Existing `batches` rows and their `current_stock` values are preserved untouched. For any pre-existing batch with `current_stock > 0` and no existing ledger entry, the migration seeds a single baseline `PURCHASE` row (`reference_type="LEGACY_BATCH_BASELINE"`, `stock_before=0`, `stock_after=current_stock`, `idempotency_key="batch-opening-{batch_id}"`) without modifying or re-adding `batches.current_stock`. Batches with `current_stock == 0` remain untouched with no baseline entry.
5. `0005_purchase_invoices`: Creates `purchase_invoices` and `purchase_invoice_lines` tables with `Numeric(12, 2)` / `Numeric(10, 2)` / `Numeric(5, 2)` monetary columns, `canonical_invoice_key`, `idempotency_key`, `file_checksum` unique indexes, and foreign keys to `medicines.id` and `batches.id`.
6. `0006_sales_invoices`: Creates `sales_invoices`, `sales_invoice_lines`, and `sales_batch_allocations` tables linking POS sales lines to FEFO-allocated `batches` and `inventory_transactions`, plus cancellation and reversal audit columns.

### Running Migrations (Windows PowerShell):
```powershell
# Option A: From backend/ directory with activated virtual environment
cd backend
.\venv\Scripts\Activate.ps1
alembic current
alembic upgrade head

# Option B: Directly from project root without activating venv
$env:PYTHONPATH="backend"
.\backend\venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
.\backend\venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
```

Automatic startup initialization via `init_db()` executes Alembic migrations programmatically to ensure both fresh setups and existing development instances are safely up-to-date.

---

## 🔒 Reliability & Hardening Protections

### 1. Robust Medicine & Batch PATCH Validation
- **Non-nullable Field Protection:** Explicit `null` values for `medicine_name`, `unit`, `reorder_level`, `is_active`, `expiry_date`, `purchase_price`, or `mrp` are rejected with HTTP `422 Unprocessable Entity` before reaching the database.
- **Partial Update Flexibility:** Fields omitted from the PATCH payload are untouched (partial updates).
- **Clearing Optional Fields:** Explicit `null` values are permitted for optional fields (`brand_name`, `generic_name`, `category`, `supplier_name`, `storage_location`) allowing users to deliberately clear these fields.

### 2. Database-Level Duplicate Protection
- Uniqueness is validated at two tiers:
  1. **Application Query Level:** Case-insensitive check before write.
  2. **Database Engine Level:** A normalized `canonical_key` on medicines and `canonical_batch_key` on batches enforced via unique indexes.

### 3. Safe Exception Handling & Credential Masking
- **Client Safety:** Unhandled exceptions caught by the global error handler return a generic message `{"detail": "Internal server error. Please try again later."}` with status 500. Raw tracebacks, internal database schemas, and credentials are never exposed to clients.
- **Diagnostic Logging:** The server logs full diagnostic traces with all MySQL passwords and connection strings automatically masked via `sanitize_error()`.

---

## 🧪 Running Automated Tests

Run the full pytest suite (health, medicines, batches, ledger transactions, and migrations) in Windows PowerShell:
```powershell
# From project root:
$env:PYTHONPATH="backend"
.\backend\venv\Scripts\python.exe -m pytest backend/tests -v

# Run only Phase 4 transaction ledger tests:
.\backend\venv\Scripts\python.exe -m pytest backend/tests/test_transactions.py -v

# Run only Phase 2 Step 5 purchase invoice CSV import tests:
.\backend\venv\Scripts\python.exe -m pytest backend/tests/test_purchase_imports.py -v

# Run only Sales / POS CSV import & FEFO reversal tests:
.\backend\venv\Scripts\python.exe -m pytest backend/tests/test_sales_imports.py -v

# Run only Phase 4 Risk Detection Engine tests:
.\backend\venv\Scripts\python.exe -m pytest backend/tests/test_risks.py -v

# Run only Phase 5 Demand Forecasting Engine tests:
.\backend\venv\Scripts\python.exe -m pytest backend/tests/test_forecasts.py -v

# Run only Alembic migration tests:
.\backend\venv\Scripts\python.exe -m pytest backend/tests/test_migrations.py -v

# Or from backend/ directory with activated venv:
cd backend
.\venv\Scripts\Activate.ps1
pytest tests -v
```

### Test Isolation Architecture
- **Isolated SQLite In-Memory Database:** All unit and integration tests (`backend/tests/`) run using an isolated in-memory SQLite database (`sqlite:///:memory:`) with SQLAlchemy's `StaticPool`. This guarantees tests run deterministically and safely without mutating or requiring access to live database instances.
- **Live Database Health Probe:** The `GET /api/health/db` endpoint specifically probes the live configured **MySQL database** (`127.0.0.1:3306`). If the local MySQL server is unavailable or credentials are unconfigured, it returns HTTP 200 with `status: "degraded"` and diagnostic details without throwing unhandled exceptions.

The test suite covers:
- **Pharmacy Risk Detection Engine (`test_risks.py`):** Empty inventory baseline, expired/30d/60d/90d expiry buckets with cost valuation and duplicate-alert prevention, low stock calculation excluding expired units, stockout velocity vs insufficient sales history notices, dead stock 30/60/90-day inactivity detection honoring stock age, abnormal adjustment/oscillation detection without theft labels and without mutating stock, and filter/date-range validation.
- **Sales / POS CSV Import (`test_sales_imports.py`):** Two-stage preview & confirm flow, multi-medicine invoices, FEFO batch allocation spanning multiple batches, expired batch exclusion, insufficient stock rejection, duplicate invoice & duplicate confirm prevention, cancelled bills excluded from CSV import, compensating `SALE_CANCELLATION` reversals with duplicate reversal prevention, customer `RETURN` transactions referencing original sales, atomic rollback, and CSV template/sample downloads.
- **Purchase Invoice CSV Import (`test_purchase_imports.py`):** Two-stage preview & confirm flow, multi-medicine/multi-batch imports, existing batch stock increases via ledger across multiple invoices, unmatched medicine detection (without auto-creation), invalid expiry/quantities/prices/headers/UTF-8/upload-size/duplicate-row errors, duplicate invoice & duplicate confirm idempotency rejections, free scheme quantity handling with `Decimal` totals, optional `expected_line_amount`/`expected_total_amount` mismatch rollback, atomic rollback when one line fails, and CSV template/sample downloads.
- **Inventory Transaction Ledger (`test_transactions.py`):** Opening stock integration on batch creation, `PURCHASE` / `SALE` / `RETURN` / `EXPIRY` / signed `ADJUSTMENT` flows, insufficient stock rejection, invalid quantities, nonexistent batches, mismatched `medicine_id`/`batch_id`, duplicate `idempotency_key` protection (body and `Idempotency-Key` header), atomic rollback on ledger or batch creation failure, append-only enforcement (HTTP 405 & ORM mutation/deletion blocks), filtering & pagination, and medicine/batch stock views.
- **Alembic Migrations (`test_migrations.py`):** Clean upgrade to head (`0006_sales_invoices`), legacy `canonical_key` backfill, aborting safely on pre-existing medicine duplicates, and preserving legacy `batches.current_stock` without stock duplication when upgrading from `0003_create_batches`.
- **Batch API (`test_batches.py`):** Batch creation, missing medicine 404, duplicate batch 409, validation, expiry status boundaries, FEFO sorting, metadata PATCH, stock tampering 422 protection, and SQL-level `canonical_batch_key` uniqueness.
- **Medicine Master & System Health (`test_medicines.py`, `test_health.py`):** Root, health, MySQL probe, credential masking, CORS allowlisting, and full Medicine Master CRUD endpoints.


