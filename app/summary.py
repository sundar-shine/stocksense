"""Week 9: weekly executive summary draft (human review required).

The text is built from calculated numbers with a fixed template - no free text
generation - so every sentence can be traced back to a KPI. A manager must
approve it (app.alerts.approve) before it can be sent.
"""
from __future__ import annotations

import pandas as pd

from app.alerts import run_alerts
from app.forecast import build_series, forecast_series


def _pct(a, b):
    return None if not b else 100 * (a - b) / b


def weekly_summary(sales: pd.DataFrame, inventory: pd.DataFrame, products: pd.DataFrame, as_of=None) -> str:
    if sales.empty:
        return "No data available for a summary."
    as_of = pd.Timestamp(as_of) if as_of is not None else sales["date"].max()
    this = sales[(sales["date"] > as_of - pd.Timedelta(days=7)) & (sales["date"] <= as_of)]
    prev = sales[(sales["date"] > as_of - pd.Timedelta(days=14)) & (sales["date"] <= as_of - pd.Timedelta(days=7))]
    rev, rev_p = this["revenue"].sum(), prev["revenue"].sum()
    units, units_p = this["units_sold"].sum(), prev["units_sold"].sum()
    ch = _pct(rev, rev_p)
    by_store = this.groupby("store_name")["revenue"].sum().sort_values(ascending=False)
    by_store_p = prev.groupby("store_name")["revenue"].sum()
    by_prod = this.groupby("product_name")["revenue"].sum().sort_values(ascending=False)
    alerts = run_alerts(sales, inventory, products, as_of=as_of)
    high = [a for a in alerts if a.severity == "high"]

    fc = forecast_series(build_series(sales[sales["date"] <= as_of], value="units_sold"), horizon=28)
    fc_units = fc.forecast["forecast"].sum()

    start = (as_of - pd.Timedelta(days=6)).date()
    lines = [
        f"WEEKLY BUSINESS SUMMARY: {start} to {as_of.date()}",
        "Status: DRAFT - needs approval before sending",
        "",
        "1. Headline",
        f"   Revenue ₹{rev:,.0f} ({'n/a' if ch is None else f'{ch:+.1f}%'} vs previous week), "
        f"{units:,.0f} units ({'n/a' if not units_p else f'{_pct(units, units_p):+.1f}%'}).",
        "",
        "2. Stores",
    ]
    for name, v in by_store.items():
        c = _pct(v, by_store_p.get(name, 0))
        lines.append(f"   - {name}: ₹{v:,.0f} ({'n/a' if c is None else f'{c:+.1f}%'})")
    lines += ["", "3. Top products this week"]
    lines += [f"   - {n}: ₹{v:,.0f}" for n, v in by_prod.head(3).items()]
    lines += ["", f"4. Exceptions: {len(alerts)} open ({len(high)} high priority)"]
    lines += [f"   - {a.message}" for a in high[:5]]
    if len(high) > 5:
        lines.append(f"   - ... and {len(high) - 5} more (see Alerts page)")
    lines += ["", "5. Outlook",
              f"   Next 28 days: about {fc_units:,.0f} units expected (model: {fc.model}). "
              "This is an estimate; see the Forecast page for ranges and error history.",
              "", "Prepared automatically from the stored data. Reviewer: please check before sending."]
    return "\n".join(lines)
