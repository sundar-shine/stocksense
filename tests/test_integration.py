"""Week 6 export, Week 7 SharePoint mock + refresh, Week 9 summary, Week 12 recovery."""
import io
import json

import pandas as pd
from openpyxl import load_workbook

from app.export import to_csv, to_excel
from app.kpi import revenue_by, sales_summary
from app.refresh import refresh_folder
from app.sharepoint import GraphSharePointAdapter, MockSharePointAdapter, SyncError, sync_list, write_mock_list
from app.storage import Database
from app.summary import weekly_summary


def test_excel_export_has_all_sheets(db):
    s = db.sales()
    data = to_excel({"By store": revenue_by(s, "store_name"), "Raw": s.head(5)}, meta={"Exported by": "t"})
    wb = load_workbook(io.BytesIO(data))
    assert wb.sheetnames == ["About", "By store", "Raw"]
    assert wb["By store"].max_row == 4


def test_csv_export_opens_in_excel():
    b = to_csv(pd.DataFrame({"a": ["₹1"]}))
    assert b.startswith(b"\xef\xbb\xbf")


def _sp_sales():
    return pd.DataFrame({"date": ["2026-11-01", "2026-11-01", "2026-11-02"], "store_id": ["S001"] * 3,
                         "sku": ["P001", "P002", "P001"], "units_sold": [5, 6, 7], "unit_price": [520, 165, 520]})


def test_sharepoint_sync_loads_and_removes_duplicates(db, tmp_path):
    path = write_mock_list(tmp_path, "SalesList", _sp_sales())
    data = json.loads(path.read_text())
    dup = dict(data["value"][0]); dup["lastModifiedDateTime"] = "2026-11-02T10:00:00Z"
    dup["fields"] = dict(dup["fields"], Quantity=9)          # same item edited later
    data["value"].append(dup)
    other = {"id": "99", "lastModifiedDateTime": "2026-11-03T10:00:00Z",
             "fields": dict(data["value"][1]["fields"], Quantity=11)}  # different item, same key
    data["value"].append(other)
    path.write_text(json.dumps(data))
    r = sync_list(db, MockSharePointAdapter(tmp_path), "SalesList", "sales", "test")
    assert r.errors == [] and r.fetched == 5 and r.loaded == 3 and r.duplicates_removed == 2
    s = db.sales(start="2026-11-01")
    assert s[(s["sku"] == "P001") & (s["date"] == "2026-11-01")]["units_sold"].iloc[0] == 9
    assert s[(s["sku"] == "P002")]["units_sold"].iloc[0] == 11


def test_sharepoint_sync_error_is_reported_not_raised(db, tmp_path):
    r = sync_list(db, MockSharePointAdapter(tmp_path, fail_lists={"SalesList"}), "SalesList", "sales")
    assert r.loaded == 0 and "Simulated" in r.errors[0]
    r = sync_list(db, MockSharePointAdapter(tmp_path), "Missing", "sales")
    assert "not found" in r.errors[0]


def test_sharepoint_bad_rows_rejected(db, tmp_path):
    write_mock_list(tmp_path, "SalesList", _sp_sales())
    p = tmp_path / "SalesList.json"
    d = json.loads(p.read_text()); d["value"][0]["fields"]["Quantity"] = "abc"; p.write_text(json.dumps(d))
    r = sync_list(db, MockSharePointAdapter(tmp_path), "SalesList", "sales")
    assert r.loaded == 2 and len(r.report.rejected) == 1


def test_graph_adapter_disabled_by_default(monkeypatch):
    monkeypatch.delenv("KGA_GRAPH_ENABLED", raising=False)
    try:
        GraphSharePointAdapter("site", "token")
        assert False, "should be disabled"
    except SyncError as e:
        assert "disabled" in str(e)


def test_refresh_folder_skips_already_loaded_and_survives_bad_file(sample_dir, tmp_path):
    inc = tmp_path / "incoming"; inc.mkdir()
    for n in ["products.csv", "stores.csv", "sales.csv", "inventory.csv"]:
        (inc / n).write_bytes((sample_dir / n).read_bytes())
    (inc / "broken.xlsx").write_bytes(b"not excel")
    d = Database(":memory:")
    r1 = refresh_folder(d, inc, "test")
    status = {x["file"]: x["status"] for x in r1}
    assert status["broken.xlsx"] == "failed"
    assert status["sales.csv"] == "loaded" and status["stores.csv"] == "loaded"
    units = sales_summary(d.sales())["total_units"]
    r2 = refresh_folder(d, inc, "test")
    assert all(x["status"].startswith("skipped") for x in r2 if x["file"] != "broken.xlsx")
    assert sales_summary(d.sales())["total_units"] == units


def test_weekly_summary_numbers_match(db):
    text = weekly_summary(db.sales(), db.inventory(), db.products())
    s = db.sales(start="2026-10-25")
    assert f"₹{s['revenue'].sum():,.0f}" in text
    assert "DRAFT" in text


def test_restore_after_corruption(db, tmp_path):
    """Week 12 recovery drill: back up, 'lose' data, restore."""
    good_units = sales_summary(db.sales())["total_units"]
    backup = db.backup(tmp_path / "backup.db")
    live = tmp_path / "live.db"
    db.backup(live)
    broken = Database(live)
    broken.conn.execute("DELETE FROM sales"); broken.conn.commit()
    assert broken.sales().empty
    restored = Database.restore(backup, tmp_path / "live_restored.db")
    assert sales_summary(restored.sales())["total_units"] == good_units
