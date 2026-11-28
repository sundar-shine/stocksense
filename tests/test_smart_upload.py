"""Smart mapping, workspace, analytics, assistant and web server (Weeks 2/9 extension)."""
import json
import tempfile
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from io import BytesIO

import pandas as pd
import pytest

from app.analytics import Engine
from app.assistant import answer
from app.ingestion import detect_dataset, ingest_all, suggest_mapping, read_file
from app.webapp import State, make_handler
from app.workspace import Workspace


def _all(a):
    """title + table cells + explanation, as one string (the chat shows them as title / table / reason)."""
    cells = " ".join(str(v) for row in (a.get("table") or []) for v in row.values())
    return f"{a.get('title') or ''} {cells} {a['text']}"


def _xlsx(rows):
    b = BytesIO()
    pd.DataFrame(rows).to_excel(b, header=False, index=False)
    return b.getvalue()


def messy_sales():
    rows = [["ABC Traders - Sales Report"], [""], ["Bill Dt", "Item Description", "Total Qty Sold", "Amount (Rs)"]]
    for d in range(1, 29):
        rows.append([f"{d:02d}/11/2025", "Filter Coffee", d % 7 + 3, f"₹{(d % 7 + 3) * 120:,}"])
        rows.append([f"{d:02d}/11/2025", "Basmati Rice", d % 5 + 1, (d % 5 + 1) * 90])
    rows.append(["Total", "", 99, 9999])
    rows.append(["01/11/2025", "Filter Coffee", 4, 480])      # duplicate after cleaning
    return _xlsx(rows)


def test_header_row_total_row_and_names():
    (ds, df, rep), = ingest_all(messy_sales(), "a.xlsx")
    assert ds == "sales"
    assert rep.mapping["units_sold"] == "Total Qty Sold" and rep.mapping["date"] == "Bill Dt"
    assert set(df["sku"]) == {"FILTER-COFFEE", "BASMATI-RICE"}
    assert set(df["store_id"]) == {"MAIN"}
    assert rep.duplicates_removed == 1 and len(df) == 56           # total row removed, duplicate removed
    assert df["unit_price"].notna().all()                           # price derived from amount


@pytest.mark.parametrize("cols,expected", [
    (["Qty", "Date", "Item Code"], {"units_sold": "Qty", "date": "Date", "sku": "Item Code"}),
    (["Quantiy Sold", "Sale Dt"], {"units_sold": "Quantiy Sold"}),
    (["Closing Stok", "Branch"], {"stock_on_hand": "Closing Stok", "store_id": "Branch"}),
])
def test_varied_column_names(cols, expected):
    df = pd.DataFrame({c: ["01/11/2025"] if "Dt" in c or c == "Date" else ["x"] for c in cols})
    m = suggest_mapping(cols, "sales" if "Closing Stok" not in cols else "inventory", df)
    for k, v in expected.items():
        assert m.get(k) == v


def test_combined_file_splits_into_sales_and_stock():
    df = pd.DataFrame({"Date": ["2025-11-01", "2025-11-02"], "Branch": ["A", "A"], "Product": ["Tea Powder"] * 2,
                       "Quantiy Sold": [5, 6], "Closing Stok": [50, 44]})
    b = BytesIO(); df.to_csv(b, index=False)
    parts = ingest_all(b.getvalue(), "b.csv")
    assert [p[0] for p in parts] == ["sales", "inventory"]
    assert parts[1][1]["stock_on_hand"].tolist() == [50, 44]


def test_stock_file_name_hint():
    df = pd.DataFrame({"Item": ["Soap"], "Qty": [10], "As on": ["30-11-2025"]})
    assert detect_dataset(df.columns, df, "november_stock.csv") == "inventory"


def test_workspace_is_one_dataset_and_engine_numbers():
    w = Workspace(tempfile.mkdtemp())
    w.load(messy_sales(), "a.xlsx")
    e = Engine(w.db, w.settings)
    d = e.product_detail("FILTER-COFFEE")
    assert d["sold_total"]["units"] == int(sum(x % 7 + 3 for x in range(1, 29)))
    assert d["forecast"]["next7"] > 0 and d["order"]["order"] is None   # no stock file -> no order suggestion
    w.load_sample()                                                    # replaces, never mixes
    e2 = Engine(w.db, w.settings)
    assert "FILTER-COFFEE" not in set(e2.sales["sku"])
    assert e2.product_detail("P004")["order"]["order"] is not None


