import os
from pathlib import Path
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool
from alembic.config import Config
from alembic import command


@pytest.fixture
def alembic_config_for_test(tmp_path):
    """
    Creates an Alembic Config pointing to an isolated SQLite file in a temp directory.
    """
    db_file = tmp_path / "migration_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    ini_path = Path(__file__).resolve().parent.parent / "alembic.ini"
    alembic_cfg = Config(str(ini_path))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    return alembic_cfg, db_url


def test_alembic_clean_upgrade_to_head(alembic_config_for_test):
    """Verify that a fresh database successfully upgrades to head revision."""
    cfg, db_url = alembic_config_for_test

    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    with engine.connect() as conn:
        inspector = inspect(conn)
        tables = inspector.get_table_names()
        assert "medicines" in tables
        assert "batches" in tables
        assert "inventory_transactions" in tables
        assert "purchase_invoices" in tables
        assert "purchase_invoice_lines" in tables
        assert "sales_invoices" in tables
        assert "sales_invoice_lines" in tables
        assert "sales_batch_allocations" in tables
        assert "alembic_version" in tables

        # Verify medicines columns
        med_cols = [c["name"] for c in inspector.get_columns("medicines")]
        assert "canonical_key" in med_cols
        assert "max_stock_level" in med_cols
        assert "pack_size" in med_cols
        assert "supplier_lead_time_days" in med_cols
        assert "preferred_supplier" in med_cols

        # Verify batches columns
        batch_cols = [c["name"] for c in inspector.get_columns("batches")]
        assert "canonical_batch_key" in batch_cols
        assert "purchase_price" in batch_cols
        assert "mrp" in batch_cols
        assert "current_stock" in batch_cols

        # Verify inventory_transactions columns
        tx_cols = [c["name"] for c in inspector.get_columns("inventory_transactions")]
        for expected_col in [
            "id",
            "medicine_id",
            "batch_id",
            "transaction_type",
            "quantity",
            "stock_before",
            "stock_after",
            "reference_type",
            "reference_id",
            "notes",
            "idempotency_key",
            "created_at",
        ]:
            assert expected_col in tx_cols

        # Verify purchase_invoices and purchase_invoice_lines columns
        pi_cols = [c["name"] for c in inspector.get_columns("purchase_invoices")]
        for expected_col in [
            "id",
            "supplier_name",
            "supplier_invoice_number",
            "canonical_invoice_key",
            "invoice_date",
            "import_status",
            "total_invoice_amount",
            "idempotency_key",
            "file_checksum",
            "created_at",
        ]:
            assert expected_col in pi_cols

        pil_cols = [c["name"] for c in inspector.get_columns("purchase_invoice_lines")]
        for expected_col in [
            "id",
            "purchase_invoice_id",
            "line_number",
            "medicine_id",
            "batch_id",
            "batch_number",
            "expiry_date",
            "quantity_purchased",
            "free_quantity",
            "purchase_price",
            "mrp",
            "gst_percent",
            "line_amount",
            "created_at",
        ]:
            assert expected_col in pil_cols

        # Verify sales_invoices, sales_invoice_lines, and sales_batch_allocations columns
        si_cols = [c["name"] for c in inspector.get_columns("sales_invoices")]
        for expected_col in [
            "id",
            "invoice_number",
            "canonical_invoice_key",
            "invoice_datetime",
            "customer_reference",
            "total_amount",
            "tax_amount",
            "discount_amount",
            "import_source",
            "import_status",
            "idempotency_key",
            "cancelled_at",
            "reversal_idempotency_key",
            "created_at",
        ]:
            assert expected_col in si_cols

        sil_cols = [c["name"] for c in inspector.get_columns("sales_invoice_lines")]
        for expected_col in [
            "id",
            "sales_invoice_id",
            "line_number",
            "medicine_id",
            "quantity_sold",
            "unit_selling_price",
            "discount",
            "gst_percent",
            "tax_amount",
            "total_line_amount",
        ]:
            assert expected_col in sil_cols

        sba_cols = [c["name"] for c in inspector.get_columns("sales_batch_allocations")]
        for expected_col in [
            "id",
            "sales_invoice_line_id",
            "batch_id",
            "inventory_transaction_id",
            "quantity_allocated",
        ]:
            assert expected_col in sba_cols


def test_alembic_upgrade_existing_database_with_backfill(alembic_config_for_test):
    """
    Simulate an existing development database created before canonical_key existed:
    1. Upgrade to 0001 (initial medicines table)
    2. Insert pre-existing records without canonical_key
    3. Upgrade to 0002 & 0003
    4. Confirm canonical_key is safely populated without deleting or losing records
    """
    cfg, db_url = alembic_config_for_test

    # 1. Step to 0001
    command.upgrade(cfg, "0001_create_medicines")

    engine = create_engine(db_url)
    with engine.connect() as conn:
        # 2. Insert records without canonical_key
        conn.execute(text(
            "INSERT INTO medicines (medicine_name, brand_name, unit, reorder_level, is_active) "
            "VALUES ('Cetirizine 10mg', 'Zyrtec', 'strip', 15, 1)"
        ))
        conn.execute(text(
            "INSERT INTO medicines (medicine_name, brand_name, unit, reorder_level, is_active) "
            "VALUES ('Ibuprofen 400mg', NULL, 'strip', 25, 1)"
        ))
        conn.commit()

    # 3. Upgrade to head (0002 and 0003)
    command.upgrade(cfg, "head")

    # 4. Verify canonical_key was backfilled properly
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT id, medicine_name, brand_name, canonical_key FROM medicines")).fetchall()
        assert len(rows) == 2
        
        # Cetirizine
        assert rows[0][1] == "Cetirizine 10mg"
        assert rows[0][3] == "cetirizine 10mg||zyrtec"

        # Ibuprofen (unbranded)
        assert rows[1][1] == "Ibuprofen 400mg"
        assert rows[1][3] == "ibuprofen 400mg||"


