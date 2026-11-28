"""Numbers behind the dashboard: fast sellers, stock, forecast, what to order, product detail.

Everything is computed ONLY from the active dataset (see app/workspace.py).

Order suggestion (docs/order_formula.md):
    need  = forecast demand for the next (lead_time + safety) days
    order = max(0, ceil(need - stock on hand))
"Tomorrow" means the day after the LAST date in the uploaded data.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
import pandas as pd

from app.forecast import MODEL_EXPLANATION, build_series, forecast_series

FULL_MODEL_LIMIT = 60      # products beyond this many (by volume) use the quick average model in lists
HORIZON = 28


def _num(x, nd=0):
    if x is None or (isinstance(x, float) and (np.isnan(x) or np.isinf(x))):
        return None
    return round(float(x), nd) if nd else int(round(float(x)))


class Engine:
    def __init__(self, db, settings: dict):
        self.db = db
        self.lead = int(settings.get("lead_time_days", 7))
        self.safety = int(settings.get("safety_days", 2))
        self.overstock = int(settings.get("overstock_days", 30))
        self.sales = db.sales()
        self.inv = db.inventory()
        self.products = db.products().set_index("sku") if len(db.products()) else pd.DataFrame()
        self.has_revenue = bool(len(self.sales)) and self.sales["revenue"].notna().any()
        self.has_stock = len(self.inv) > 0
        self._fc: dict = {}
        self.last_date = self.sales["date"].max() if len(self.sales) else None
        self._stock = self._latest_stock()
        vol = self.sales.groupby("sku")["units_sold"].sum().sort_values(ascending=False) if len(self.sales) else pd.Series(dtype=float)
        self._full = set(vol.index[:FULL_MODEL_LIMIT])

    # ---------------------------------------------------------------- helpers
    def name(self, sku):
        try:
            return str(self.products.loc[sku, "product_name"])
        except KeyError:
            return sku

    def category(self, sku):
        try:
            c = self.products.loc[sku, "category"]
            return None if c is None or (isinstance(c, float) and np.isnan(c)) else str(c)
        except KeyError:
            return None

    def _latest_stock(self) -> pd.DataFrame:
        if not self.has_stock:
            return pd.DataFrame(columns=["store_id", "store_name", "sku", "stock_on_hand", "date"])
        inv = self.inv.sort_values("date")
        return inv.groupby(["store_id", "sku"], as_index=False).last()

    def stock_of(self, sku, store=None):
        if not self.has_stock:
            return None
        s = self._stock[self._stock["sku"] == sku]
        if store:
            s = s[s["store_id"] == store]
        return None if s.empty else _num(s["stock_on_hand"].sum())

    def _sales(self, store=None, days=None):
        s = self.sales
        if store:
            s = s[s["store_id"] == store]
        if days and self.last_date is not None:
            s = s[s["date"] > self.last_date - pd.Timedelta(days=days)]
        return s

    def forecast(self, sku, store=None):
        key = (sku, store)
        if key in self._fc:
            return self._fc[key]
        series = build_series(self.sales, store, sku)
        if sku in self._full or store is not None:
            res = forecast_series(series, HORIZON, 3, self.name(sku))
            fc = res.forecast
            out = {"model": res.model, "forecast": fc, "backtest": res.backtest, "notes": res.notes,
                   "history": series, "quick": False}
        else:   # quick: 28-day average, flat. Good enough for a long tail list.
            avg = float(series.tail(28).mean()) if len(series) else 0.0
            fut = pd.date_range(series.index.max() + pd.Timedelta(days=1), periods=HORIZON, freq="D")
            fc = pd.DataFrame({"date": fut, "forecast": round(avg, 2), "lower_80": round(avg * 0.7, 2),
                               "upper_80": round(avg * 1.3, 2)})
            out = {"model": "moving_avg_28", "forecast": fc, "backtest": pd.DataFrame(),
                   "notes": ["Quick estimate (28-day average) for a low-volume product."], "history": series,
                   "quick": True}
        self._fc[key] = out
        return out

    def order_for(self, sku, store=None) -> dict:
        f = self.forecast(sku, store)["forecast"]["forecast"].values
        stock = self.stock_of(sku, store)
        need = float(f[: self.lead + self.safety].sum())
        order = None if stock is None else max(0, math.ceil(need - stock))
        avg = float(self.forecast(sku, store)["history"].tail(28).mean())
        cover = None if stock is None or avg <= 0 else round(stock / avg, 1)
        if stock is None:
            status = "No stock data"
        elif stock <= 0:
            status = "Out of stock"
        elif order and cover is not None and cover < self.lead:
            status = "Order now"
        elif order:
            status = "Order soon"
        elif cover is not None and cover > self.overstock:
            status = "Overstock"
        else:
            status = "OK"
        return {"tomorrow": round(float(f[0]), 1), "next7": _num(f[:7].sum()), "need": _num(need),
                "stock": stock, "order": order, "cover_days": cover, "status": status}

    # ---------------------------------------------------------------- lists
    def product_rows(self, store=None, days=None) -> list[dict]:
        s = self._sales(store, days)
        if s.empty:
            return []
        g = s.groupby("sku").agg(units=("units_sold", "sum"), revenue=("revenue", "sum"))
        days_span = max(1, (s["date"].max() - s["date"].min()).days + 1)
        rows = []
        for sku, r in g.sort_values("units", ascending=False).iterrows():
            o = self.order_for(sku, store)
            rows.append({"sku": sku, "name": self.name(sku), "category": self.category(sku),
                         "units": _num(r["units"]), "revenue": _num(r["revenue"]) if self.has_revenue else None,
                         "per_day": round(float(r["units"]) / days_span, 1), **o})
        return rows

    def overview(self, store=None, days=30) -> dict:
        s = self._sales(store, days)
        rows = self.product_rows(store, days)
        trend = build_series(self.sales, store, None)
        hist = trend.tail(max(days, 14))
        total_fc = None
        if len(trend):
            fut = pd.date_range(trend.index.max() + pd.Timedelta(days=1), periods=14, freq="D")
            tot = np.zeros(14)
            lo = np.zeros(14)
            hi = np.zeros(14)
            for r in rows:
                f = self.forecast(r["sku"], store)["forecast"].head(14)
                tot += f["forecast"].values
                lo += f["lower_80"].values
                hi += f["upper_80"].values
            total_fc = {"dates": [d.strftime("%Y-%m-%d") for d in fut], "forecast": np.round(tot, 1).tolist(),
                        "lower": np.round(lo, 1).tolist(), "upper": np.round(hi, 1).tolist()}
        need_order = [r for r in rows if r["order"]]
        need_order.sort(key=lambda r: ({"Out of stock": 0, "Order now": 1, "Order soon": 2}.get(r["status"], 3), -r["order"]))
        stock_units = None
        if self.has_stock:
            st = self._stock if not store else self._stock[self._stock["store_id"] == store]
            stock_units = _num(st["stock_on_hand"].sum())
        return {
            "kpis": {"revenue": _num(s["revenue"].sum()) if self.has_revenue else None,
                     "units": _num(s["units_sold"].sum()), "products": int(s["sku"].nunique()),
                     "stock_units": stock_units, "to_order": len(need_order) if self.has_stock else None,
                     "out_of_stock": sum(1 for r in rows if r["status"] == "Out of stock") if self.has_stock else None,
                     "overstock": sum(1 for r in rows if r["status"] == "Overstock") if self.has_stock else None},
            "period": {"days": days, "from": s["date"].min().strftime("%Y-%m-%d") if len(s) else None,
                       "to": self.last_date.strftime("%Y-%m-%d") if self.last_date is not None else None},
            "tomorrow_date": (self.last_date + pd.Timedelta(days=1)).strftime("%Y-%m-%d") if self.last_date is not None else None,
            "trend": {"dates": [d.strftime("%Y-%m-%d") for d in hist.index], "units": hist.round(1).tolist()},
            "forecast": total_fc,
            "fast": rows[:8],
            "slow": rows[-5:][::-1] if len(rows) > 12 else [],
            "orders": need_order[:12] if self.has_stock else [],
            "n_products": len(rows),
            "settings": {"lead_time_days": self.lead, "safety_days": self.safety, "overstock_days": self.overstock},
        }

    # ---------------------------------------------------------------- new views
    def order_list(self, store=None) -> list[dict]:
        """EVERY product that needs an order (not just the top few), most urgent first."""
        rows = [r for r in self.product_rows(store) if r["order"]]
        rows.sort(key=lambda r: ({"Out of stock": 0, "Order now": 1, "Order soon": 2}.get(r["status"], 3), -r["order"]))
        return rows

    def shop_orders(self) -> list[dict]:
        """Order list for each shop separately (one forecast per shop+product)."""
        out = []
        for sh in self.shops():
            for r in self.order_list(sh["id"]):
                out.append({"shop": sh["name"], **r})
        return out

    def category_rows(self, store=None, days=30) -> list[dict]:
        s = self._sales(store, days)
        if s.empty or s["category"].isna().all():
            return []
        g = s.groupby(s["category"].fillna("Uncategorised")).agg(
            units=("units_sold", "sum"), revenue=("revenue", "sum"), products=("sku", "nunique"))
        tot_u, tot_r = float(g["units"].sum()), float(g["revenue"].sum())
        out = []
        for name, r in g.sort_values("revenue" if self.has_revenue else "units", ascending=False).iterrows():
            out.append({"category": name, "products": int(r["products"]), "units": _num(r["units"]),
                        "revenue": _num(r["revenue"]) if self.has_revenue else None,
                        "share_pct": round(float(100 * (r["revenue"] / tot_r if self.has_revenue and tot_r else r["units"] / tot_u)), 1)})
        return out

    def alerts(self) -> list[dict]:
        """Stock and sales-pattern alerts. Lead time = your 'delivery days' setting (the file has none)."""
        from app.alerts import run_alerts
        prods = self.db.products().copy()
        prods["lead_time_days"] = prods["lead_time_days"].fillna(self.lead)
        res = run_alerts(self.sales, self.inv, prods, rules={"overstock_days": self.overstock})
        return [{"severity": a.severity, "type": a.rule, "shop": a.store_name, "product": a.product_name,
                 "message": a.message} for a in res]

    def shops(self) -> list[dict]:
        if self.sales.empty:
            return []
        g = self.sales.groupby(["store_id", "store_name"], as_index=False).size()
        return [{"id": r.store_id, "name": r.store_name} for r in g.itertuples()]

    # ---------------------------------------------------------------- one product
    def find_product(self, text: str):
        """Exact sku / name first, then a contained-words match. Returns a sku or None."""
        t = str(text).strip().lower()
        for sku in self.sales["sku"].unique():
            if t == str(sku).lower() or t == self.name(sku).lower():
                return sku
        return None

    def product_detail(self, sku, store=None, days=30) -> dict | None:
        s_all = self._sales(store)
        s_all = s_all[s_all["sku"] == sku]
        if s_all.empty:
            return None
        f = self.forecast(sku, store)
        o = self.order_for(sku, store)
        recent = s_all[s_all["date"] > self.last_date - pd.Timedelta(days=days)]
        hist = f["history"].tail(90)
        fc = f["forecast"].head(14)
        by_shop = []
        for (sid, sname), g in s_all.groupby(["store_id", "store_name"]):
            by_shop.append({"shop": sname, "units": _num(g["units_sold"].sum()),
                            "revenue": _num(g["revenue"].sum()) if self.has_revenue else None,
                            "stock": self.stock_of(sku, sid)})
        bt = f["backtest"]
        acc = None
        if len(bt):
            best = bt[bt["model"] == f["model"]]
            if len(best) and best.iloc[0].get("wape") is not None:
                acc = round(100 - float(best.iloc[0]["wape"]), 0)
        price = s_all["unit_price"].dropna()
        return {
            "sku": sku, "name": self.name(sku), "category": self.category(sku),
            "price": _num(price.tail(30).mean(), 2) if len(price) else None,
            "sold_total": {"units": _num(s_all["units_sold"].sum()),
                           "revenue": _num(s_all["revenue"].sum()) if self.has_revenue else None},
            "sold_recent": {"days": days, "units": _num(recent["units_sold"].sum()),
                            "revenue": _num(recent["revenue"].sum()) if self.has_revenue else None},
            "first_sale": s_all["date"].min().strftime("%Y-%m-%d"), "last_date": self.last_date.strftime("%Y-%m-%d"),
            "order": o, "by_shop": by_shop,
            "history": {"dates": [d.strftime("%Y-%m-%d") for d in hist.index], "units": hist.round(1).tolist()},
            "forecast": {"dates": [d.strftime("%Y-%m-%d") for d in fc["date"]], "units": fc["forecast"].round(1).tolist(),
                         "lower": fc["lower_80"].round(1).tolist(), "upper": fc["upper_80"].round(1).tolist(),
                         "next7": _num(fc["forecast"].head(7).sum()), "next14": _num(fc["forecast"].sum()),
                         "revenue_next7": _num(fc["forecast"].head(7).sum() * float(price.tail(30).mean()))
                         if len(price) and self.has_revenue else None},
            "model": f["model"], "model_explanation": MODEL_EXPLANATION.get(f["model"], ""),
            "accuracy_pct": acc, "notes": [n for n in f["notes"] if not n.startswith("Series:")][:4],
            "settings": {"lead_time_days": self.lead, "safety_days": self.safety},
        }
