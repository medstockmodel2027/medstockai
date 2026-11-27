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
│       └── 0005_create_purchase_invoices_tables.py
├── app/
│   ├── __init__.py               # Package metadata and version (v0.1.0)
│   ├── main.py                   # FastAPI app factory, CORS, exception handlers, lifespan
│   ├── api/
│   │   ├── __init__.py
│   │   ├── router.py             # Root API router aggregator (/api)
│   │   └── routes/
│   │       ├── __init__.py
│   │       ├── batches.py        # Batch & expiry endpoints + batch stock summary
│   │       ├── health.py         # GET /api/health and GET /api/health/db
│   │       ├── medicines.py      # Medicine Master CRUD + medicine stock summary
│   │       ├── purchases.py      # Purchase Invoice CSV preview, confirm, & template endpoints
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
│   │   └── purchase.py           # SQLAlchemy PurchaseInvoice & PurchaseInvoiceLine models
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── batch.py              # Batch request/response schemas
│   │   ├── health.py             # Health response schemas
│   │   ├── medicine.py           # Medicine Master request/response schemas
│   │   ├── purchase.py           # Purchase CSV preview, confirm, & invoice response schemas
│   │   └── transaction.py        # Ledger transaction & stock summary schemas
│   └── services/
│       ├── __init__.py
│       ├── ledger.py             # Atomic stock locking, validation, and ledger posting
│       └── purchase_import.py    # Two-stage CSV preview validation & atomic import confirmation
├── samples/
│   ├── purchase_invoice_sample.csv    # Sample valid multi-line purchase invoice CSV
│   └── purchase_invoice_template.csv  # Standard UTF-8 CSV header template
├── tests/
│   ├── __init__.py
│   ├── test_batches.py           # Batch registration, FEFO, expiry, & immutability tests
│   ├── test_health.py            # Unit & integration tests for health, CORS, & credential masking
│   ├── test_medicines.py         # Medicine Master CRUD, validation, & duplicate tests
│   ├── test_migrations.py        # Alembic upgrade, backfill, & legacy batch preservation tests
│   ├── test_purchase_imports.py  # Purchase CSV preview, confirm, free qty, idempotency, & rollback tests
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
- **Purchase Invoice CSV Import (`test_purchase_imports.py`):** Two-stage preview & confirm flow, multi-medicine/multi-batch imports, existing batch stock increases via ledger across multiple invoices, unmatched medicine detection (without auto-creation), invalid expiry/quantities/prices/headers/UTF-8/upload-size/duplicate-row errors, duplicate invoice & duplicate confirm idempotency rejections, free scheme quantity handling with `Decimal` totals, atomic rollback when one line fails, and CSV template/sample downloads.
- **Inventory Transaction Ledger (`test_transactions.py`):** Opening stock integration on batch creation, `PURCHASE` / `SALE` / `RETURN` / `EXPIRY` / signed `ADJUSTMENT` flows, insufficient stock rejection, invalid quantities, nonexistent batches, mismatched `medicine_id`/`batch_id`, duplicate `idempotency_key` protection (body and `Idempotency-Key` header), atomic rollback on ledger or batch creation failure, append-only enforcement (HTTP 405 & ORM mutation/deletion blocks), filtering & pagination, and medicine/batch stock views.
- **Alembic Migrations (`test_migrations.py`):** Clean upgrade to head (`0005_purchase_invoices`), legacy `canonical_key` backfill, aborting safely on pre-existing medicine duplicates, and preserving legacy `batches.current_stock` without stock duplication when upgrading from `0003_create_batches`.
- **Batch API (`test_batches.py`):** Batch creation, missing medicine 404, duplicate batch 409, validation, expiry status boundaries, FEFO sorting, metadata PATCH, stock tampering 422 protection, and SQL-level `canonical_batch_key` uniqueness.
- **Medicine Master & System Health (`test_medicines.py`, `test_health.py`):** Root, health, MySQL probe, credential masking, CORS allowlisting, and full Medicine Master CRUD endpoints.


