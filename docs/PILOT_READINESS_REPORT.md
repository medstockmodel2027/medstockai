# MedStock AI — Phase 7 Pilot Readiness Report

**Assessment Date:** 2026-11-27  
**Target:** Single Type C Retail Pharmacy (India) — Controlled Shadow Pilot  
**Classification:** **READY FOR CONTROLLED PILOT** *(Single-pharmacy local/localhost deployment only after configuring MySQL credentials in `backend/.env`; **NOT READY** for multi-pharmacy or internet-exposed production)*

---

## 1. Completed Modules (Audited)

| Module | Implementation Status | Verified Functionality | Tests Executed |
| :--- | :--- | :--- | :--- |
| **Medicine Master** | Complete for single-tenant | CRUD (`/api/medicines`), duplicate `canonical_key` blocking, explicit-null `422` protection, soft deactivation, planning fields (`0007_medicine_planning_fields`). | `test_medicines.py` (12 passed) |
| **Batch & Expiry Management** | Complete for single-tenant | Batch registration (`/api/batches`), FEFO sorting, boundary expiry checks, `canonical_batch_key` uniqueness, arbitrary stock-tamper rejection (`422`). | `test_batches.py` (15 passed) |
| **Inventory Transaction Ledger** | Complete & immutable | Append-only `PURCHASE`/`SALE`/`ADJUSTMENT`/`RETURN`/`EXPIRY` (`/api/transactions`), atomic stock updates, `Idempotency-Key` deduplication, HTTP 405 & ORM mutation guards, rollback safety. | `test_transactions.py` (11 passed) |
| **Purchase CSV Import** | Complete (single-invoice CSV) | Two-stage `/api/purchases/import/preview` & `/confirm`, free quantity, `Decimal` totals, unmatched SKU flagging, atomic rollback, duplicate invoice rejection. | `test_purchase_imports.py` (9 passed) |
| **Sales / POS CSV Import** | Complete | Two-stage multi-invoice `/api/sales/import/preview` & `/confirm`, FEFO allocation excluding expired stock, cancellation reversals (`SALE_CANCELLATION`), customer returns. | `test_sales_imports.py` (10 passed) |
| **Risk Detection Engine** | Complete | Deterministic `EXPIRY` (expired/30/60/90d), `LOW_STOCK`, `STOCKOUT` (withholds on insufficient sales), `DEAD_STOCK`, `ABNORMAL_MOVEMENT` (no theft labels) at `/api/risks*`. | `test_risks.py` (7 passed) |
| **Demand Forecasting Engine** | Statistical baseline complete (unbacktested) | SMA, WMA, SES baselines over 7/15/30d horizons, spike winsorization, missing-date exclusion, `INSUFFICIENT` withholding at `/api/forecasts*`. | `test_forecasts.py` (8 passed) |
| **Purchase Recommendation Engine** | Advisory logic complete | Usable/expired/near-expiry/incoming PO accounting, safety stock, ROP, pack rounding, dead/overstock suppression at `/api/purchase-recommendations*`. | `test_purchase_recommendations.py` (7 passed) |
| **Pilot Onboarding & Reconciliation** | Complete (Phase 7) | CSV + `.xlsx` OOXML onboarding with summary accounting (`/api/onboarding/*`), ledger-vs-batch & physical count reconciliation (`/api/reconciliation/*`). | `test_onboarding_reconciliation.py` (3 passed), `test_pilot_e2e.py` (1 passed) |

---

## 2. Incomplete Modules & Known Bugs / Gaps

1. **Authentication, User Accounts & RBAC:** Not implemented. No login, password hashing, JWT/session handling, or pharmacist role checks exist.
2. **Multi-Pharmacy Tenant Isolation:** Not implemented. All tables lack `pharmacy_id` scoping.
3. **Purchase Multi-Invoice CSV Grouping:** `PurchaseImportPreviewResponse` handles **one supplier invoice per CSV upload**; distributor exports containing multiple distinct invoices in one file must be split per invoice before upload (whereas Sales Import already groups multiple invoices in one file).
4. **Forecast Walk-Forward Backtesting:** Historical accuracy evaluation (`MAPE` / `RMSE` backtesting) is not implemented yet (`backtesting_performed: false`).
5. **Stockout Censorship in Forecasts:** Zero sales caused by `current_stock == 0` are not yet distinguished from normal zero-demand trading days in `forecast_engine.py`.
6. **Live MySQL Environment Verification:** Local MySQL (`127.0.0.1:3306`) returned `(1045, "Access denied for user 'root'@'localhost' (using password: NO)")`; all 96 tests passed against SQLite rather than live MySQL.
7. **Frontend `useEffect` ESLint Warnings:** `oxlint` passes with 0 errors and reports 11 warnings (pre-existing React Compiler hook dependency/setState-in-effect warnings).

---

