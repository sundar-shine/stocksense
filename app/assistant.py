"""Chat assistant. Answers ONLY from the active (uploaded) dataset.

It is template-based, not a language model: it recognises a product name and an intent
(sold / revenue / stock / forecast / order / fast sellers) and fills a sentence from the
same numbers the dashboard shows. If the question is about something the file does not
contain, it says so instead of guessing.
"""
from __future__ import annotations

import re

import pandas as pd

from app.analytics import Engine
from app.nl_query import answer_question
from app.rbac import User

_ADMIN = User("web", "admin", [], "Web user")
EXAMPLES = ["Which products sell fastest?", "What should I order for tomorrow?",
            "How much stock is there for <product name>?", "How much did <product name> sell and what revenue?",
            "Forecast for <product name>"]


HELP_TEXT = """You can ask me things like these (about the file you uploaded):
- Which product sells the most / the least?  ·  Top 5 products  ·  Which product earns the most revenue?
- How much stock of <product>?  ·  Which products are running low on stock?
- Forecast for <product>  ·  How much will <product> sell next week?
- How many <product> do we need to order / restock?  ·  What should I order tomorrow?
- How much did <product> sell and what revenue?
- List the products  ·  Which shops do we have?  ·  Summary of my file
- Total sales last month  ·  Revenue by shop / by category"""


def _fmt(n):
    return "—" if n is None else f"{n:,}"


def _money(n):
    return "—" if n is None else f"₹{n:,}"


def _reply(text="", table=None, title=None, product=None) -> dict:
    """title (above) -> table -> text (the reason / explanation, shown BELOW the table)."""
    return {"title": title, "table": table, "text": text, "product": product}


def _prod_table(rows, rank=True) -> list[dict]:
    out = []
    for i, r in enumerate(rows):
        d = {"#": i + 1} if rank else {}
        d["Product"] = r["name"]
        d["Units sold"] = _fmt(r["units"])
        if r.get("revenue") is not None:
            d["Revenue"] = _money(r["revenue"])
        out.append(d)
    return out


def _find_products(q: str, e: Engine) -> list[str]:
    ql = " " + re.sub(r"[^a-z0-9 ]", " ", q.lower()) + " "
    hits = []
    for sku in e.sales["sku"].unique():
        name = re.sub(r"[^a-z0-9 ]", " ", e.name(sku).lower()).strip()
        code = str(sku).lower()
        if f" {name} " in ql or f" {code} " in ql:
            hits.append((len(name), sku))
    if hits:
        hits.sort(reverse=True)
        top = hits[0][0]
        return [s for ln, s in hits if ln == top]
    # partial: any significant word of the product name appears in the question
    words = {w for w in ql.split() if len(w) >= 4}
    scored = []
    for sku in e.sales["sku"].unique():
        nw = {w for w in re.sub(r"[^a-z0-9 ]", " ", e.name(sku).lower()).split() if len(w) >= 4}
        common = words & nw - {"stock", "sold", "sell", "sales", "order", "forecast", "about", "much", "many"}
        if common:
            scored.append((len(common), sku))
    if scored:
        scored.sort(reverse=True)
        best = scored[0][0]
        return [s for sc, s in scored if sc == best]
    return []


VOCAB = {"high", "highest", "highly", "fast", "fastest", "best", "top", "most", "popular", "selling", "sells", "sell", "sold",
         "product", "products", "item", "items", "revenue", "income", "earn", "earns", "earning", "lowest", "low", "slow",
         "slowest", "least", "worst", "stock", "order", "forecast", "tomorrow", "which", "what", "list", "show", "shops",
         "shop", "total", "sales", "units", "running", "out", "much", "many", "have", "need", "should", "demand", "weak",
         "bestseller", "bestselling", "moving", "profit", "biggest", "maximum", "minimum", "quantity", "highest",
         "restock", "reorder", "replenish", "purchase", "buy", "require", "left", "remaining", "available", "short", "shortage",
         "inventory", "predict", "expect", "upcoming", "future", "next", "week", "month", "today", "yesterday", "sale", "revenue",
         "worth", "value", "price", "category", "categories", "shops", "stores", "branch", "alert", "alerts", "problem", "issue",
         "slowest", "declining", "growing", "trend", "compare", "average", "daily", "weekly", "monthly", "there", "were", "would", "could", "last", "first", "past", "previous", "year", "days", "recent", "since"}
