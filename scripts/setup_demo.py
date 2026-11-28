"""One command to get a working demo:
    python scripts/setup_demo.py
Creates the synthetic data, a fresh database with it, and a mock SharePoint list.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from app.config import DB_PATH, MOCK_SHAREPOINT_DIR, SAMPLE_DIR  # noqa: E402
from app.data_gen import write_sample_files  # noqa: E402
from app.service import load_sample_data  # noqa: E402
from app.sharepoint import write_mock_list  # noqa: E402
from app.storage import Database  # noqa: E402

if __name__ == "__main__":
    write_sample_files(SAMPLE_DIR)
    if DB_PATH.exists() and "--keep" not in sys.argv:
        DB_PATH.unlink()
    db = Database(DB_PATH)
    for r in load_sample_data(db):
        print("loaded", r)
    # mock SharePoint list with 3 days of November sales (after the sample period)
    nov = pd.DataFrame({"date": ["2026-11-01"] * 3 + ["2026-11-02"] * 3,
                        "store_id": ["S001", "S002", "S003"] * 2, "sku": ["P002"] * 6,
                        "units_sold": [30, 22, 18, 25, 20, 15], "unit_price": [165] * 6})
    print("mock SharePoint list:", write_mock_list(MOCK_SHAREPOINT_DIR, "SalesList", nov))
    print(f"\nDatabase ready at {DB_PATH}\nNext: streamlit run ui/streamlit_app.py")
