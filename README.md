# MedStock AI — Type C Pharmacy Dashboard (Phase 1)

MedStock AI is an intelligent inventory forecasting, stockout risk mitigation, and purchase recommendation web application purpose-built for **Type C retail pharmacies** that already use digital billing software (such as Marg ERP 9+, Tally Prime, or Vyapar).

---

## 🚀 Key Features

### 1. Dashboard
- **5 High-Visibility KPI Cards:**
  - **Total Medicines** (Active SKUs in dispensary)
  - **Total Stock Units** (Strips, bottles, vials, and canisters)
  - **Low-Stock Medicines** (Items crossing reorder levels with critical alarms)
  - **Batches Nearing Expiry** (Batches expiring within configured horizon)
  - **Inventory Valuation** (Total capital tied in current inventory in ₹)
- **Historical Sales & Velocity Trend:** Interactive [Recharts](https://recharts.org) area chart showing daily gross sales, units dispensed, and antibiotic surge patterns with 7d / 14d / 30d views.
- **Critical Stockout-Risk List:** Priority medicines projected to run out before next distributor shipment.
- **Near-Expiry Risk List:** Batches nearing expiry with capital value and distributor return eligibility flags.
- **Recent Import Activity:** Live Marg ERP sync health and latest purchase bill feeds.

### 2. Master Inventory Management
- **Search & Multi-Filter Engine:** Instant filtering by medicine name, generic salt, batch number, category, stock status (Low Stock, Healthy, Out of Stock), and expiry window (<60 days).
- **Batch Inspection Modal:** Detailed view of all batches under each SKU, including rack/shelf locations (e.g., `Rack A-02`), cost vs. MRP, days to expiry, and return eligibility.
- **Physical Audit Adjustments:** Fast stock verification drawer to reconcile physical dispensary shelf counts against digital ledger numbers.

### 3. Purchase Bill Ingestion
- Ingest distributor purchase invoices (Marg ERP 9+, Tally Prime, Vyapar formats).
- Line item drilldown with free schemes (e.g., 10+1), GST rates, batch auto-registration, and total procurement spend analytics.
- **Simulate Bill Import:** Interactive modal to simulate importing new distributor shipments with instant stock restocking.

### 4. Retail Sales & POS Ingestion
- Real-time billing data synchronization monitor for Marg ERP POS counters #1 & #2.
- Session logs detailing daily customer invoices, total revenue, units dispensed, and tax collected.
- **Discrepancy Reconciliation:** Automated detection and audit resolution for cancelled bills or drawer variances.
- **Simulate Live POS Sync:** One-click trigger that simulates incoming sales bills, recalculates daily velocity, and emits toast feedback.

### 5. AI Demand Forecasting Engine
- **Demonstration Forecaster:** Clearly labeled simulation models for retail planning previews.
- **Interactive Forward Curve:** 14-day forward projections plotted with 95% upper and lower confidence intervals.
- **Epidemiological & Seasonal Surge Detection:** Automatically flags viral illness waves, monsoonal antibiotic spikes, and chronic steady refills.
- **Model Transparency:** Displays simulated MAPE (4.8%) and confidence ratings.

### 6. Risk Center & Capital Protection
- **Stockout Threat Hub:** Ranks SKUs by days of supply left, daily depletion velocity, and projected revenue loss.
- **Expiry Waste Hub:** Tracks expiring batches, capital at risk, and distributor credit memo eligibility windows.
- **One-Click Mitigations:** Generate Distributor Return Notes before cut-off dates or apply 15% clearance promotional tags.

### 7. Smart Purchase Recommendations & Auto-PO
- AI replenishment proposals calculated from consumption rate, safety stock buffers, and supplier lead times.
- Bulk and individual checkbox selection with editable order quantities.
- **Floating Order Summary Bar:** Real-time calculation of total order spend and item count.
- **Purchase Order Draft Preview:** Formatted, print-ready Purchase Order (PO) document with pharmacy drug license numbers, GSTIN, distributor billing terms, and tax breakdown.

### 8. Pharmacy Settings & State Export
- Dispensary profile: Pharmacy Name, Branch, Drug License No. (DL-20B/21B), GSTIN, and Registered Pharmacist details.
- Configurable risk thresholds: Low stock days-of-supply horizon and near-expiry warning windows (30/60/90 days).
- **JSON State Exporter:** Export complete application state to JSON to facilitate migration to Phase 2 FastAPI + MySQL endpoints.
- Demo data reset button to restore default demonstration state at any time.

---

## 🛠️ Technology Stack

- **Framework:** React 19 + TypeScript
- **Bundler:** Vite
- **Styling:** Tailwind CSS (Modern healthcare SaaS design: light background, dark navy text `#0f172a`, emerald accents `#059669`)
- **Charts:** Recharts
- **Icons:** Lucide React
- **Architecture:** Modular components separated into `/types`, `/data`, `/context`, `/components/layout`, `/components/common`, and `/components/pages` for seamless Phase 2 backend integration.

---

## 💻 How to Run Locally

### Prerequisites
- Node.js (v18+ recommended)
- Python 3.10+ (Python 3.12 verified)
- MySQL 8.0 Server (running locally on port 3306)

### 1. Frontend Setup & Execution (Phase 3 — FastAPI Connected)
```powershell
# Install frontend dependencies
npm install

# Configure API base URL (optional in dev; defaults to http://localhost:8000)
cp .env.example .env

# Start Vite development server (keep FastAPI running on port 8000)
npm run dev
# Accessible at: http://localhost:5173/

# Verify production build
npm run build
```

### 2. Backend Setup & Execution (Phase 2 — MySQL)
```powershell
# Navigate to backend directory
cd backend

# Create & activate virtual environment (Windows PowerShell)
python -m venv venv
.\venv\Scripts\Activate.ps1

# Install backend dependencies (FastAPI, SQLAlchemy, PyMySQL, etc.)
pip install -r requirements.txt

# Configure environment credentials (edit with your local MySQL password)
cp .env.example .env

# Run backend development server
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
# Accessible at: http://127.0.0.1:8000/
# Interactive Swagger Docs: http://127.0.0.1:8000/docs
# API Health Check: http://127.0.0.1:8000/api/health
# MySQL Database Health Check: http://127.0.0.1:8000/api/health/db
# Medicine & Batch APIs: http://127.0.0.1:8000/api/medicines | /api/batches
# Ledger & Import APIs: /api/transactions | /api/purchases | /api/sales
```

### 3. Running Database Migrations (Alembic)
```powershell
$env:PYTHONPATH="backend"
.\backend\venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
```

### 4. Running Backend Automated Tests
```powershell
$env:PYTHONPATH="backend"
.\backend\venv\Scripts\python.exe -m pytest backend/tests -v
```

> **Testing & Database Isolation:**
> - **Isolated SQLite In-Memory Database:** All 70 automated backend tests (`backend/tests/`) run using an in-memory SQLite database (`sqlite:///:memory:`) with SQLAlchemy `StaticPool`. This ensures tests run deterministically and fast without touching or mutating live databases.
> - **Live MySQL Database Health Probe:** The `GET /api/health/db` endpoint probes the real configured local MySQL server (`127.0.0.1:3306`). If credentials are not yet configured in `backend/.env`, it safely returns status `degraded` without crashing.

---

## 🔒 Reliability & Hardening Protections
- **Medicine & Batch PATCH Validation:** Rejects explicit `null` values on non-nullable fields (`medicine_name`, `unit`, `reorder_level`, `is_active`, `expiry_date`, `purchase_price`, `mrp`) with HTTP `422 Unprocessable Entity` while preserving legitimate partial updates. Allows setting optional fields (`brand_name`, `generic_name`, `category`, `supplier_name`, `storage_location`) to `null`.
- **Database-Level Duplicate Protection:** Enforces uniqueness across both MySQL and SQLite using normalized `canonical_key` (`<clean_name>||<clean_brand>`), `canonical_batch_key` (`<medicine_id>||<clean_batch>`), and invoice canonical/idempotency keys, preventing duplicate inserts without data deletion or overwrites.
- **Stock Immutability:** Batch `current_stock` and `quantity_received` are protected against arbitrary changes via PATCH; all movements are recorded atomically through the append-only Inventory Transaction Ledger (`/api/transactions`).
- **Safe Exception Handling:** API clients receive a generic `{"detail": "Internal server error. Please try again later."}` on unhandled 500 errors, while full diagnostic error logs sanitize and mask database passwords and connection URIs.

---

## 🔬 Demonstration & Phase Status
- **Phase 1 (Frontend):** Type C Pharmacy Dashboard with interactive mock data engine, full inventory ledger tracking, and Recharts analytics.
- **Phase 2, Step 1 (Backend Foundation - MySQL):** FastAPI service with SQLAlchemy 2.x and PyMySQL connection pooling, CORS allowlist for Vite frontend, Pydantic schemas, password-sanitized error handling, `GET /api/health` for API health, and `GET /api/health/db` for live local MySQL probe diagnostics.
- **Phase 2, Step 2 (Medicine Master API):** Full CRUD REST API (`/api/medicines`) backed by SQLAlchemy `Medicine` model, Pydantic validation schemas, pagination, multi-field search, duplicate name/brand conflict prevention, and soft-deactivation.
- **Phase 2, Step 3 (Batch & Expiry Management API):** Full REST API (`/api/batches`) for stock shipment registration, FEFO sorted listing, dynamic shelf-life analytics (`days_until_expiry`, `is_expired`, `expiry_status`), stock protection, and Alembic database migration revisions (`0001`–`0003`).
- **Phase 2, Step 4 (Inventory Transaction Ledger):** Append-only ledger (`/api/transactions`, plus `/api/medicines/{id}/stock` and `/api/batches/{id}/stock`) with `PURCHASE`, `SALE`, `ADJUSTMENT`, `RETURN`, and `EXPIRY` movements, row-level locking, idempotency protection, atomic batch stock updates, and migration `0004_inventory_transactions`.
- **Phase 2, Step 5 (Purchase Invoice CSV Import):** Two-stage UTF-8 CSV preview & atomic import (`/api/purchases/import/preview`, `/api/purchases/import/confirm`, `/api/purchases/import/template`, `/api/purchases/import/sample`) handling free scheme quantities, `Decimal` totals, ledger integration, and migration `0005_purchase_invoices`.
- **Phase 2, Step 6 (Sales / POS CSV Import):** Two-stage UTF-8 POS CSV preview & atomic import (`/api/sales/import/preview`, `/api/sales/import/confirm`, `/api/sales/import/template`, `/api/sales/import/sample`) with FEFO batch allocation, expired-batch exclusion, cancelled bill handling, compensating `SALE_CANCELLATION` reversals (`/api/sales/{id}/cancel`), customer `RETURN` tracking (`/api/sales/{id}/return`), and migration `0006_sales_invoices`.
- **Phase 3 (Frontend–Backend Integration):** Centralized environment-configured API service (`src/services/api.ts`, `VITE_API_BASE_URL` defaulting to `http://localhost:8000` in development) connecting Dashboard, Inventory, Purchase Imports, Sales Imports, Risk Center, and Settings directly to FastAPI + MySQL with loading, error, and empty states while leaving Demand Forecast and Purchase Recommendations as Phase 1 previews.
- **Phase 4 (Pharmacy Risk Detection Engine):** Read-only, deterministic risk engine (`backend/app/services/risk_engine.py`, `GET /api/risks`, `GET /api/risks/summary`, `GET /api/risks/{risk_id}`) evaluating Expiry (`<= 0/30/60/90` days), Low Stock, Sales-Velocity Stockout (marking insufficient history explicitly instead of guessing), Dead Stock (`30/60/90+` days), and Abnormal Inventory Movements, wired end-to-end into `RiskCenterPage.tsx` and sidebar risk counts with `test_risks.py` and `backend/samples/risk_sample_data.json`.
- **Phase 5 (Medicine Demand Forecasting Engine):** Read-only statistical forecasting engine (`backend/app/services/forecast_engine.py`, `GET /api/forecasts`, `GET /api/forecasts/summary`, `GET /api/forecasts/{medicine_id}`) supporting 7-, 15-, and 30-day horizons via Moving Average, Weighted Moving Average, and Simple Exponential Smoothing with missing-date preservation, intermittent/spike handling, rule-based reliability indicators (`HIGH`/`MEDIUM`/`LOW`/`INSUFFICIENT`), and live integration in `DemandForecastPage.tsx` (`test_forecasts.py`, `backend/samples/forecast_sample_data.json`).
- **Phase 6 (Intelligent Purchase Recommendation Engine):** Advisory replenishment engine (`backend/app/services/purchase_recommendations.py`, `GET /api/purchase-recommendations`, `GET /api/purchase-recommendations/summary`, `GET /api/purchase-recommendations/{medicine_id}`) combining usable stock, near-expiry depletion adjustments, incoming pending POs, demand forecasts, configurable supplier lead times, safety stock, pack-size rounding, and dead/overstock suppression, connected to `PurchaseRecommendationsPage.tsx` for pharmacist quantity review and draft PO export (`0007_medicine_planning_fields`, `test_purchase_recommendations.py`).
- **Phase 7 (Controlled Pilot Validation & Reconciliation):** Added UTF-8 CSV / OOXML `.xlsx` pilot onboarding (`/api/onboarding/*`), ledger & physical shelf reconciliation (`/api/reconciliation/*`, wired into `InventoryPage.tsx`), MySQL backup script (`backend/scripts/backup_mysql.ps1`), anonymized pilot dataset (`backend/samples/pilot/`), 10-step E2E test (`test_pilot_e2e.py`), and honest readiness evaluation (`docs/PILOT_READINESS_REPORT.md` — **READY FOR CONTROLLED PILOT**, not multi-tenant production).
- **Phase 8 (Pilot Feedback & Stabilization):** Created structured pilot issue tracker (`docs/PILOT_ISSUE_LOG.md`), fixed partial-return cancellation double-restock (`sales_import.py`), aligned `is_low_stock` threshold rules across `ledger.py` and `risk_engine.py`, added bulk `GET /api/medicines/stocks` eliminating frontend `N+1` stock requests, and added multi-batch selector for customer returns (`SalesImportsPage.tsx`) with regression tests.
