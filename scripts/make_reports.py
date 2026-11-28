"""Builds the evidence reports the project plan asks for, from the real code + data:
    reports/validation_report_messy_upload.md   (Week 2)
    reports/reconciliation_report.md            (Week 3)
    reports/backtest_report.md + .csv           (Week 4 / Week 8: MAE, MAPE, WAPE)
    reports/edge_case_report.md                 (Week 4)
    reports/alert_digest_sample.txt             (Week 5)
    reports/weekly_summary_sample.txt           (Week 9)
    reports/cost_model.md                       (Week 8)
Run:  python scripts/make_reports.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from app.alerts import build_digest_text, run_alerts  # noqa: E402
from app.config import SAMPLE_DIR  # noqa: E402
from app.cost import CostAssumptions, estimate_monthly_cost  # noqa: E402
from app.data_gen import write_sample_files  # noqa: E402
from app.forecast import backtest_all, build_series, forecast_series  # noqa: E402
from app.ingestion import ingest  # noqa: E402
from app.kpi import monthly_trend, revenue_by, sales_summary  # noqa: E402
from app.service import load_sample_data  # noqa: E402
from app.storage import Database  # noqa: E402
from app.summary import weekly_summary  # noqa: E402

OUT = ROOT / "reports"


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for r in df.itertuples(index=False):
        lines.append("| " + " | ".join("" if (isinstance(v, float) and np.isnan(v)) else str(v) for v in r) + " |")
    return "\n".join(lines)


def main():
    OUT.mkdir(exist_ok=True)
    write_sample_files(SAMPLE_DIR)
    db = Database(":memory:")
    load_sample_data(db)
    s, i, p = db.sales(), db.inventory(), db.products()

    # Week 2
    _, rep = ingest(SAMPLE_DIR / "messy_sales_upload.xlsx")
    (OUT / "validation_report_messy_upload.md").write_text(rep.to_markdown(), encoding="utf-8")

    # Week 3 reconciliation: app numbers vs numbers computed straight from the CSV
    raw = pd.read_csv(SAMPLE_DIR / "sales.csv")
    raw["revenue"] = raw["units_sold"] * raw["unit_price"]
    raw["month"] = raw["date"].str[:7]
    stores = pd.read_csv(SAMPLE_DIR / "stores.csv").set_index("store_id")["store_name"]
    k = sales_summary(s)
    rows = [("Total revenue", raw["revenue"].sum(), k["total_revenue"]),
            ("Total units", raw["units_sold"].sum(), k["total_units"]),
            ("Row count", len(raw), len(s))]
    app_store = revenue_by(s, "store_name").set_index("store_name")["revenue"]
    for sid, v in raw.groupby("store_id")["revenue"].sum().items():
        rows.append((f"Revenue {stores[sid]}", v, app_store[stores[sid]]))
    app_month = monthly_trend(s).set_index("month")["revenue"]
    for m, v in raw.groupby("month")["revenue"].sum().items():
        rows.append((f"Revenue {m}", v, app_month[m]))
    rec = pd.DataFrame(rows, columns=["Check", "Spreadsheet (raw CSV)", "App KPI"])
    rec["Difference"] = (rec["App KPI"] - rec["Spreadsheet (raw CSV)"]).round(2)
    rec["Result"] = np.where(rec["Difference"].abs() < 0.01, "MATCH", "MISMATCH")
    (OUT / "reconciliation_report.md").write_text(
        "# KPI reconciliation report\n\nApp KPIs (from the database) compared with totals calculated directly "
        "from data/sample/sales.csv using pandas (same as a spreadsheet SUMIFS).\n\n"
        f"**{(rec['Result'] == 'MATCH').sum()} of {len(rec)} checks match.**\n\n" + md_table(rec),
        encoding="utf-8")

    # Week 4/8 backtest
    bt = backtest_all(s)
    bt.to_csv(OUT / "backtest_all_series.csv", index=False)
    overall = bt.groupby("model")[["mae", "mape", "wape", "bias_pct"]].mean().round(2).sort_values("wape").reset_index()
    by_seg = bt.pivot_table(index="segment", columns="model", values="wape", aggfunc="mean").round(1).reset_index()
    wins = bt.loc[bt.groupby(["store_id", "sku"])["wape"].idxmin()]["model"].value_counts().rename_axis("model").reset_index(name="series_won")
    total = forecast_series(build_series(s))
    weak = bt.loc[bt.groupby(["store_id", "sku"])["wape"].idxmin()].sort_values("wape", ascending=False).head(5)
    (OUT / "backtest_report.md").write_text(
        "# Forecast backtest report (MAE / MAPE / WAPE)\n\n"
        "Method: rolling-origin backtest, 3 folds x 28 days held out, on all 30 store-product daily series "
        "(2025-11-01 to 2026-10-31). Each model only sees data before each hidden window.\n\n"
        "## Average over all 30 series\n" + md_table(overall) +
        "\n\n## WAPE % by demand segment\n" + md_table(by_seg) +
        "\n\n## How often each model was the best\n" + md_table(wins) +
        "\n\n## Business total (all stores, all products)\n" + md_table(total.backtest) +
        "\n\n## Weakest series (best model still has high error)\n" + md_table(weak[["store_id", "sku", "segment", "model", "wape", "mape"]]) +
        "\n\n## Reading the results\n"
        "- WAPE is the main metric: total error divided by total sales.\n"
        "- MAPE is shown but is unreliable for slow sellers (small numbers blow it up).\n"
        "- Store-level daily forecasts for single products are noisy; totals and weekly sums are much more accurate.\n"
        "- Sparse and volatile items have the highest error. They need human review and safety stock, not trust in the point forecast.\n"
        "- Data is synthetic; these numbers show the method works, not how it will do on a real client.\n",
        encoding="utf-8")

    # Week 4 edge cases
    rng = np.random.default_rng(0)
    idx = lambda n: pd.date_range("2026-01-01", periods=n, freq="D")  # noqa: E731
    cases = {
        "Sparse (80% zero days)": pd.Series((rng.random(300) < 0.2) * rng.integers(1, 4, 300), idx(300), dtype=float),
        "Volatile (lognormal)": pd.Series(rng.lognormal(1, 1.5, 300), idx(300)),
        "Short history (28 days)": pd.Series(rng.poisson(6, 28), idx(28), dtype=float),
        "All zeros": pd.Series(np.zeros(120), idx(120)),
        "Level shift at end": pd.Series([10.0] * 300 + [40.0] * 30, idx(330)),
        "Real: Pooja Lamp Oil, Chennai": build_series(s, "S001", "P010"),
        "Real: Masala Chips, Chennai": build_series(s, "S001", "P007"),
    }
    lines = ["# Forecast edge-case report\n",
             "Each case was run through `forecast_series`. The system must not crash, must not produce "
             "negative forecasts, and must warn the user.\n"]
    for name, ser in cases.items():
        r = forecast_series(ser)
        best = r.backtest.set_index("model").loc[r.model] if not r.backtest.empty and r.model in set(r.backtest["model"]) else None
        lines.append(f"## {name}\n- Model chosen: `{r.model}`\n- Backtest WAPE: "
                     f"{'n/a' if best is None else best['wape']}\n- Min forecast: {r.forecast['forecast'].min()} "
                     f"(never negative)\n- Notes shown to user:\n" + "\n".join(f"  - {n}" for n in r.notes) + "\n")
    (OUT / "edge_case_report.md").write_text("\n".join(lines), encoding="utf-8")

    # Week 5 / 9 samples
    first, last = db.date_range()
    (OUT / "alert_digest_sample.txt").write_text(build_digest_text(run_alerts(s, i, p), last, f"{first} to {last}"),
                                                 encoding="utf-8")
    (OUT / "weekly_summary_sample.txt").write_text(weekly_summary(s, i, p), encoding="utf-8")

    # Week 8 cost model
    rows = []
    for u in (5, 20, 50):
        r = estimate_monthly_cost(u)
        rows.append({"users": u, **{k: v for k, v in r.items() if k.endswith("_inr")}, "per_user_inr": r["per_user_inr"]})
    llm = estimate_monthly_cost(20, CostAssumptions(llm_calls_per_user_per_day=10))
    rows.append({"users": "20 + LLM (10 calls/user/day)", **{k: v for k, v in llm.items() if k.endswith("_inr")},
                 "per_user_inr": llm["per_user_inr"]})
    a = estimate_monthly_cost(1)["assumptions"]
    (OUT / "cost_model.md").write_text(
        "# Operating cost model (estimate)\n\n**All prices are placeholder assumptions, not quotes.** "
        "Replace them in `app/cost.py` with real prices before sharing with a client.\n\n"
        + md_table(pd.DataFrame(rows)) + "\n\n## Assumptions\n" +
        "\n".join(f"- {k}: {v}" for k, v in a.items()) +
        "\n\nThe current version makes no paid API calls. Cost grows mainly with support hours, not users.\n",
        encoding="utf-8")
    print("Reports written to", OUT)
    print(rec["Result"].value_counts().to_dict())
    print(overall)


if __name__ == "__main__":
    main()
