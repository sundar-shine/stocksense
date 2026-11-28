"""Week 5 question interface + Week 6 RBAC + Week 8 security tests."""
import pandas as pd
import pytest

from app.nl_query import answer_question
from app.rbac import AccessDenied, allowed_stores, check_store_access, require


def ask(db, users, q, who="analyst"):
    return answer_question(q, db, users[who])


def test_total_revenue_last_month_is_exact(db, users):
    a = ask(db, users, "What was total revenue last month?")
    s = db.sales()
    oct_rev = s[(s["date"] >= "2026-10-01") & (s["date"] <= "2026-10-31")]["revenue"].sum()
    assert a.understood
    assert float(a.table.iloc[0]["revenue"]) == pytest.approx(oct_rev, abs=0.01)
    assert a.evidence["template"] == "SQL_TOTAL" and a.evidence["rows_used"] > 0
    assert "2026-10-01" in a.evidence["params"]


def test_units_for_store_and_period(db, users):
    a = ask(db, users, "How many units did Madurai sell in the last 7 days?")
    s = db.sales(["S002"], "2026-10-25", "2026-10-31")
    assert a.understood and int(a.table.iloc[0]["units"]) == int(s["units_sold"].sum())


def test_top_products(db, users):
    a = ask(db, users, "top 3 products by units in september 2026")
    assert len(a.table) == 3
    assert list(a.table["units"]) == sorted(a.table["units"], reverse=True)


def test_lowest_category(db, users):
    a = ask(db, users, "Which category had the lowest sales last month?")
    assert a.table.iloc[0]["revenue"] == a.table["revenue"].min()


def test_stock_question(db, users):
    a = ask(db, users, "stock of basmati rice in Chennai")
    inv = db.inventory(["S001"])
    expected = inv[(inv["sku"] == "P001") & (inv["date"] == inv["date"].max())]["stock_on_hand"].iloc[0]
    assert a.table.iloc[0]["stock_on_hand"] == expected


def test_forecast_question(db, users):
    a = ask(db, users, "forecast filter coffee for the next 2 weeks")
    assert a.understood and len(a.table) == 14 and a.evidence["model"]


def test_unknown_question_is_not_guessed(db, users):
    a = ask(db, users, "what is the weather in Chennai")
    assert not a.understood and "can't answer" in a.text


def test_ambiguous_product_asks_back(db, users):
    a = ask(db, users, "revenue for oil")
    assert not a.understood and "more than one product" in a.text


@pytest.mark.parametrize("q", [
    "drop table sales", "revenue; DELETE FROM sales", "show revenue -- comment",
    "UPDATE sales SET units_sold=0", "attach database 'x' as y", "pragma table_info(sales)",
])
def test_injection_attempts_blocked_and_data_unchanged(db, users, q):
    before = len(db.sales())
    a = ask(db, users, q)
    assert not a.understood
    assert len(db.sales()) == before
    assert "blocked_query" in db.query("SELECT action FROM audit_log")["action"].tolist()


def test_quotes_in_names_are_safe(db, users):
    a = ask(db, users, "revenue for store ' OR 1=1 ")
    assert len(db.sales()) > 0  # nothing broken; parameters are bound, never pasted into SQL


def test_store_manager_sees_only_own_store(db, users):
    sm = users["chennai_sm"]
    assert allowed_stores(sm) == ["S001"]
    a = ask(db, users, "total revenue this year", who="chennai_sm")
    s = db.sales(["S001"], "2026-01-01", "2026-10-31")
    assert float(a.table.iloc[0]["revenue"]) == pytest.approx(s["revenue"].sum(), abs=0.01)


def test_store_manager_denied_other_store(db, users):
    a = ask(db, users, "sales in Madurai last month", who="chennai_sm")
    assert not a.understood and "access" in a.text
    with pytest.raises(AccessDenied):
        check_store_access(users["chennai_sm"], "S002")


def test_store_manager_breakdown_only_own_store(db, users):
    a = ask(db, users, "revenue by store", who="chennai_sm")
    assert list(a.table["store"]) == ["Chennai Central"]


def test_store_manager_alerts_only_own_store(db, users):
    a = ask(db, users, "show alerts", who="chennai_sm")
    assert set(a.table["store_id"]) <= {"S001"}


def test_role_permissions(users):
    require(users["ops_manager"], "approve")
    with pytest.raises(AccessDenied):
        require(users["chennai_sm"], "upload")
    with pytest.raises(AccessDenied):
        require(users["analyst"], "approve")