def test_alembic_migration_aborts_on_preexisting_duplicates(alembic_config_for_test):
    """
    Verify that if pre-existing duplicate records exist in a development database,
    migration 0002 stops safely with an informative RuntimeError rather than
    deleting or overwriting records.
    """
    cfg, db_url = alembic_config_for_test

    # Step to 0001
    command.upgrade(cfg, "0001_create_medicines")

    engine = create_engine(db_url)
    with engine.connect() as conn:
        # Insert two duplicate records
        conn.execute(text(
            "INSERT INTO medicines (medicine_name, brand_name, unit, reorder_level, is_active) "
            "VALUES ('Duplicate Med', 'BrandX', 'strip', 10, 1)"
        ))
        conn.execute(text(
            "INSERT INTO medicines (medicine_name, brand_name, unit, reorder_level, is_active) "
            "VALUES ('duplicate med', 'brandx', 'strip', 20, 1)"
        ))
        conn.commit()

    # Attempt upgrade to 0002 - must abort safely
    with pytest.raises(RuntimeError) as exc_info:
        command.upgrade(cfg, "0002_add_canonical_key")

    assert "Migration aborted to prevent data loss: Duplicate medicine records detected" in str(exc_info.value)

    # Verify both records are still intact (no deletions or data loss)
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT id FROM medicines")).fetchall()
        assert len(rows) == 2


def test_alembic_upgrade_preserves_existing_batches_without_duplicating_stock(alembic_config_for_test):
    """
    Simulate an existing database at revision 0003_create_batches containing batches:
    - Upgrade to 0003_create_batches
    - Seed pre-existing batches (one with current_stock > 0, one with current_stock = 0)
    - Upgrade to head (0004_inventory_transactions)
    - Verify existing batch rows and current_stock values are preserved without duplication,
      and a single baseline ledger entry is created only for positive-stock batches.
    """
    cfg, db_url = alembic_config_for_test

    command.upgrade(cfg, "0003_create_batches")

    engine = create_engine(db_url)
    with engine.connect() as conn:
        conn.execute(text(
            "INSERT INTO medicines (medicine_name, brand_name, unit, reorder_level, is_active, canonical_key) "
            "VALUES ('Paracetamol 650mg', 'Dolo 650', 'strip', 20, 1, 'paracetamol 650mg||dolo 650')"
        ))
        conn.execute(text(
            "INSERT INTO batches (medicine_id, batch_number, canonical_batch_key, expiry_date, received_date, "
            "quantity_received, current_stock, purchase_price, mrp) "
            "VALUES (1, 'LEGACY-01', '1||legacy-01', '2027-06-30', '2026-10-01', 100, 75, 18.50, 30.00)"
        ))
        conn.execute(text(
            "INSERT INTO batches (medicine_id, batch_number, canonical_batch_key, expiry_date, received_date, "
            "quantity_received, current_stock, purchase_price, mrp) "
            "VALUES (1, 'LEGACY-EMPTY', '1||legacy-empty', '2027-06-30', '2026-10-01', 20, 0, 18.50, 30.00)"
        ))
        conn.commit()

    command.upgrade(cfg, "head")

    with engine.connect() as conn:
        batch_rows = conn.execute(
            text("SELECT id, batch_number, quantity_received, current_stock FROM batches ORDER BY id")
        ).fetchall()
        assert len(batch_rows) == 2
        assert batch_rows[0][1] == "LEGACY-01"
        assert batch_rows[0][2] == 100
        assert batch_rows[0][3] == 75  # Stock preserved, never duplicated
        assert batch_rows[1][1] == "LEGACY-EMPTY"
        assert batch_rows[1][3] == 0

        tx_rows = conn.execute(
            text(
                "SELECT batch_id, transaction_type, quantity, stock_before, stock_after, "
                "reference_type, idempotency_key FROM inventory_transactions ORDER BY id"
            )
        ).fetchall()
        assert len(tx_rows) == 1
        assert tx_rows[0][0] == 1
        assert tx_rows[0][1] == "PURCHASE"
        assert tx_rows[0][2] == 75
        assert tx_rows[0][3] == 0
        assert tx_rows[0][4] == 75
        assert tx_rows[0][5] == "LEGACY_BATCH_BASELINE"
        assert tx_rows[0][6] == "batch-opening-1"