_SKIP = {"what", "this", "that", "with", "from", "your", "have", "much", "many", "give", "does", "tell"}


def _fix_typos(ql: str, e: Engine) -> str:
    """'produt' -> 'product', 'sellng' -> 'selling' ... so a small typo does not break the question."""
    import difflib
    vocab = set(VOCAB)
    for sku in e.sales["sku"].unique():
        vocab.update(w for w in re.findall(r"[a-z]{4,}", e.name(sku).lower()))
    out = []
    for w in re.findall(r"[a-z0-9]+|[^a-z0-9]+", ql):
        if re.fullmatch(r"[a-z]{4,}", w) and w not in vocab:
            m = difflib.get_close_matches(w, vocab, n=1, cutoff=0.78)
            w = m[0] if m else w
        out.append(w)
    return "".join(out)


_SELLISH = {"sell", "sells", "selling", "sold", "sales", "sale", "moving", "product", "products", "item", "items", "bestseller",
            "bestselling", "popular", "demand", "revenue", "income", "earn", "earns", "earning", "profit"}
_HIGH = {"high", "highest", "highly", "fast", "fastest", "best", "top", "most", "popular", "hot", "bestseller", "bestselling",
         "biggest", "maximum", "leading", "greatest", "good"}
_LOW = {"low", "lowest", "slow", "slowest", "least", "worst", "weak", "poor", "bottom", "minimum", "dead"}
_MONEY = {"revenue", "income", "earn", "earns", "earning", "money", "amount", "profit"}


def _ranking(toks: set, ql: str, e: Engine):
    """High/low selling questions, in any wording. Singular ('the product') gets a one-product answer."""
    if toks & {"stock", "inventory", "order", "forecast", "predict", "reorder"} or not (toks & _SELLISH):
        return None
    high, low = bool(toks & _HIGH), bool(toks & _LOW)
    if high == low:
        return None
    dim = "category" if toks & {"category", "categories"} else ("shop" if toks & {"shop", "shops", "store", "stores", "branch", "branches"} else None)
    if dim:
        s30 = e._sales(None, 30)
        key_col = "category" if dim == "category" else "store_name"
        if dim == "category" and s30["category"].isna().all():
            return {"text": "Your file has no category column, so I can't group by category.", "product": None}
        g = s30.groupby(key_col).agg(units=("units_sold", "sum"), revenue=("revenue", "sum"))
        by_money = bool(toks & _MONEY) and e.has_revenue
        g = g.sort_values("revenue" if by_money else "units", ascending=low)
        t = []
        for i, (n, r) in enumerate(g.head(8).iterrows()):
            d = {"#": i + 1, "Category" if dim == "category" else "Shop": n, "Units sold": _fmt(int(r.units))}
            if e.has_revenue:
                d["Revenue"] = _money(int(r.revenue))
            t.append(d)
        top = g.index[0]
        nm = "categories" if dim == "category" else "shops"
        return _reply(f"Ranked by {'revenue' if by_money else 'units sold'} over the last 30 days of your file. "
                      f"{top} is {'first' if high else 'last'}; sorted {'highest' if high else 'lowest'} first.",
                      t, f"{'Highest' if high else 'Lowest'}-selling {nm}")
    rows = e.product_rows(days=30)
    if not rows:
        return None
    by_money = bool(toks & _MONEY) and e.has_revenue
    key = (lambda r: r["revenue"] or 0) if by_money else (lambda r: r["units"])
    rows = sorted(rows, key=key, reverse=high)
    what = "revenue" if by_money else "units sold"
    kind = "highest" if high else "lowest"
    single = "products" not in toks and "items" not in toks
    first = rows[0]
    n = 3 if single else 5
    t = _prod_table(rows[:n])
    why = (f"Ranked by {what} over the last 30 days of your file ({e.last_date.date()} is the last day). "
           f"{first['name']} is {'first' if high else 'last'}: {_fmt(first['units'])} units"
           + (f" and {_money(first['revenue'])} revenue" if first["revenue"] is not None else "") + ".")
    if not by_money and e.has_revenue and rows:
        top_rev = max(rows, key=lambda r: r["revenue"] or 0)
        if top_rev["sku"] != first["sku"] and high:
            why += f" Note: by revenue the top product is {top_rev['name']} ({_money(top_rev['revenue'])}), because its price is higher."
    title = (f"The {kind}-selling product is {first['name']}" if single else f"{kind.capitalize()}-selling products") + f" (by {what})"
    return _reply(why, t, title, first["sku"] if single else None)


