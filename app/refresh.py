"""Week 7: manual and scheduled data refresh.

refresh_folder() loads every new .csv/.xlsx in the incoming folder:
  * files are loaded in a safe order: stores -> products -> sales/inventory
  * a file whose content was already loaded (same SHA-256 hash) is skipped
  * a broken file is logged as 'failed' and the others still load
  * processed files can be moved to incoming/processed/

Run manually:      python -m app.refresh
Schedule (Linux):  0 6 * * *  cd /path/to/project && python -m app.refresh
Schedule (Windows): Task Scheduler -> python -m app.refresh  (see docs/setup_guide.md)
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from app.ingestion import IngestionError, ingest
from app.storage import Database, file_hash

ORDER = {"stores": 0, "products": 1, "sales": 2, "inventory": 2}


def refresh_folder(db: Database, folder: str | Path, user: str = "scheduler", move_processed: bool = False,
                   sharepoint=None) -> list[dict]:
    folder = Path(folder)
    results = []
    files = [p for p in sorted(folder.glob("*")) if p.suffix.lower() in (".csv", ".xlsx") and p.is_file()]
    staged = []
    for path in files:
        try:
            df, report = ingest(path)
            staged.append((ORDER[report.dataset], path, df, report))
        except IngestionError as e:
            db.log_ingest(path.name, "", "unknown", 0, 0, user, status="failed")
            results.append({"file": path.name, "status": "failed", "error": str(e)})
    for _, path, df, report in sorted(staged, key=lambda x: x[0]):
        h = file_hash(path.read_bytes())
        if db.already_loaded(h, report.dataset):
            results.append({"file": path.name, "dataset": report.dataset, "status": "skipped (already loaded)"})
            continue
        try:
            out = db.load(report.dataset, df, source=path.name)
        except Exception as e:  # database problem -> whole file rolled back
            db.log_ingest(path.name, h, report.dataset, 0, len(report.rejected), user, status="failed")
            results.append({"file": path.name, "status": "failed", "error": str(e)})
            continue
        db.log_ingest(path.name, h, report.dataset, out["rows"], len(report.rejected), user)
        results.append({"file": path.name, "dataset": report.dataset, "status": "loaded",
                        "rows": out["rows"], "rejected": len(report.rejected),
                        "warnings": report.warnings + out["warnings"]})
        if move_processed:
            dest = folder / "processed"
            dest.mkdir(exist_ok=True)
            shutil.move(str(path), dest / path.name)
    if sharepoint is not None:
        from app.sharepoint import sync_list
        adapter, lists = sharepoint
        for list_name, dataset in lists:
            r = sync_list(db, adapter, list_name, dataset, user)
            results.append({"file": f"sharepoint:{list_name}", "dataset": dataset,
                            "status": "failed" if r.errors else "loaded", "rows": r.loaded, "errors": r.errors})
    db.audit(user, "refresh", f"{len(results)} item(s)")
    return results


def main():
    from app.config import DB_PATH, INCOMING_DIR
    ap = argparse.ArgumentParser(description="Load new files from the incoming folder")
    ap.add_argument("--folder", default=str(INCOMING_DIR))
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--move", action="store_true", help="move loaded files to processed/")
    a = ap.parse_args()
    for r in refresh_folder(Database(a.db), a.folder, move_processed=a.move):
        print(r)


if __name__ == "__main__":
    main()
