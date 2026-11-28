"""Week 2 storage + Week 3 KPI reconciliation tests."""
import pandas as pd

from app.ingestion import ingest
from app.kpi import inventory_status, inventory_summary, monthly_trend, revenue_by, sales_summary
from app.storage import Database


def test_kpi_totals_match_raw_spreadsheet(db, sample_dir):
    raw = pd.read_csv(sample_dir / "sales.csv")
    k = sales_summary(db.sales())
    assert k["total_units"] == raw["units_sold"].sum()
    assert abs(k["total_revenue"] - (raw["units_sold"] * raw["unit_price"]).sum()) < 0.01


def test_breakdowns_add_up_to_total(db):
    s = db.sales()
    total = s["revenue"].sum()
    for by in ["store_name", "category", "product_name"]:
        g = revenue_by(s, by)
        assert abs(g["revenue"].sum() - total) < 1
        assert abs(g["share_pct"].sum() - 100) < 0.1
    assert abs(monthly_trend(s)["revenue"].sum() - total) < 1


def test_reload_same_file_does_not_double(db, sample_dir):
    before = sales_summary(db.sales())["total_units"]
    df, _ = ingest(sample_dir / "sales.csv")
    db.load("sales", df)
    assert sales_summary(db.sales())["total_units"] == before


def test_unknown_sku_creates_placeholder_with_warning():
    d = Database(":memory:")
    df = pd.DataFrame({"date": ["2026-01-01"], "store_id": ["S9"], "sku": ["NEW1"], "units_sold": [3.0],
                       "unit_price": [10.0]})
    out = d.load("sales", df)
    assert any("NEW1" in w for w in out["warnings"])
    assert d.sales().iloc[0]["revenue"] == 30


def test_missing_price_uses_product_master(db):
    df = pd.DataFrame({"date": ["2026-11-01"], "store_id": ["S001"], "sku": ["P002"], "units_sold": [2.0]})
    db.load("sales", df)
    row = db.sales(start="2026-11-01").iloc[0]
    assert row["unit_price"] == 165 and row["revenue"] == 330


def test_store_filter_segregates_data(db):
    s = db.sales(["S001"])
    assert set(s["store_id"]) == {"S001"}
    assert db.sales([]).empty


def test_inventory_status_logic(db):
    s, i, p = db.sales(), db.inventory(), db.products()
    st = inventory_status(s, i, p)
    assert len(st) == 30
    oos = st[st["status"] == "Out of stock"]
    assert (oos["stock_on_hand"] == 0).all()
    low = st[st["status"] == "Low - reorder now"]
    assert (low["days_of_cover"] < low["lead_time_days"]).all()
    summ = inventory_summary(st, s, i)
    assert summ["skus_tracked"] == 30 and summ["inventory_turnover_annualised"] > 0


def test_empty_inputs_do_not_crash():
    empty = pd.DataFrame(columns=["date", "revenue", "units_sold", "unit_cost", "store_name"])
    empty["date"] = pd.to_datetime(empty["date"])
    assert sales_summary(empty)["total_revenue"] == 0
    assert revenue_by(empty, "store_name").empty


def test_backup_and_restore(db, tmp_path):
    b = db.backup(tmp_path / "b.db")
    restored = Database.restore(b, tmp_path / "restored.db")
    assert sales_summary(restored.sales())["total_units"] == sales_summary(db.sales())["total_units"]
