"""Week 3 + Week 5: rule-based exception alerts and the alert digest.

Rules (thresholds in app/config.py, explained in docs/alert_rules.md):
  OUT_OF_STOCK   latest stock is 0
  LOW_STOCK      days of cover < supplier lead time  -> will run out before a new order arrives
  SALES_DROP     last-7-day average is 40%+ below the previous 28-day average
  SALES_SPIKE    last day's units > mean + 3 x std of previous 28 days
  OVERSTOCK      days of cover > 120

Every alert carries its evidence (numbers and dates), so nobody has to trust
a black box. Digests are NEVER sent automatically: create -> human approves ->
send (send = written to the outbox folder; real e-mail/Teams is a later,
approved integration).
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path

import numpy as np
import pandas as pd

from app.config import ALERT_RULES
from app.kpi import inventory_status
from app.rbac import User, require

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass
class Alert:
    severity: str
    rule: str
    store_id: str
    store_name: str
    sku: str
    product_name: str
    message: str
    evidence: dict

    def to_dict(self):
        return asdict(self)


def run_alerts(sales: pd.DataFrame, inventory: pd.DataFrame, products: pd.DataFrame,
               as_of=None, rules: dict | None = None) -> list[Alert]:
    rules = {**ALERT_RULES, **(rules or {})}
    alerts: list[Alert] = []
    if sales.empty:
        return alerts
    as_of = pd.Timestamp(as_of) if as_of is not None else sales["date"].max()
    as_of_s = as_of.date().isoformat()

    # ---- stock rules
    if not inventory.empty:
        st = inventory_status(sales, inventory, products, as_of=as_of)
        for r in st.itertuples():
            base = dict(store_id=r.store_id, store_name=r.store_name, sku=r.sku, product_name=r.product_name)
            ev = {"as_of": as_of_s, "stock_on_hand": r.stock_on_hand, "avg_daily_units_28d": r.avg_daily_units,
                  "days_of_cover": None if pd.isna(r.days_of_cover) else r.days_of_cover,
                  "lead_time_days": None if pd.isna(r.lead_time_days) else int(r.lead_time_days)}
            if r.stock_on_hand <= 0:
                alerts.append(Alert("high", "OUT_OF_STOCK", **base, evidence=ev,
                                    message=f"{r.product_name} is out of stock at {r.store_name}."))
            elif pd.notna(r.days_of_cover) and pd.notna(r.lead_time_days) and r.days_of_cover < r.lead_time_days:
                alerts.append(Alert("high", "LOW_STOCK", **base, evidence=ev,
                                    message=(f"{r.product_name} at {r.store_name}: {r.days_of_cover} days of stock left, "
                                             f"but supplier lead time is {int(r.lead_time_days)} days. Reorder now.")))
            elif pd.notna(r.days_of_cover) and r.days_of_cover > rules["overstock_days"]:
                alerts.append(Alert("low", "OVERSTOCK", **base, evidence=ev,
                                    message=f"{r.product_name} at {r.store_name}: {r.days_of_cover} days of cover (overstock)."))

    # ---- sales pattern rules (per store + sku)
    s = sales[sales["date"] <= as_of]
    names = s.drop_duplicates(["store_id", "sku"]).set_index(["store_id", "sku"])[["store_name", "product_name"]]
    full_days = pd.date_range(as_of - pd.Timedelta(days=34), as_of, freq="D")
    for (store, sku), grp in s[s["date"] >= full_days[0]].groupby(["store_id", "sku"]):
        daily = grp.set_index("date")["units_sold"].reindex(full_days, fill_value=0).astype(float)
        last7, prev28 = daily.iloc[-7:], daily.iloc[-35:-7]
        base = dict(store_id=store, store_name=names.loc[(store, sku), "store_name"],
                    sku=sku, product_name=names.loc[(store, sku), "product_name"])
        if prev28.mean() >= rules["sales_drop_min_base"]:
            change = 100 * (last7.mean() - prev28.mean()) / prev28.mean()
            if change <= rules["sales_drop_pct"]:
                alerts.append(Alert("medium", "SALES_DROP", **base,
                                    evidence={"as_of": as_of_s, "avg_last_7d": round(last7.mean(), 2),
                                              "avg_prev_28d": round(prev28.mean(), 2), "change_pct": round(change, 1)},
                                    message=(f"{base['product_name']} sales at {base['store_name']} fell {abs(change):.0f}% "
                                             f"(last 7 days vs previous 28). Check stock, price or display.")))
        mu, sd = daily.iloc[-29:-1].mean(), daily.iloc[-29:-1].std()
        last = daily.iloc[-1]
        if sd > 0 and last >= rules["spike_min_units"] and last > mu + rules["spike_z"] * sd:
            alerts.append(Alert("low", "SALES_SPIKE", **base,
                                evidence={"as_of": as_of_s, "units_last_day": float(last), "mean_28d": round(mu, 2),
                                          "std_28d": round(sd, 2), "z_score": round((last - mu) / sd, 1)},
                                message=f"Unusual spike: {base['product_name']} sold {last:.0f} units at {base['store_name']} on {as_of_s}."))

    alerts.sort(key=lambda a: (SEVERITY_ORDER[a.severity], a.rule, a.store_id, a.sku))
    return alerts


def alerts_frame(alerts: list[Alert]) -> pd.DataFrame:
    if not alerts:
        return pd.DataFrame(columns=["severity", "rule", "store_id", "store_name", "sku", "product_name", "message"])
    return pd.DataFrame([a.to_dict() for a in alerts]).drop(columns="evidence")


def build_digest_text(alerts: list[Alert], as_of: str, data_period: str) -> str:
    """Plain-text exception summary, written only from the alert data (no free text generation)."""
    lines = [f"EXCEPTION DIGEST - data up to {as_of}",
             f"Data period used: {data_period}",
             "Status: DRAFT - needs approval before sending", ""]
    if not alerts:
        lines.append("No exceptions found.")
        return "\n".join(lines)
    counts = pd.Series([a.severity for a in alerts]).value_counts()
    lines.append("Summary: " + ", ".join(f"{counts.get(s, 0)} {s}" for s in ["high", "medium", "low"]))
    for sev in ["high", "medium", "low"]:
        items = [a for a in alerts if a.severity == sev]
        if not items:
            continue
        lines.append(f"\n{sev.upper()} ({len(items)})")
        for a in items:
            lines.append(f"  - [{a.rule}] {a.message}")
    lines.append("\nEvery number above comes from the stored sales/inventory tables; see the alert evidence in the app.")
    return "\n".join(lines)


# ----------------------------------------------------------------- approval workflow
def create_digest(db, alerts: list[Alert], user: User, as_of: str, data_period: str) -> int:
    return db.create_approval("alert_digest", build_digest_text(alerts, as_of, data_period), user.username)


def approve(db, item_id: int, user: User, edited_body: str | None = None) -> None:
    require(user, "approve")
    item = db.get_approval(item_id)
    if item is None:
        raise ValueError(f"No item {item_id}")
    if item["status"] != "pending_approval":
        raise ValueError(f"Item {item_id} is already {item['status']}")
    fields = {"status": "approved", "reviewed_by": user.username, "reviewed_at": _now()}
    if edited_body:
        fields["body"] = edited_body.replace("Status: DRAFT - needs approval before sending", "Status: APPROVED")
    else:
        fields["body"] = item["body"].replace("Status: DRAFT - needs approval before sending", "Status: APPROVED")
    db.update_approval(item_id, **fields)
    db.audit(user.username, "approve", f"{item['kind']} id={item_id}")


def reject(db, item_id: int, user: User) -> None:
    require(user, "approve")
    db.update_approval(item_id, status="rejected", reviewed_by=user.username, reviewed_at=_now())
    db.audit(user.username, "reject", f"id={item_id}")


def send(db, item_id: int, user: User, outbox: str | Path) -> Path:
    """Only approved items can be sent. 'Send' writes to the outbox folder."""
    item = db.get_approval(item_id)
    if item is None:
        raise ValueError(f"No item {item_id}")
    if item["status"] != "approved":
        raise PermissionError(f"Item {item_id} is '{item['status']}'. Only approved items can be sent.")
    outbox = Path(outbox)
    outbox.mkdir(parents=True, exist_ok=True)
    path = outbox / f"{item['kind']}_{item_id}.txt"
    path.write_text(item["body"], encoding="utf-8")
    db.update_approval(item_id, status="sent", sent_at=_now())
    db.audit(user.username, "send", f"{item['kind']} id={item_id} -> {path.name}")
    return path


def _now():
    from app.storage import now
    return now()
