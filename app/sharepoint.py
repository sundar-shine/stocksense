"""Week 7: Microsoft Lists / SharePoint integration.

Two adapters share one interface (fetch_items):
  MockSharePointAdapter  - reads JSON files that look exactly like Microsoft Graph
                           list-item responses. Used for development and tests.
  GraphSharePointAdapter - real Microsoft Graph call. DISABLED unless
                           KGA_GRAPH_ENABLED=true and a token is supplied. Needs a
                           tenant app registration with Sites.Read.All approved by
                           KGIT IT. Not tested against a real tenant (no access).

sync_list() maps list columns to our schema (FIELD_MAPS), removes duplicate
items (keeps the newest 'lastModifiedDateTime'), cleans the rows with the same
cleaner used for file uploads and reports every problem.
"""
from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from app.ingestion import ValidationReport, clean, apply_mapping

# Microsoft List column (internal name) -> our field
FIELD_MAPS = {
    "sales": {"date": "SaleDate", "store_id": "StoreCode", "sku": "ItemCode",
              "units_sold": "Quantity", "unit_price": "UnitPrice"},
    "inventory": {"date": "StockDate", "store_id": "StoreCode", "sku": "ItemCode",
                  "stock_on_hand": "ClosingStock"},
}


class SyncError(Exception):
    pass


class MockSharePointAdapter:
    """Reads <folder>/<list_name>.json shaped like a Graph response: {"value": [{"id","lastModifiedDateTime","fields":{...}}]}"""

    def __init__(self, folder: str | Path, fail_lists: set[str] | None = None):
        self.folder = Path(folder)
        self.fail_lists = fail_lists or set()   # to simulate outages in tests

    def fetch_items(self, list_name: str) -> list[dict]:
        if list_name in self.fail_lists:
            raise SyncError(f"Simulated connection error for list '{list_name}'")
        path = self.folder / f"{list_name}.json"
        if not path.exists():
            raise SyncError(f"List '{list_name}' not found")
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("value", [])


class GraphSharePointAdapter:
    """Real Graph adapter (read-only). Token must come from an approved auth flow
    (e.g. MSAL client-credentials) and is passed in - never stored in code or files."""

    BASE = "https://graph.microsoft.com/v1.0"

    def __init__(self, site_id: str, token: str, timeout: int = 30):
        if os.environ.get("KGA_GRAPH_ENABLED", "false").lower() != "true":
            raise SyncError("Graph integration is disabled. Set KGA_GRAPH_ENABLED=true after mentor/IT approval.")
        if not site_id or not token:
            raise SyncError("site_id and token are required")
        self.site_id, self.token, self.timeout = site_id, token, timeout

    def fetch_items(self, list_name: str) -> list[dict]:
        url = f"{self.BASE}/sites/{self.site_id}/lists/{list_name}/items?expand=fields&$top=999"
        items = []
        while url:
            req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self.token}"})
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # nosec - fixed Graph host
                data = json.loads(resp.read())
            items += data.get("value", [])
            url = data.get("@odata.nextLink")
        return items


@dataclass
class SyncResult:
    list_name: str
    dataset: str
    fetched: int = 0
    duplicates_removed: int = 0
    loaded: int = 0
    report: ValidationReport | None = None
    errors: list = field(default_factory=list)

    def to_dict(self):
        d = {k: v for k, v in self.__dict__.items() if k != "report"}
        d["report"] = self.report.to_dict() if self.report else None
        return d


def items_to_frame(items: list[dict]) -> pd.DataFrame:
    rows = []
    for it in items:
        f = dict(it.get("fields", {}))
        f["_item_id"] = it.get("id")
        f["_modified"] = it.get("lastModifiedDateTime")
        rows.append(f)
    return pd.DataFrame(rows)


def sync_list(db, adapter, list_name: str, dataset: str, user: str = "system") -> SyncResult:
    res = SyncResult(list_name, dataset)
    try:
        items = adapter.fetch_items(list_name)
    except Exception as e:  # network / permission / missing list
        res.errors.append(str(e))
        db.audit(user, "sync_failed", f"{list_name}: {e}")
        return res
    res.fetched = len(items)
    if not items:
        res.errors.append("List is empty")
        return res
    df = items_to_frame(items)
    # Same SharePoint item synced twice, or the same item id edited -> keep newest
    df = df.sort_values("_modified").drop_duplicates("_item_id", keep="last")
    res.duplicates_removed = res.fetched - len(df)
    mapping = FIELD_MAPS[dataset]
    missing = [c for c in mapping.values() if c not in df.columns and c not in ("UnitPrice",)]
    if missing:
        res.errors.append(f"List is missing column(s): {', '.join(missing)}")
        return res
    mapping = {k: v for k, v in mapping.items() if v in df.columns}
    mapped = apply_mapping(df, mapping, dataset)
    # Two different items for the same date+store+sku: the newest edit wins
    mapped["_modified"] = df["_modified"].values
    key = ["date", "store_id", "sku"]
    before = len(mapped)
    mapped = mapped.sort_values("_modified").drop_duplicates(key, keep="last").drop(columns="_modified")
    res.duplicates_removed += before - len(mapped)
    cleaned, report = clean(mapped, dataset, ValidationReport(dataset=dataset, file_name=f"sharepoint:{list_name}",
                                                              mapping=mapping))
    res.report = report
    if len(cleaned):
        out = db.load(dataset, cleaned, source=f"sharepoint:{list_name}")
        res.loaded = out["rows"]
        report.warnings += out["warnings"]
    db.audit(user, "sync", f"{list_name}: fetched={res.fetched} loaded={res.loaded} rejected={len(report.rejected)}")
    return res


def write_mock_list(folder: str | Path, list_name: str, sales_df: pd.DataFrame) -> Path:
    """Create a mock Microsoft List from a sales DataFrame (for demos/tests)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    items = []
    for i, r in enumerate(sales_df.itertuples(index=False), 1):
        items.append({"id": str(i), "lastModifiedDateTime": "2026-11-01T09:00:00Z",
                      "fields": {"SaleDate": r.date, "StoreCode": r.store_id, "ItemCode": r.sku,
                                 "Quantity": r.units_sold, "UnitPrice": r.unit_price}})
    path = folder / f"{list_name}.json"
    path.write_text(json.dumps({"value": items}, indent=1), encoding="utf-8")
    return path
