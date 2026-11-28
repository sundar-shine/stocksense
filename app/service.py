"""Small shared helpers used by the API, the UI and the scripts."""
from __future__ import annotations

from pathlib import Path

from app.config import DB_PATH, SAMPLE_DIR, USERS_FILE
from app.ingestion import ingest
from app.rbac import load_users
from app.storage import Database, file_hash


def get_db(path: str | Path | None = None) -> Database:
    return Database(path or DB_PATH)


def get_users():
    return load_users(USERS_FILE)


def load_sample_data(db: Database, folder: str | Path = SAMPLE_DIR, user: str = "setup") -> list[dict]:
    """Load the synthetic sample files (creates them first if missing)."""
    folder = Path(folder)
    if not (folder / "sales.csv").exists():
        from app.data_gen import write_sample_files
        write_sample_files(folder)
    out = []
    for ds in ["stores", "products", "sales", "inventory"]:
        path = folder / f"{ds}.csv"
        df, report = ingest(path)
        res = db.load(ds, df, source=path.name)
        db.log_ingest(path.name, file_hash(path.read_bytes()), ds, res["rows"], len(report.rejected), user)
        out.append({"dataset": ds, "rows": res["rows"], "rejected": len(report.rejected)})
    return out