## 3. Data Reconciliation & Measurable Acceptance Criteria

Measured strictly in [`test_pilot_e2e.py`](file:///c:/Users/RAJIB%20KARMAKAR/OneDrive/Desktop/medstock_ai/backend/tests/test_pilot_e2e.py) and [`test_onboarding_reconciliation.py`](file:///c:/Users/RAJIB%20KARMAKAR/OneDrive/Desktop/medstock_ai/backend/tests/test_onboarding_reconciliation.py) using anonymized Type C pharmacy test records (`6` medicines, `425` opening units, `+95` purchased units incl. `5` free, `-120` POS sold units across `20` days):

- **Stock Quantity Reconciliation Accuracy:** `400` current system units vs `400` expected ledger units (`net_discrepancy = 0`, `discrepancy_batches = 0` across `8` batches). Synthetic DB tampering (`current_stock` forced out of sync) is surfaced immediately (`status = "DISCREPANCY"`) without auto-hiding.
- **Batch & Expiry Tracking:** Expired stock (`exp < ref_date`) excluded `100%` from FEFO sales allocation and usable replenishment cover; near-expiry unconsumable units discounted in purchase planning.
- **Duplicate Prevention:** Duplicate invoices (`409 Conflict`), duplicate batch keys, and duplicate onboarding rows (`duplicate_records`) rejected deterministically.
- **Physical Shelf Variance & Audit Trail:** `POST /api/reconciliation/physical-compare` leaves stock unmodified (`stock_modified = false`); corrections post exclusively through `POST /api/reconciliation/adjust` (`TransactionType.ADJUSTMENT`, mandatory `reason`).
- **Real Pharmacy Field Accuracy:** **Not yet measured** against a live pharmacy's physical shelf audit or multi-month Marg/Tally/Vyapar export because no live customer database is connected here. Forecast accuracy % is deliberately unreported without backtesting.

---

## 4. Security & Reliability Review

| Area | Current State | Assessment |
| :--- | :--- | :--- |
| **Authentication & Authorization** | None (`app/main.py` endpoints open) | **Production Blocker** (pilot must bind to `127.0.0.1` only) |
| **Pharmacy Data Isolation** | Single-tenant schema (no `pharmacy_id`) | **Production Blocker** for >1 pharmacy |
| **Password Security** | N/A (no user accounts yet); MySQL password in `backend/.env` masked by `sanitize_error()` | Adequate for local config only |
| **API Access Controls & CORS** | Explicit dev CORS allowlist (`localhost:5173/3000`) | Restrict `CORS_ORIGINS` before pilot launch |
| **Input Validation & SQL Safety** | Pydantic 2.x bounds + SQLAlchemy parameterized queries + 2–5 MB upload caps | Strong |
| **Database Backups** | Added PowerShell `mysqldump` script (`backend/scripts/backup_mysql.ps1`) with SHA-256 checksum | Requires Windows Task Scheduler setup on pilot PC |
| **Error Handling & Exposure** | Generic 500 response (`Internal server error`), sanitized logs | Verified by `test_health.py` |
| **Audit Logging** | Immutable ledger logs `transaction_type`, quantities, timestamps, `notes`; no user identity logging yet | Sufficient for single-terminal pilot; needs `user_id` pre-production |

---

## 5. Test & Performance Findings

- **Backend Test Suite:** `96 passed, 0 failed` in `7.80s` (`pytest backend/tests -v --durations=10`).
- **Slowest Executed Operations (Observed):** Alembic SQLite file migrations (`0.40–0.41s`), 10-step E2E pilot workflow (`0.37s` total across onboarding + purchase + 20-day sales + reconciliation + risks + forecasts + recommendations).
- **Frontend Production Build:** `npm run build` (`tsc -b && vite build`) passed in `1.13s`; `npm run lint` (`oxlint`) passed with `0 errors` (`11 warnings`).

---

## 6. Production Blockers & Recommended Fixes Before Scaling

**Production Blockers:**
1. Absence of authentication, session/JWT security, password hashing, and RBAC.
2. Absence of row-level `pharmacy_id` multi-tenant isolation.
3. No MySQL integration test pass executed against a configured MySQL 8.0 instance in this workspace.
4. No automated walk-forward forecasting accuracy benchmark.

**Recommended Next Steps for Controlled Pilot Launch:**
1. Configure valid local MySQL credentials in `backend/.env`, run `alembic upgrade head`, and verify `GET /api/health/db` returns `"status": "ok"`.
2. Keep `HOST=127.0.0.1` (do not expose to public internet without TLS + auth middleware).
3. Schedule `backend/scripts/backup_mysql.ps1` daily via Windows Task Scheduler.
4. Run 2 weeks of **parallel shadow operation** (keep existing POS/billing ERP active) using `Pilot Import (CSV/XLSX)` -> daily POS CSV -> `Reconcile Stock` physical spot checks.