def test_assistant_answers_only_from_loaded_file():
    w = Workspace(tempfile.mkdtemp())
    assert "No file" in _all(answer("how much stock", w))
    w.load_sample()
    assert "280" in _all(answer("how much stock of filter coffee", w))
    assert "Suggested order" in _all(answer("forecast for filter coffee", w))
    assert "couldn't find" in _all(answer("who won the cricket match", w))


def test_web_api_end_to_end():
    st = State(tempfile.mkdtemp())
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(st))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    def call(path, data=None, headers=None):
        req = urllib.request.Request(base + path, data=data, headers=headers or {}, method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(req) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read())
    try:
        assert call("/api/state")["has_data"] is False
        assert call("/api/overview")["error"] == "no_data"
        pv = call("/api/preview", messy_sales(), {"X-File-Name": "a.xlsx"})
        assert pv["dataset"] == "sales" and pv["header_row"] == 3
        r = call("/api/upload", messy_sales(), {"X-File-Name": "a.xlsx"})
        assert r["summary"]["has_data"] and r["reports"][0]["duplicates_removed"] == 1
        assert call("/api/overview")["kpis"]["units"] > 0
        assert call("/api/product?sku=FILTER-COFFEE")["name"] == "Filter Coffee"
        assert "error" in call("/api/upload", b"", {"X-File-Name": "x.csv"})
        assert call("/api/chat", json.dumps({"question": "forecast for basmati rice"}).encode())["product"] == "BASMATI-RICE"
    finally:
        srv.shutdown()


def test_assistant_lists_products_shops_and_summary():
    w = Workspace(tempfile.mkdtemp())
    w.load(messy_sales(), "a.xlsx")
    t = _all(answer("list out the product we have", w))
    assert "2 different products" in t and "Filter Coffee" in t and "Basmati Rice" in t
    assert "1 shop" in _all(answer("which shops do we have", w))
    assert "Products 2" in _all(answer("summary of my file", w))


def test_assistant_understands_typos_and_wording():
    w = Workspace(tempfile.mkdtemp())
    w.load_sample()
    top = answer("what is the high selling produt", w)
    assert top["product"] == "P007" and "highest-selling product" in top["title"] and top["table"] and "Ranked by" in top["text"]
    assert "lowest" in _all(answer("which product sells the least", w))
    assert "Basmati" in _all(answer("which product earns most revenue", w))
    assert "What to order" in _all(answer("what should i order tomorow", w))


def test_restock_is_not_corrected_into_stock_and_groupings_work():
    w = Workspace(tempfile.mkdtemp())
    w.load_sample()
    assert "Suggested order" in _all(answer("how many filter coffee we need to restock", w))
    assert "Snacks" in _all(answer("which category sells most", w))
    assert "Highest-selling shops" in _all(answer("which shop sells the most", w))
    assert "Total revenue" in _all(answer("total sales last month", w))


def test_reload_keeps_database_open_and_replaces_data():
    """Windows cannot delete an open .db file, so reset() empties the tables instead."""
    w = Workspace(tempfile.mkdtemp())
    w.load_sample()
    db_before = w.db
    w.load(messy_sales(), "a.xlsx")                    # second upload replaces the first
    assert w.db is db_before and w.db.conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 2
    assert w.summary()["products"] == 2
    w.reset()
    assert not w.has_data
    w.load_sample()
    assert w.summary()["products"] == 10


def test_overstock_orders_by_shop_categories_and_alerts():
    w = Workspace(tempfile.mkdtemp())
    w.load_sample()
    e = Engine(w.db, w.settings)
    assert e.overview()["kpis"]["overstock"] is not None
    full = e.order_list()
    assert len(full) == sum(1 for r in e.product_rows() if r["order"]) and all(r["order"] > 0 for r in full)
    per_shop = e.shop_orders()
    assert {r["shop"] for r in per_shop} <= {s["name"] for s in e.shops()} and per_shop
    cats = e.category_rows()
    assert cats and abs(sum(c["share_pct"] for c in cats) - 100) < 0.5
    kinds = {a["type"] for a in e.alerts()}
    assert kinds <= {"LOW_STOCK", "OUT_OF_STOCK", "OVERSTOCK", "SALES_DROP", "SALES_SPIKE"}
    # a huge stock must be reported as Overstock, not as OK
    big = Engine(w.db, {**w.settings, "overstock_days": 7})
    assert any(r["status"] == "Overstock" for r in big.product_rows())
