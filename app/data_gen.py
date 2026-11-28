"""Week 1: synthetic 12-month sales + inventory data.

The data is fully made up (no customer data). It is built so that the
interesting cases actually appear:
  * weekly pattern (weekends are busier)
  * festive season bump (Oct-Nov)
  * one sparse product and one volatile product (forecast edge cases)
  * real stockouts (sales are limited by stock on hand)
  * one sudden sales drop near the end (to trigger an alert)
"""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

STORES = [
    {"store_id": "S001", "store_name": "Chennai Central", "city": "Chennai", "factor": 1.3},
    {"store_id": "S002", "store_name": "Madurai Main", "city": "Madurai", "factor": 1.0},
    {"store_id": "S003", "store_name": "Coimbatore RS Puram", "city": "Coimbatore", "factor": 0.8},
]

# base = average units/day in a normal store
PRODUCTS = [
    {"sku": "P001", "product_name": "Basmati Rice 5kg", "category": "Staples", "unit_price": 520, "unit_cost": 430, "lead_time_days": 5, "base": 14},
    {"sku": "P002", "product_name": "Sunflower Oil 1L", "category": "Staples", "unit_price": 165, "unit_cost": 138, "lead_time_days": 4, "base": 22},
    {"sku": "P003", "product_name": "Toor Dal 1kg", "category": "Staples", "unit_price": 160, "unit_cost": 128, "lead_time_days": 5, "base": 18},
    {"sku": "P004", "product_name": "Filter Coffee 500g", "category": "Beverages", "unit_price": 290, "unit_cost": 225, "lead_time_days": 7, "base": 9},
    {"sku": "P005", "product_name": "Tea Powder 250g", "category": "Beverages", "unit_price": 140, "unit_cost": 110, "lead_time_days": 6, "base": 12},
    {"sku": "P006", "product_name": "Milk Biscuits Pack", "category": "Snacks", "unit_price": 40, "unit_cost": 30, "lead_time_days": 3, "base": 35},
    {"sku": "P007", "product_name": "Masala Chips", "category": "Snacks", "unit_price": 20, "unit_cost": 14, "lead_time_days": 3, "base": 40, "volatile": True},
    {"sku": "P008", "product_name": "Detergent Powder 1kg", "category": "Household", "unit_price": 210, "unit_cost": 165, "lead_time_days": 7, "base": 8},
    {"sku": "P009", "product_name": "Dishwash Bar", "category": "Household", "unit_price": 35, "unit_cost": 26, "lead_time_days": 5, "base": 16},
    {"sku": "P010", "product_name": "Pooja Lamp Oil 1L", "category": "Household", "unit_price": 240, "unit_cost": 190, "lead_time_days": 10, "base": 0.4, "sparse": True},
]

START = "2025-11-01"
END = "2026-10-31"

WEEKDAY_FACTOR = [0.9, 0.85, 0.9, 0.95, 1.05, 1.25, 1.2]  # Mon..Sun
MONTH_FACTOR = {1: 0.95, 2: 0.9, 3: 0.95, 4: 1.0, 5: 1.0, 6: 0.95, 7: 0.95,
                8: 1.0, 9: 1.05, 10: 1.3, 11: 1.2, 12: 1.05}


