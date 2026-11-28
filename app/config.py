"""Central settings. Everything can be overridden with environment variables.

No secrets live in this file. SharePoint / Graph credentials (optional) are
read only from environment variables, see config/.env.example.
"""
from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("KGA_DATA_DIR", BASE_DIR / "data"))
DB_PATH = Path(os.environ.get("KGA_DB_PATH", DATA_DIR / "analytics.db"))
SAMPLE_DIR = DATA_DIR / "sample"
INCOMING_DIR = Path(os.environ.get("KGA_INCOMING_DIR", DATA_DIR / "incoming"))
OUTBOX_DIR = Path(os.environ.get("KGA_OUTBOX_DIR", DATA_DIR / "outbox"))
MOCK_SHAREPOINT_DIR = DATA_DIR / "mock_sharepoint"
USERS_FILE = Path(os.environ.get("KGA_USERS_FILE", BASE_DIR / "config" / "users.example.json"))

# Forecast settings
FORECAST_HORIZON_DAYS = int(os.environ.get("KGA_FORECAST_HORIZON", 28))
BACKTEST_FOLDS = int(os.environ.get("KGA_BACKTEST_FOLDS", 3))

# Alert rule thresholds (see docs/alert_rules.md)
ALERT_RULES = {
    "sales_drop_pct": -40.0,      # last 7 days avg vs previous 28 days avg
    "sales_drop_min_base": 1.0,   # ignore tiny products (avg < 1 unit/day)
    "spike_z": 3.0,               # last day vs previous 28 days
    "spike_min_units": 5.0,
    "overstock_days": 120.0,      # days of cover above this = overstock
}

# Microsoft Graph (optional, disabled by default)
GRAPH_ENABLED = os.environ.get("KGA_GRAPH_ENABLED", "false").lower() == "true"
