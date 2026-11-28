"""Week 11: client onboarding data template (Excel). Run: python scripts/make_data_template.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from app.export import to_excel  # noqa: E402

sheets = {
    "stores": pd.DataFrame([{"store_id": "S001", "store_name": "Example Store", "city": "Chennai"}]),
    "products": pd.DataFrame([{"sku": "P001", "product_name": "Example Item", "category": "Staples",
                               "unit_price": 100, "unit_cost": 80, "lead_time_days": 5, "reorder_point": 50}]),
    "sales": pd.DataFrame([{"date": "2026-01-31", "store_id": "S001", "sku": "P001", "units_sold": 12, "unit_price": 100}]),
    "inventory": pd.DataFrame([{"date": "2026-01-31", "store_id": "S001", "sku": "P001", "stock_on_hand": 140}]),
}
meta = {
    "How to use": "Fill one sheet per file, or save each sheet as its own CSV. Keep the header row.",
    "Dates": "YYYY-MM-DD preferred; DD/MM/YYYY also accepted.",
    "Required": "stores: store_id, store_name | products: sku, product_name | "
                "sales: date, store_id, sku, units_sold | inventory: date, store_id, sku, stock_on_hand",
    "Sales rows": "One row per day per store per product (several bills on the same day are added up).",
    "Personal data": "Do NOT include customer names, phone numbers or other personal data.",
}
out = ROOT / "templates" / "client_data_template.xlsx"
out.parent.mkdir(exist_ok=True)
out.write_bytes(to_excel(sheets, meta))
print("written", out)