def generate(seed: int = 42) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    dates = pd.date_range(START, END, freq="D")
    n = len(dates)
    t = np.arange(n)
    sales_rows, inv_rows = [], []
    products = []

    for p in PRODUCTS:
        reorder_point = round(p["base"] * 1.3 * p["lead_time_days"] * 1.5, 0)
        products.append({k: p[k] for k in ["sku", "product_name", "category", "unit_price",
                                           "unit_cost", "lead_time_days"]} | {"reorder_point": reorder_point})

    for s in STORES:
        for p in PRODUCTS:
            trend = 1 + 0.10 * t / n  # +10% over the year
            wd = np.array([WEEKDAY_FACTOR[d.weekday()] for d in dates])
            mo = np.array([MONTH_FACTOR[d.month] for d in dates])
            mean = p["base"] * s["factor"] * trend * wd * mo
            if p.get("volatile"):
                mean = mean * rng.lognormal(0, 0.6, n)
            demand = rng.poisson(np.maximum(mean, 0.01))

            # Injected problem: Madurai rice sales collapse in the last 10 days
            if s["store_id"] == "S002" and p["sku"] == "P001":
                demand[-10:] = (demand[-10:] * 0.2).astype(int)

            # Simple inventory simulation with reorders and lead time
            avg = p["base"] * s["factor"]
            rop = avg * p["lead_time_days"] * 1.5
            order_qty = max(avg * 21, 10)
            stock = order_qty
            pipeline: list[tuple[int, float]] = []  # (arrival_day, qty)
            # Coimbatore coffee: supplier problem, slow reorders -> stockouts
            delay_extra = 6 if (s["store_id"] == "S003" and p["sku"] == "P004") else 0
            for i in range(n):
                arrived = sum(q for d, q in pipeline if d == i)
                pipeline = [(d, q) for d, q in pipeline if d != i]
                stock += arrived
                sold = min(int(demand[i]), int(stock))
                stock -= sold
                if stock + sum(q for _, q in pipeline) <= rop:
                    pipeline.append((i + p["lead_time_days"] + delay_extra, round(order_qty)))
                sales_rows.append((dates[i].date().isoformat(), s["store_id"], p["sku"], sold, p["unit_price"]))
                inv_rows.append((dates[i].date().isoformat(), s["store_id"], p["sku"], int(stock)))

    sales = pd.DataFrame(sales_rows, columns=["date", "store_id", "sku", "units_sold", "unit_price"])
    inventory = pd.DataFrame(inv_rows, columns=["date", "store_id", "sku", "stock_on_hand"])
    stores = pd.DataFrame([{k: s[k] for k in ["store_id", "store_name", "city"]} for s in STORES])
    return {"sales": sales, "inventory": inventory, "products": pd.DataFrame(products), "stores": stores}


def make_messy_sales(sales: pd.DataFrame, seed: int = 7, n: int = 300) -> pd.DataFrame:
    """A small 'real-life looking' file to show the cleaning step:
    different column names, mixed date formats, rupee symbols, duplicates,
    missing values, a negative quantity and lower-case ids."""
    rng = np.random.default_rng(seed)
    df = sales.sample(n, random_state=seed).reset_index(drop=True).copy()
    d = pd.to_datetime(df["date"])
    fmt = rng.integers(0, 3, n)
    df["date"] = [x.strftime(["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"][f]) for x, f in zip(d, fmt)]
    df["unit_price"] = ["₹" + f"{v:,.2f}" for v in df["unit_price"]]
    df["store_id"] = df["store_id"].str.lower()
    df = df.astype({"units_sold": "object"})
    df.loc[3, "units_sold"] = None
    df.loc[5, "units_sold"] = -4
    df.loc[8, "date"] = "not a date"
    df = pd.concat([df, df.iloc[:6]], ignore_index=True)  # 6 exact duplicates
    return df.rename(columns={"date": "Bill Date", "store_id": "Branch Code",
                              "sku": "Item Code", "units_sold": "Qty", "unit_price": "Rate"})


def write_sample_files(folder: Path, seed: int = 42) -> dict[str, Path]:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    data = generate(seed)
    paths = {}
    for name, df in data.items():
        p = folder / f"{name}.csv"
        df.to_csv(p, index=False)
        paths[name] = p
    messy = make_messy_sales(data["sales"])
    p = folder / "messy_sales_upload.xlsx"
    messy.to_excel(p, index=False)
    paths["messy_sales"] = p
    return paths


if __name__ == "__main__":
    from app.config import SAMPLE_DIR
    for k, v in write_sample_files(SAMPLE_DIR).items():
        print(f"{k:12s} -> {v}")
