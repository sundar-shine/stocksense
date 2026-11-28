"""Week 3: sales and inventory KPI calculations.

All functions take plain DataFrames (from Database.sales()/inventory()) so
they are easy to test and to reconcile against a spreadsheet.
KPI definitions are in docs/kpi_definitions.md.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _r(x, n=2):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), n)


def sales_summary(sales: pd.DataFrame) -> dict:
    if sales.empty:
        return {"total_revenue": 0.0, "total_units": 0.0, "gross_margin": None, "gross_margin_pct": None,
                "days": 0, "avg_daily_revenue": 0.0, "period_start": None, "period_end": None}
    revenue = sales["revenue"].sum()
    cost = (sales["units_sold"] * sales["unit_cost"]).sum(min_count=1)
    has_cost = sales["unit_cost"].notna().all()
    days = sales["date"].nunique()
    margin = revenue - cost if has_cost else None
    return {
        "total_revenue": _r(revenue),
        "total_units": _r(sales["units_sold"].sum(), 0),
        "gross_margin": _r(margin),
        "gross_margin_pct": _r(100 * margin / revenue) if margin is not None and revenue else None,
        "days": int(days),
        "avg_daily_revenue": _r(revenue / days) if days else 0.0,
        "period_start": sales["date"].min().date().isoformat(),
        "period_end": sales["date"].max().date().isoformat(),
    }


def revenue_by(sales: pd.DataFrame, by: str, top: int | None = None) -> pd.DataFrame:
    """Revenue / units / share by store_name, category, product_name or sku."""
    if sales.empty:
        return pd.DataFrame(columns=[by, "revenue", "units", "share_pct"])
    g = sales.groupby(by, as_index=False).agg(revenue=("revenue", "sum"), units=("units_sold", "sum"))
    total = g["revenue"].sum()
    g["share_pct"] = (100 * g["revenue"] / total).round(2) if total else 0.0
    g = g.sort_values("revenue", ascending=False).reset_index(drop=True)
    g["revenue"] = g["revenue"].round(2)
    return g.head(top) if top else g


def monthly_trend(sales: pd.DataFrame, by: str | None = None) -> pd.DataFrame:
    if sales.empty:
        return pd.DataFrame(columns=["month", "revenue", "units", "mom_growth_pct"])
    s = sales.assign(month=sales["date"].dt.to_period("M").astype(str))
    keys = ["month"] + ([by] if by else [])
    g = s.groupby(keys, as_index=False).agg(revenue=("revenue", "sum"), units=("units_sold", "sum"))
    if by:
        g["mom_growth_pct"] = g.groupby(by)["revenue"].pct_change().mul(100).round(2)
    else:
        g["mom_growth_pct"] = g["revenue"].pct_change().mul(100).round(2)
    g["revenue"] = g["revenue"].round(2)
    return g


def daily_trend(sales: pd.DataFrame) -> pd.DataFrame:
    if sales.empty:
        return pd.DataFrame(columns=["date", "revenue", "units"])
    return sales.groupby("date", as_index=False).agg(revenue=("revenue", "sum"), units=("units_sold", "sum"))


def inventory_status(sales: pd.DataFrame, inventory: pd.DataFrame, products: pd.DataFrame,
                     as_of=None, window: int = 28) -> pd.DataFrame:
    """One row per store+sku with latest stock, average daily sales and days of cover.

    days_of_cover = stock_on_hand / average daily units over the last `window` days
    (None when there were no sales - cover is 'infinite').
    """
    cols = ["store_id", "store_name", "sku", "product_name", "stock_on_hand", "avg_daily_units",
            "days_of_cover", "stockout_days_90d", "reorder_point", "lead_time_days", "status"]
    if inventory.empty:
        return pd.DataFrame(columns=cols)
    as_of = pd.Timestamp(as_of) if as_of is not None else inventory["date"].max()
    inv = inventory[inventory["date"] <= as_of]
    latest = inv.sort_values("date").groupby(["store_id", "sku"], as_index=False).last()

    recent = sales[(sales["date"] > as_of - pd.Timedelta(days=window)) & (sales["date"] <= as_of)]
    avg = recent.groupby(["store_id", "sku"])["units_sold"].sum() / window
    latest["avg_daily_units"] = latest.set_index(["store_id", "sku"]).index.map(avg).astype(float)
    latest["avg_daily_units"] = latest["avg_daily_units"].fillna(0.0).round(2)

    last90 = inv[inv["date"] > as_of - pd.Timedelta(days=90)]
    so = last90[last90["stock_on_hand"] <= 0].groupby(["store_id", "sku"]).size()
    latest["stockout_days_90d"] = latest.set_index(["store_id", "sku"]).index.map(so).fillna(0).astype(int)

    latest["days_of_cover"] = np.where(latest["avg_daily_units"] > 0,
                                       latest["stock_on_hand"] / latest["avg_daily_units"].replace(0, np.nan),
                                       np.nan)
    latest["days_of_cover"] = latest["days_of_cover"].round(1)
    p = products.set_index("sku")
    latest["reorder_point"] = latest["sku"].map(p["reorder_point"])
    latest["lead_time_days"] = latest["sku"].map(p["lead_time_days"])

    def status(r):
        if r["stock_on_hand"] <= 0:
            return "Out of stock"
        if pd.notna(r["days_of_cover"]) and pd.notna(r["lead_time_days"]) and r["days_of_cover"] < r["lead_time_days"]:
            return "Low - reorder now"
        if pd.notna(r["reorder_point"]) and r["stock_on_hand"] <= r["reorder_point"]:
            return "At reorder point"
        if pd.notna(r["days_of_cover"]) and r["days_of_cover"] > 120:
            return "Overstock"
        return "OK"

    latest["status"] = latest.apply(status, axis=1)
    return latest[cols].sort_values(["store_id", "sku"]).reset_index(drop=True)


def inventory_summary(status_df: pd.DataFrame, sales: pd.DataFrame, inventory: pd.DataFrame) -> dict:
    """Headline inventory KPIs. Turnover = COGS / average stock value (over the data period)."""
    if status_df.empty:
        return {"skus_tracked": 0}
    counts = status_df["status"].value_counts().to_dict()
    cogs = (sales["units_sold"] * sales["unit_cost"]).sum()
    cost_map = sales.drop_duplicates("sku").set_index("sku")["unit_cost"]
    stock_value = (inventory["stock_on_hand"] * inventory["sku"].map(cost_map)).groupby(inventory["date"]).sum()
    avg_stock_value = stock_value.mean() if len(stock_value) else 0
    days = sales["date"].nunique() or 1
    return {
        "skus_tracked": int(len(status_df)),
        "out_of_stock": int(counts.get("Out of stock", 0)),
        "low_stock": int(counts.get("Low - reorder now", 0)),
        "at_reorder_point": int(counts.get("At reorder point", 0)),
        "overstock": int(counts.get("Overstock", 0)),
        "latest_stock_value": _r((status_df["stock_on_hand"] * status_df["sku"].map(cost_map)).sum()),
        "inventory_turnover_annualised": _r((cogs / avg_stock_value) * 365 / days) if avg_stock_value else None,
        "stockout_rate_pct_90d": _r(100 * status_df["stockout_days_90d"].sum() / (90 * len(status_df))),
    }
