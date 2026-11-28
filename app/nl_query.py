"""Week 5: natural-language KPI questions with SAFE templates.

Design choices that stop wrong or made-up answers (hallucinations):
  1. The question text is NEVER turned into SQL. We only pick one of a few fixed,
     read-only SQL templates and fill in parameters (dates, ids) with '?' placeholders.
  2. Store/product/category names are matched against the real master tables.
     If something is not found or is ambiguous, we say so instead of guessing.
  3. Every answer carries evidence: how the question was understood, the SQL
     template, parameters, data period and number of rows used.
  4. Role-based store filtering is applied to every query.
  5. Anything that is not understood gets "I can't answer that reliably" + examples.

Relative dates ("last month", "last 7 days") are counted back from the LATEST
DATE IN THE DATA, not from today's calendar date, and the evidence says so.

An LLM can later be added in front of this (to rephrase questions), but it must
still output one of these templates - never raw SQL. See docs/security.md.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

from app.rbac import User, allowed_stores

EXAMPLES = [
    "What was total revenue last month?",
    "How many units did Chennai Central sell in the last 7 days?",
    "Top 5 products by revenue in September 2026",
    "Revenue by store this year",
    "Which category had the lowest sales last month?",
    "Stock of basmati rice in Madurai",
    "Forecast toor dal for the next 2 weeks",
    "Show alerts for Coimbatore",
]

UNSAFE = re.compile(r"\b(drop|delete|insert|alter|truncate|attach|pragma|exec|grant|update\s+\w+\s+set)\b|;|--|/\*",
                    re.I)

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})  # jan, feb, ...
MONTHS["sept"] = 9
STOPWORDS = {"pack", "powder", "1kg", "5kg", "500g", "250g", "bar", "the"}

DIMENSIONS = {"store": ("st.store_name", "store"), "category": ("p.category", "category"),
              "product": ("p.product_name", "product")}

SQL_TOTAL = ("SELECT ROUND(SUM(s.revenue),2) AS revenue, SUM(s.units_sold) AS units, COUNT(*) AS rows_used, "
             "MIN(s.date) AS first_date, MAX(s.date) AS last_date "
             "FROM sales s JOIN products p ON p.sku=s.sku JOIN stores st ON st.store_id=s.store_id "
             "WHERE s.date BETWEEN ? AND ?{filters}")
SQL_BREAKDOWN = ("SELECT {dim} AS {name}, ROUND(SUM(s.revenue),2) AS revenue, SUM(s.units_sold) AS units, "
                 "COUNT(*) AS rows_used FROM sales s JOIN products p ON p.sku=s.sku "
                 "JOIN stores st ON st.store_id=s.store_id WHERE s.date BETWEEN ? AND ?{filters} "
                 "GROUP BY {dim} ORDER BY {metric} {order} LIMIT ?")
SQL_STOCK = ("SELECT st.store_name, p.product_name, i.stock_on_hand, i.date AS as_of "
             "FROM inventory i JOIN products p ON p.sku=i.sku JOIN stores st ON st.store_id=i.store_id "
             "WHERE i.date = (SELECT MAX(date) FROM inventory){filters} ORDER BY st.store_name, p.product_name")


@dataclass
class Answer:
    understood: bool
    text: str
    table: pd.DataFrame | None = None
    evidence: dict = field(default_factory=dict)

    def to_dict(self):
        return {"understood": self.understood, "text": self.text, "evidence": self.evidence,
                "table": None if self.table is None else self.table.to_dict("records")}


def _not_understood(reason: str) -> Answer:
    return Answer(False, f"I can't answer that reliably: {reason}\nTry questions like:\n- " + "\n- ".join(EXAMPLES),
                  evidence={"reason": reason})


# ------------------------------------------------------------------ parsing helpers
def _word(q: str, w: str) -> bool:
    return re.search(rf"\b{re.escape(w)}\b", q) is not None


def parse_period(q: str, data_min: date, as_of: date) -> tuple[date, date, str]:
    def month_range(y, m):
        start = date(y, m, 1)
        end = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
        return start, end

    m = re.search(r"(\d{4}-\d{2}-\d{2})\s*(?:to|-|and|until)\s*(\d{4}-\d{2}-\d{2})", q)
    if m:
        return date.fromisoformat(m.group(1)), date.fromisoformat(m.group(2)), "dates given in the question"
    m = re.search(r"(?:last|past|previous)\s+(\d+)\s+(day|week|month)s?", q)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        days = n * {"day": 1, "week": 7, "month": 30}[unit]
        return as_of - timedelta(days=days - 1), as_of, f"last {days} days up to the latest data date"
    if _word(q, "yesterday") or _word(q, "today") or "last day" in q or "latest day" in q:
        return as_of, as_of, "the latest day in the data"
    if re.search(r"\b(last|past|previous) week\b", q):
        return as_of - timedelta(days=6), as_of, "last 7 days up to the latest data date"
    if _word(q, "this week"):
        start = as_of - timedelta(days=as_of.weekday())
        return start, as_of, "this week (Monday to latest data date)"
    if re.search(r"\b(last|previous) month\b", q):
        # most recent COMPLETE calendar month in the data
        nxt = as_of + timedelta(days=1)
        if nxt.month != as_of.month:
            s, e = month_range(as_of.year, as_of.month)
        else:
            first = as_of.replace(day=1) - timedelta(days=1)
            s, e = month_range(first.year, first.month)
        return s, e, "the most recent complete month in the data"
    if _word(q, "this month"):
        return as_of.replace(day=1), as_of, "this month up to the latest data date"
    if _word(q, "this year") or _word(q, "ytd") or "year to date" in q:
        return date(as_of.year, 1, 1), as_of, "this calendar year up to the latest data date"
    if re.search(r"\b(last|previous) year\b", q):
        return date(as_of.year - 1, 1, 1), date(as_of.year - 1, 12, 31), "the previous calendar year"
    for name, num in sorted(MONTHS.items(), key=lambda kv: -len(kv[0])):
        mm = re.search(rf"\b{name}\b\s*(\d{{4}})?", q)
        if mm:
            if name == "may" and not mm.group(1) and re.search(r"\bmay (i|you|we)\b", q):
                continue
            year = int(mm.group(1)) if mm.group(1) else (as_of.year if num <= as_of.month else as_of.year - 1)
            s, e = month_range(year, num)
            return s, e, f"{s.strftime('%B %Y')}"
    return data_min, as_of, "all available data"


def match_stores(q: str, stores: pd.DataFrame) -> list[str]:
    found = []
    for r in stores.itertuples():
        names = [r.store_id.lower(), r.store_name.lower(), r.store_name.split()[0].lower()]
        if isinstance(r.city, str):
            names.append(r.city.lower())
        if any(_word(q, n) for n in names):
            found.append(r.store_id)
    return found


def match_products(q: str, products: pd.DataFrame) -> list[str]:
    exact = [r.sku for r in products.itertuples() if _word(q, r.sku.lower()) or r.product_name.lower() in q]
    if exact:
        return exact
    scores = {}
    for r in products.itertuples():
        words = [w for w in re.findall(r"[a-z]+", r.product_name.lower()) if len(w) >= 3 and w not in STOPWORDS]
        s = sum(_word(q, w) for w in words)
        if s:
            scores[r.sku] = s
    if not scores:
        return []
    top = max(scores.values())
    return [k for k, v in scores.items() if v == top]


def match_category(q: str, products: pd.DataFrame) -> str | None:
    for c in products["category"].dropna().unique():
        if _word(q, c.lower()):
            return c
    return None


# ------------------------------------------------------------------ main entry
def answer_question(question: str, db, user: User) -> Answer:
    q = " " + question.lower().strip() + " "
    if not question.strip():
        return _not_understood("the question is empty.")
    if UNSAFE.search(question):
        db.audit(user.username, "blocked_query", question[:200])
        return Answer(False, "Blocked: this assistant only reads data through fixed, read-only templates. "
                             "Commands that change or delete data are not accepted.",
                      evidence={"reason": "unsafe pattern"})

    allowed = allowed_stores(user)
    stores_df = db.stores(allowed)
    all_stores_df = db.stores()
    products_df = db.products()
    dmin, dmax = db.date_range(allowed)
    if dmax is None:
        return _not_understood("there is no sales data loaded yet.")
    data_min, as_of = date.fromisoformat(dmin), date.fromisoformat(dmax)

    # filters (match against ALL stores so we can tell the user about access problems)
    store_ids = match_stores(q, all_stores_df)
    if allowed is not None:
        denied = [s for s in store_ids if s not in allowed]
        if denied:
            db.audit(user.username, "denied_store", ",".join(denied))
            return Answer(False, f"You don't have access to store(s): {', '.join(denied)}.",
                          evidence={"reason": "access denied", "requested": denied})
    sku_ids = match_products(q, products_df)
    category = match_category(q, products_df)
    if len(sku_ids) > 1 and not re.search(r"\b(top|by|which|each|per)\b", q):
        names = products_df.set_index("sku").loc[sku_ids, "product_name"].tolist()
        return Answer(False, "Your question matches more than one product: " + ", ".join(names) +
                      ". Please use the full product name or SKU.", evidence={"reason": "ambiguous product"})

    start, end, period_desc = parse_period(q, data_min, as_of)
    if start > end:
        return _not_understood("the date range is empty.")

    metric = "units" if re.search(r"\b(units?|qty|quantity|how many|pieces|volume)\b", q) else "revenue"

    # intent
    if re.search(r"\b(forecast|predict|projection|expected|expect|next \d+|next (week|month|fortnight))\b", q):
        return _forecast(q, db, user, allowed, store_ids, sku_ids, products_df)
    if re.search(r"\b(alerts?|exceptions?|issues?|problems?|anomal\w*)\b", q):
        return _alerts(db, allowed, store_ids, sku_ids)
    if re.search(r"\b(stock|inventory|on hand|in hand)\b", q):
        return _stock(db, allowed, store_ids, sku_ids, category)
    dim = None
    by = re.search(r"\b(?:by|per|each|which|what)\s+(store|branch|shop|category|categories|product|item|sku)", q)
    if by:
        dim = {"branch": "store", "shop": "store", "categories": "category", "item": "product", "sku": "product"}.get(by.group(1), by.group(1))
    elif re.search(r"\b(top|best|highest|lowest|worst|bottom|least)\b", q):
        dim = "store" if re.search(r"\b(stores|branches)\b", q) else (
            "category" if re.search(r"\bcategor", q) else "product")
    if dim:
        return _breakdown(q, db, dim, metric, start, end, period_desc, allowed, store_ids, sku_ids, category)
    if re.search(r"\b(revenue|sales|sold|sell|turnover|units?|income|how much|how many|total)\b", q):
        return _total(db, metric, start, end, period_desc, allowed, store_ids, sku_ids, category)
    return _not_understood("I could not find a known metric (revenue, units, stock, forecast or alerts).")


def _filters(allowed, store_ids, sku_ids, category, alias="s"):
    sql, params, desc = "", [], []
    stores = store_ids or allowed
    if stores is not None:
        sql += f" AND {alias}.store_id IN ({','.join('?' * len(stores))})" if stores else " AND 1=0"
        params += list(stores)
        if store_ids:
            desc.append("store " + ", ".join(store_ids))
        else:
            desc.append("your stores only")
    if sku_ids:
        sql += f" AND {alias}.sku IN ({','.join('?' * len(sku_ids))})"
        params += list(sku_ids)
        desc.append("product " + ", ".join(sku_ids))
    if category:
        sql += " AND p.category = ?"
        params.append(category)
        desc.append(f"category {category}")
    return sql, params, desc


def _money(x):
    return "₹0" if x is None or pd.isna(x) else f"₹{x:,.0f}"


def _total(db, metric, start, end, period_desc, allowed, store_ids, sku_ids, category):
    f_sql, f_params, desc = _filters(allowed, store_ids, sku_ids, category)
    sql = SQL_TOTAL.format(filters=f_sql)
    params = [start.isoformat(), end.isoformat()] + f_params
    row = db.query(sql, params).iloc[0]
    scope = ", ".join(desc) if desc else "all stores and products"
    if not row["rows_used"]:
        text = f"No sales found for {scope} between {start} and {end}."
    elif metric == "units":
        text = f"{int(row['units']):,} units sold ({scope}, {start} to {end})."
    else:
        text = f"Total revenue was {_money(row['revenue'])} ({scope}, {start} to {end})."
    return Answer(True, text, pd.DataFrame([row]), {
        "interpretation": f"total {metric}; {scope}; period = {period_desc}",
        "template": "SQL_TOTAL", "sql": sql, "params": params,
        "data_period": f"{row['first_date']} to {row['last_date']}" if row["rows_used"] else None,
        "rows_used": int(row["rows_used"] or 0),
        "relative_dates_based_on": "latest date in the data"})


def _breakdown(q, db, dim, metric, start, end, period_desc, allowed, store_ids, sku_ids, category):
    n = int(m.group(1)) if (m := re.search(r"\b(?:top|bottom|best|worst)\s+(\d+)", q)) else (5 if dim == "product" else 50)
    n = max(1, min(n, 50))
    order = "ASC" if re.search(r"\b(lowest|worst|bottom|least|slowest)\b", q) else "DESC"
    col, name = DIMENSIONS[dim]
    f_sql, f_params, desc = _filters(allowed, store_ids, sku_ids if dim != "product" else [], category)
    sql = SQL_BREAKDOWN.format(dim=col, name=name, filters=f_sql, metric=metric, order=order)
    params = [start.isoformat(), end.isoformat()] + f_params + [n]
    df = db.query(sql, params)
    scope = ", ".join(desc) if desc else "all stores"
    if df.empty:
        text = f"No sales found for {scope} between {start} and {end}."
    else:
        first = df.iloc[0]
        val = _money(first["revenue"]) if metric == "revenue" else f"{int(first['units']):,} units"
        word = "Lowest" if order == "ASC" else "Highest"
        text = (f"{word} {dim} by {metric} ({start} to {end}, {scope}): {first[name]} with {val}. "
                f"Showing {len(df)} {dim}(s).")
    return Answer(True, text, df.drop(columns="rows_used") if not df.empty else df, {
        "interpretation": f"{metric} by {dim}, {'lowest' if order == 'ASC' else 'highest'} first, limit {n}; "
                          f"{scope}; period = {period_desc}",
        "template": "SQL_BREAKDOWN", "sql": sql, "params": params,
        "rows_used": int(df["rows_used"].sum()) if not df.empty else 0,
        "data_period": f"{start} to {end}", "relative_dates_based_on": "latest date in the data"})


def _stock(db, allowed, store_ids, sku_ids, category):
    f_sql, f_params, desc = _filters(allowed, store_ids, sku_ids, category, alias="i")
    sql = SQL_STOCK.format(filters=f_sql)
    df = db.query(sql, f_params)
    if df.empty:
        return Answer(True, "No stock records found for that selection.", df,
                      {"template": "SQL_STOCK", "sql": sql, "params": f_params, "rows_used": 0})
    as_of = df["as_of"].iloc[0]
    if len(df) == 1:
        r = df.iloc[0]
        text = f"{r['product_name']} at {r['store_name']}: {int(r['stock_on_hand']):,} units on hand (as of {as_of})."
    else:
        text = f"Stock on hand as of {as_of}: {int(df['stock_on_hand'].sum()):,} units across {len(df)} store-product rows."
    return Answer(True, text, df, {"interpretation": "latest stock on hand; " + (", ".join(desc) or "all"),
                                   "template": "SQL_STOCK", "sql": sql, "params": f_params,
                                   "rows_used": len(df), "data_period": f"snapshot {as_of}"})


def _forecast(q, db, user, allowed, store_ids, sku_ids, products_df):
    from app.forecast import build_series, forecast_series
    if len(sku_ids) > 1:
        return Answer(False, "Please name one product to forecast.", evidence={"reason": "several products"})
    m = re.search(r"next\s+(\d+)\s+(day|week)s?", q)
    if m:
        h = int(m.group(1)) * (7 if m.group(2) == "week" else 1)
    elif re.search(r"next (fortnight)", q):
        h = 14
    elif re.search(r"next week", q):
        h = 7
    else:
        h = 28
    h = max(1, min(h, 90))
    sales = db.sales(store_ids or allowed)
    store = store_ids[0] if len(store_ids) == 1 else None
    sku = sku_ids[0] if sku_ids else None
    series = build_series(sales, store, sku)
    if series.empty:
        return Answer(False, "No sales history for that selection.", evidence={"reason": "no data"})
    label = f"{store or 'selected stores'} / {sku or 'all products'}"
    res = forecast_series(series, horizon=h, label=label)
    total = res.forecast["forecast"].sum()
    pname = products_df.set_index("sku").loc[sku, "product_name"] if sku else "all products"
    text = (f"Forecast for {pname} ({store or 'all your stores'}), next {h} days after "
            f"{res.forecast['date'].min().date() - timedelta(days=1)}: about {total:,.0f} units in total. "
            f"Model: {res.model}. Daily ranges are in the table. This is an estimate - review before ordering.")
    return Answer(True, text, res.forecast.assign(date=res.forecast["date"].dt.strftime("%Y-%m-%d")), {
        "interpretation": f"unit forecast, {h} days, {label}",
        "template": "FORECAST", "model": res.model, "notes": res.notes,
        "backtest": res.backtest.to_dict("records"), "data_period": res.data_period,
        "rows_used": res.history_days})


def _alerts(db, allowed, store_ids, sku_ids):
    from app.alerts import run_alerts, alerts_frame
    stores = store_ids or allowed
    sales, inv = db.sales(stores), db.inventory(stores)
    alerts = run_alerts(sales, inv, db.products())
    if sku_ids:
        alerts = [a for a in alerts if a.sku in sku_ids]
    df = alerts_frame(alerts)
    if df.empty:
        text = "No exceptions found for that selection."
    else:
        c = df["severity"].value_counts()
        text = f"{len(df)} alert(s): {c.get('high', 0)} high, {c.get('medium', 0)} medium, {c.get('low', 0)} low."
    return Answer(True, text, df, {"interpretation": "rule-based alerts", "template": "ALERT_RULES",
                                   "data_period": f"up to {sales['date'].max().date() if not sales.empty else '-'}",
                                   "rows_used": len(sales)})