def answer(question: str, ws) -> dict:
    res = _answer(question, ws)
    res.setdefault("title", None)
    res.setdefault("table", None)
    return res


def _answer(question: str, ws) -> dict:
    q = question.strip()
    if not ws.has_data:
        return {"text": "No file is loaded yet. Upload your sales/stock file first, then ask me about it.", "product": None}
    e = Engine(ws.db, ws.settings)
    ql = q.lower()
    if not q:
        return {"text": "Type a question about your uploaded data.", "product": None}

    ql = _fix_typos(ql, e)
    if re.search(r"\b(help|what can (i|you)|how to use|examples?|what (all )?(can|do) (i|you))\b", ql) and not _find_products(ql, e):
        return {"text": HELP_TEXT, "product": None}
    if re.search(r"\b(low|running out|run out|short|shortage|out of stock|finish|finishing|lowest)\b", ql) and \
            re.search(r"\b(stock|inventory)\b|running out|out of stock", ql) and not _find_products(ql, e):
        if not e.has_stock:
            return {"text": "Your file has no stock data, so I can't tell what is running low.", "product": None}
        rows = [r for r in e.product_rows() if r["stock"] is not None]
        rows.sort(key=lambda r: (r["cover_days"] if r["cover_days"] is not None else 9999))
        t = [{"#": i + 1, "Product": r["name"], "Stock now": _fmt(r["stock"]), "Sells per day": r["per_day"],
              "Days of stock left": r["cover_days"], "Status": r["status"]} for i, r in enumerate(rows[:8])]
        return _reply(f"These are the products with the fewest days of stock left. Days left = stock now ÷ average units sold per day "
                      f"(last 28 days). New stock takes {e.lead} days to arrive, so anything below {e.lead} days needs an order now.",
                      t, "Products closest to running out")
    toks = set(re.findall(r"[a-z0-9]+", ql))
    rk = _ranking(toks, ql, e)
    if rk:
        return rk

    # questions about the file itself: which products / shops / dates / how big
    if re.search(r"\b(list|show|give|display|what|which|all|how many|number of|count)\b", ql) and \
            re.search(r"\b(products?|items?|skus?)\b", ql) and not _find_products(ql, e) and \
            not re.search(r"\b(fast|best|top|sell|sold|selling|order|buy|stock|forecast|revenue|slow|low)\b", ql):
        rows = e.product_rows()
        more = f" Showing the first 100; the Products page has all of them." if len(rows) > 100 else ""
        return _reply(f"Your file has {len(rows)} different products. Units and revenue are for the last 30 days, sorted by units sold.{more}",
                      _prod_table(rows[:100]), "Products in your file")
    if re.search(r"\b(shops?|stores?|branch(es)?|outlets?|locations?)\b", ql) and re.search(r"\b(list|show|which|what|how many|all|have)\b", ql):
        sh = e.shops()
        s30 = e._sales(None, 30).groupby("store_name").agg(u=("units_sold", "sum"), r=("revenue", "sum"))
        t = []
        for i, x in enumerate(sh):
            d = {"#": i + 1, "Shop": x["name"]}
            if x["name"] in s30.index:
                d["Units sold (30 days)"] = _fmt(int(s30.loc[x["name"], "u"]))
                if e.has_revenue:
                    d["Revenue (30 days)"] = _money(int(s30.loc[x["name"], "r"]))
            t.append(d)
        return _reply(f"Your file has {len(sh)} shop(s).", t, "Shops in your file")
    if re.search(r"\b(summary|summarise|summarize|overview|about (my|the) (file|data)|what('s| is) in)\b", ql) or \
            re.search(r"\b(date range|which dates|what dates|how many (rows|days))\b", ql):
        sm = ws.summary()
        t = [{"Item": "File", "Value": ", ".join(f["file"] for f in sm["files"])},
             {"Item": "Dates", "Value": f"{sm['date_from']} to {sm['date_to']}"},
             {"Item": "Products", "Value": _fmt(sm["products"])}, {"Item": "Shops", "Value": _fmt(sm["shops"])},
             {"Item": "Sales rows", "Value": _fmt(sm["sales_rows"])},
             {"Item": "Stock rows", "Value": _fmt(sm["stock_rows"]) if sm["stock_rows"] else "none"}]
        return _reply("This is everything the dashboard and the chat can see. Nothing outside this file is used.", t, "Summary of your file")

    prods = _find_products(ql, e)
    if len(prods) > 1:
        names = ", ".join(e.name(s) for s in prods[:5])
        return {"text": f"That matches more than one product in your file: {names}. Which one do you mean?", "product": None}

    if prods:
        sku = prods[0]
        d = e.product_detail(sku)
        o = d["order"]
        nm = d["name"]
        wants = {
            "stock": re.search(r"\b(stock|inventory|available|left|remaining|on hand|in hand)\b", ql) and not re.search(r"\b(restock|reorder|replenish)\b", ql),
            "forecast": re.search(r"\b(forecast|predict|expect|next|will|demand|tomorrow|upcoming|future)\b", ql),
            "order": re.search(r"\b(order|buy|purchase|reorder|restock|replenish|procure|need|require|required)\b", ql),
            "sold": re.search(r"\b(sold|sale|sales|revenue|income|units|earn|earns|earned)\b", ql),
        }
        if not wants["sold"] and re.search(r"\b(sell|sells|selling)\b", ql) and not (wants["forecast"] or wants["order"]):
            wants["sold"] = True
        t, why = [], []
        none = not any(wants.values())
        if wants["sold"] or none:
            r, tt = d["sold_recent"], d["sold_total"]
            t.append({"Measure": "Units sold (whole file)", "Value": _fmt(tt["units"])})
            if tt["revenue"] is not None:
                t.append({"Measure": "Revenue (whole file)", "Value": _money(tt["revenue"])})
            t.append({"Measure": f"Units sold (last {r['days']} days)", "Value": _fmt(r["units"])})
            if r["revenue"] is not None:
                t.append({"Measure": f"Revenue (last {r['days']} days)", "Value": _money(r["revenue"])})
            why.append(f"Sales are added up from every row of {nm} in your file ({d['first_sale']} to {d['last_date']})."
                       + ("" if tt["revenue"] is not None else " Your file has no price/amount column, so revenue is not available."))
        if wants["stock"] or none:
            if o["stock"] is None:
                why.append(f"Your file has no stock data for {nm}.")
            else:
                t.append({"Measure": "Stock now", "Value": _fmt(o["stock"])})
                if o["cover_days"]:
                    t.append({"Measure": "Days of stock left", "Value": o["cover_days"]})
                why.append(f"Stock is the latest closing stock in your file" + (f" (≈ {o['cover_days']} days of sales at the recent pace)." if o["cover_days"] else "."))
        if wants["forecast"] or wants["order"] or none:
            f = d["forecast"]
            t.append({"Measure": "Expected tomorrow", "Value": f"{o['tomorrow']:.0f} units"})
            t.append({"Measure": "Forecast next 7 days", "Value": f"{_fmt(f['next7'])} units"})
            if f["revenue_next7"] is not None:
                t.append({"Measure": "Forecast revenue next 7 days", "Value": _money(f["revenue_next7"])})
            why.append(f"Forecast uses the '{d['model']}' model, chosen by back-testing on your own history"
                       + (f" (≈ {d['accuracy_pct']:.0f}% accurate in the test)." if d["accuracy_pct"] is not None else "."))
        if wants["order"] or wants["forecast"] or none:
            if o["order"] is None:
                why.append("I can't suggest an order quantity because the file has no stock data.")
            else:
                t.append({"Measure": "Suggested order", "Value": f"{_fmt(o['order'])} units" if o["order"] else "No order needed"})
                if o["order"]:
                    why.append(f"Order = expected demand for the next {e.lead + e.safety} days ({e.lead} delivery + {e.safety} safety) "
                               f"= {_fmt(o['need'])} units, minus stock {_fmt(o['stock'])} = {_fmt(o['order'])}.")
                else:
                    why.append(f"No order needed: stock {_fmt(o['stock'])} covers the {_fmt(o['need'])} units expected in the next {e.lead + e.safety} days.")
        return _reply(" ".join(why), t, nm, sku)

    if re.search(r"\b(fast|fastest|best|top|most|popular|hot|quick)\b", ql) and re.search(r"\b(sell|sells|sold|selling|sellers|moving|products?|items?)\b", ql):
        rows = e.product_rows(days=30)[:5]
        return _reply("Ranked by units sold in the last 30 days of your file.", _prod_table(rows), "Fastest-selling products")

    if re.search(r"\b(order|buy|purchase|reorder|restock|replenish|procure)\b", ql) or "tomorrow" in ql:
        if not e.has_stock:
            return {"text": "Your file has no stock/inventory data, so I can forecast sales but cannot say how much to order. "
                            "Upload a stock file too.", "product": None}
        ov = e.overview()
        rows = ov["orders"][:6]
        if not rows:
            return {"text": "Nothing needs ordering right now: stock covers the expected demand for every product.", "product": None}
        t = [{"#": i + 1, "Product": r["name"], "Stock now": _fmt(r["stock"]), "Expected tomorrow": f"{r['tomorrow']:.0f}",
              "Next 7 days": _fmt(r["next7"]), "Order quantity": _fmt(r["order"]), "Status": r["status"]} for i, r in enumerate(rows)]
        return _reply(f"Order = forecast demand for {e.lead + e.safety} days ({e.lead} days delivery + {e.safety} safety days) minus stock now. "
                      f"Planning from {ov['tomorrow_date']}, the day after your file ends. Products needing an order: {len(ov['orders'])}.",
                      t, "What to order")

    # general numbers (totals, periods) go to the safe fixed-template query engine
    qq = question if e.has_revenue else re.sub(r"\b(revenue|sales|income)\b", "units", question, flags=re.I)
    try:
        a = answer_question(qq, ws.db, _ADMIN)
    except Exception:  # never show a stack trace in the chat
        a = None
    if a is not None and a.understood:
        text = a.text
        table = None
        if a.table is not None and len(a.table) > 1:
            tb = a.table.head(10).copy()
            for c in tb.columns:
                if pd.api.types.is_float_dtype(tb[c]):
                    tb[c] = tb[c].map(lambda v: f"{v:,.0f}" if pd.notna(v) else "—")
            table = tb.astype(str).to_dict("records")
        if not e.has_revenue and re.search(r"\b(revenue|sales|income)\b", question, re.I):
            text = "(Your file has no price/amount column, so I'm showing units.) " + text
        return _reply(text, table)
    return {"text": "I can only answer from the file you uploaded, and I couldn't find that in it.\n" + HELP_TEXT,
            "product": None}
