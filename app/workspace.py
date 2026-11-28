"""One active dataset at a time.

Uploading a new file REPLACES the previous dataset, so the dashboard and the chat
only ever see the file the user gave. (Multiple datasets are planned for later:
`MULTI_DATASET_ENABLED` stays False and the UI shows the option as disabled.)

A sales file and a stock file can be uploaded one after the other; both go into
the same workspace as long as `replace=False` is used for the second one.
"""
from __future__ import annotations

import json
from pathlib import Path

from app import config
from app.ingestion import IngestionError, analyze, ingest_all, read_file, COMBINED
from app.storage import Database, file_hash

MULTI_DATASET_ENABLED = False


class Workspace:
    def __init__(self, folder: str | Path | None = None):
        self.folder = Path(folder or config.DATA_DIR / "workspace")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.db_path = self.folder / "active.db"
        self.meta_path = self.folder / "meta.json"
        self.db = Database(self.db_path)
        self.meta = json.loads(self.meta_path.read_text()) if self.meta_path.exists() else {}
        self.meta.setdefault("settings", {"lead_time_days": 7, "safety_days": 2})
        self.meta["settings"].setdefault("overstock_days", 30)

    # ------------------------------------------------------------ state
    @property
    def has_data(self) -> bool:
        return self.db.date_range()[0] is not None

    @property
    def settings(self) -> dict:
        return self.meta["settings"]

    def set_settings(self, lead_time_days=None, safety_days=None, overstock_days=None) -> dict:
        if lead_time_days is not None:
            self.meta["settings"]["lead_time_days"] = max(1, min(60, int(lead_time_days)))
        if safety_days is not None:
            self.meta["settings"]["safety_days"] = max(0, min(30, int(safety_days)))
        if overstock_days is not None:
            self.meta["settings"]["overstock_days"] = max(7, min(365, int(overstock_days)))
        self._save()
        return self.settings

    def _save(self):
        self.meta_path.write_text(json.dumps(self.meta, indent=2))

    def reset(self):
        """Empty the dataset. Tables are cleared in place (the file is NOT deleted), because on Windows
        a database file that is still open cannot be removed."""
        conn = self.db.conn
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        with conn:
            conn.execute("PRAGMA foreign_keys = OFF")
            for t in tables:
                conn.execute(f'DELETE FROM "{t}"')
            conn.execute("PRAGMA foreign_keys = ON")
        if self.meta_path.exists():
            self.meta_path.unlink()
        self.meta = {"settings": self.meta.get("settings", {"lead_time_days": 7, "safety_days": 2, "overstock_days": 30})}

    # ------------------------------------------------------------ upload
    def preview(self, raw_bytes: bytes, file_name: str, sheet: str | None = None, dataset: str | None = None) -> dict:
        """What the upload screen shows BEFORE loading: columns, detected type, suggested mapping, sample rows."""
        raw = read_file(raw_bytes, file_name, sheet)
        info = analyze(raw, file_name, dataset or None)
        info.update(columns=[str(c) for c in raw.columns],
                    sample=raw.head(5).astype(str).to_dict("records"),
                    rows=len(raw), sheet=raw.attrs.get("sheet"), sheets=raw.attrs.get("sheets", []),
                    header_row=raw.attrs.get("header_row"), file_name=file_name)
        return info

    def load(self, raw_bytes: bytes, file_name: str, dataset: str | None = None, mapping: dict | None = None,
             sheet: str | None = None, replace: bool = True) -> dict:
        parts = ingest_all(raw_bytes, file_name, dataset, mapping, sheet)
        kinds = {k for k, _, _ in parts}
        if replace and (kinds & {"sales", "combined"} or not self.has_data):
            self.reset()
        elif replace:
            pass  # a stock-only file after a sales file is added to the same workspace
        h = file_hash(raw_bytes)
        results = []
        for ds, df, rep in parts:
            if ds in ("sales", "inventory") and len(df):
                res = self.db.load(ds, df, source=file_name)
            elif ds in ("products", "stores"):
                res = self.db.load(ds, df, source=file_name)
            else:
                res = {"rows": 0, "warnings": []}
            self.db.log_ingest(file_name, h, ds, res["rows"], len(rep.rejected), "web")
            d = rep.to_dict()
            d["load_warnings"] = [w for w in res["warnings"] if not w.startswith("Unknown")]
            results.append(d)
        files = self.meta.setdefault("files", [])
        if replace and (kinds & {"sales", "combined"}):
            files.clear()
        files.append({"file": file_name, "kinds": sorted(kinds)})
        self._save()
        return {"files": self.meta["files"], "reports": results, "summary": self.summary()}

    def load_sample(self) -> dict:
        from app.data_gen import write_sample_files
        from app.service import load_sample_data
        self.reset()
        sample = config.SAMPLE_DIR
        if not (sample / "sales.csv").exists():
            write_sample_files(sample)
        load_sample_data(self.db, sample, user="web")
        self.meta["files"] = [{"file": "sample data (3 shops, 10 products)", "kinds": ["sales", "inventory"]}]
        self._save()
        return {"files": self.meta["files"], "summary": self.summary()}

    def summary(self) -> dict:
        lo, hi = self.db.date_range()
        n_sales = self.db.conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
        n_inv = self.db.conn.execute("SELECT COUNT(*) FROM inventory").fetchone()[0]
        n_prod = self.db.conn.execute("SELECT COUNT(DISTINCT sku) FROM sales").fetchone()[0]
        n_store = self.db.conn.execute("SELECT COUNT(DISTINCT store_id) FROM sales").fetchone()[0]
        has_price = bool(self.db.conn.execute("SELECT COUNT(*) FROM sales WHERE revenue IS NOT NULL").fetchone()[0])
        return {"has_data": lo is not None, "date_from": lo, "date_to": hi, "sales_rows": n_sales,
                "stock_rows": n_inv, "products": n_prod, "shops": n_store, "has_revenue": has_price,
                "files": self.meta.get("files", []), "settings": self.settings,
                "multi_dataset_enabled": MULTI_DATASET_ENABLED}
