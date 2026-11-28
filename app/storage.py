"""Week 2: normalized SQLite data model.

Tables
  stores(store_id PK, store_name, city)
  products(sku PK, product_name, category, unit_price, unit_cost, lead_time_days, reorder_point)
  sales(date, store_id, sku) PK -> units_sold, unit_price, revenue, source
  inventory(date, store_id, sku) PK -> stock_on_hand, source
  ingest_log     - every file loaded (with hash, so a refresh never loads the same file twice)
  approvals      - alert digests and weekly summaries waiting for human approval
  audit_log      - who did what

Loading is an UPSERT: loading a corrected file again replaces the old values
instead of doubling them. SQLite is used for the pilot; the SQL is plain enough
to move to PostgreSQL later (see docs/architecture.md).
"""
from __future__ import annotations

import hashlib
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS stores (
    store_id TEXT PRIMARY KEY, store_name TEXT NOT NULL, city TEXT);
CREATE TABLE IF NOT EXISTS products (
    sku TEXT PRIMARY KEY, product_name TEXT NOT NULL, category TEXT,
    unit_price REAL, unit_cost REAL, lead_time_days INTEGER, reorder_point REAL);
CREATE TABLE IF NOT EXISTS sales (
    date TEXT NOT NULL, store_id TEXT NOT NULL, sku TEXT NOT NULL,
    units_sold REAL NOT NULL CHECK (units_sold >= 0), unit_price REAL, revenue REAL, source TEXT,
    PRIMARY KEY (date, store_id, sku));
CREATE TABLE IF NOT EXISTS inventory (
    date TEXT NOT NULL, store_id TEXT NOT NULL, sku TEXT NOT NULL,
    stock_on_hand REAL NOT NULL CHECK (stock_on_hand >= 0), source TEXT,
    PRIMARY KEY (date, store_id, sku));
CREATE TABLE IF NOT EXISTS ingest_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, file_name TEXT, file_hash TEXT, dataset TEXT,
    rows_loaded INTEGER, rows_rejected INTEGER, loaded_by TEXT, loaded_at TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending_approval', created_by TEXT, created_at TEXT,
    reviewed_by TEXT, reviewed_at TEXT, sent_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, username TEXT, action TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS ix_sales_store ON sales(store_id, date);
CREATE INDEX IF NOT EXISTS ix_inv_store ON inventory(store_id, date);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _LockedConn:
    """One shared SQLite connection used from many threads (Streamlit runs every rerun on its own thread).
    Every call and every `with conn:` transaction takes the same lock, so two threads can never mix
    their statements (that mix-up shows up as 'InterfaceError: bad parameter or other API misuse')."""

    def __init__(self, raw):
        self.raw = raw
        self.lock = threading.RLock()

    def _call(self, name, *a, **k):
        with self.lock:
            return getattr(self.raw, name)(*a, **k)

    def execute(self, *a, **k): return self._call("execute", *a, **k)
    def executemany(self, *a, **k): return self._call("executemany", *a, **k)
    def executescript(self, *a, **k): return self._call("executescript", *a, **k)
    def commit(self): return self._call("commit")
    def rollback(self): return self._call("rollback")
    def close(self): return self._call("close")
    def backup(self, target): return self._call("backup", target)

    def __enter__(self):
        self.lock.acquire()
        try:
            self.raw.__enter__()
        except BaseException:
            self.lock.release()
            raise
        return self

    def __exit__(self, *exc):
        try:
            return self.raw.__exit__(*exc)
        finally:
            self.lock.release()


class Database:
    def __init__(self, path: str | Path = ":memory:"):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = _LockedConn(sqlite3.connect(self.path, check_same_thread=False))
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA_SQL)

    # ------------------------------------------------------------ helpers
    def query(self, sql: str, params: tuple | list = ()) -> pd.DataFrame:
        with self.conn.lock:
            return pd.read_sql_query(sql, self.conn.raw, params=list(params))

    def audit(self, username: str, action: str, detail: str = "") -> None:
        self.conn.execute("INSERT INTO audit_log(ts, username, action, detail) VALUES (?,?,?,?)",
                          (now(), username, action, detail))
        self.conn.commit()

    def already_loaded(self, h: str, dataset: str) -> bool:
        r = self.conn.execute("SELECT 1 FROM ingest_log WHERE file_hash=? AND dataset=? AND status='loaded'",
                              (h, dataset)).fetchone()
        return r is not None

    def log_ingest(self, file_name, h, dataset, loaded, rejected, user, status="loaded"):
        self.conn.execute(
            "INSERT INTO ingest_log(file_name,file_hash,dataset,rows_loaded,rows_rejected,loaded_by,loaded_at,status)"
            " VALUES (?,?,?,?,?,?,?,?)", (file_name, h, dataset, loaded, rejected, user, now(), status))
        self.conn.commit()

    # ------------------------------------------------------------ loading
    def load(self, dataset: str, df: pd.DataFrame, source: str = "upload") -> dict:
        """Upsert a cleaned dataframe. Returns {'rows': n, 'warnings': [...]}"""
        fn = {"stores": self._load_stores, "products": self._load_products,
              "sales": self._load_sales, "inventory": self._load_inventory}[dataset]
        with self.conn:  # one transaction: all or nothing
            return fn(df, source)

    def _load_stores(self, df, source):
        df = df.reindex(columns=["store_id", "store_name", "city"])
        self.conn.executemany(
            "INSERT INTO stores VALUES (?,?,?) ON CONFLICT(store_id) DO UPDATE SET "
            "store_name=excluded.store_name, city=COALESCE(excluded.city, stores.city)",
            _rows(df))
        return {"rows": len(df), "warnings": []}

    def _load_products(self, df, source):
        cols = ["sku", "product_name", "category", "unit_price", "unit_cost", "lead_time_days", "reorder_point"]
        df = df.reindex(columns=cols)
        sets = ", ".join(f"{c}=COALESCE(excluded.{c}, products.{c})" for c in cols[1:])
        self.conn.executemany(f"INSERT INTO products VALUES (?,?,?,?,?,?,?) ON CONFLICT(sku) DO UPDATE SET {sets}",
                              _rows(df))
        return {"rows": len(df), "warnings": []}

    def _ensure_masters(self, df) -> list[str]:
        """Unknown stores/products get a placeholder row so data is not lost; we warn about it."""
        warnings = []
        known_s = {r[0] for r in self.conn.execute("SELECT store_id FROM stores")}
        known_p = {r[0] for r in self.conn.execute("SELECT sku FROM products")}
        new_s = sorted(set(df["store_id"]) - known_s)
        new_p = sorted(set(df["sku"]) - known_p)
        def first(col):  # first non-empty value per id, if the file carried that column
            return {}
        sn = df.dropna(subset=["store_name"]).drop_duplicates("store_id").set_index("store_id")["store_name"].to_dict() \
            if "store_name" in df.columns else {}
        info = {}
        for c in ("product_name", "category", "unit_cost"):
            if c in df.columns:
                info[c] = df.dropna(subset=[c]).drop_duplicates("sku").set_index("sku")[c].to_dict()
        for s in new_s:
            self.conn.execute("INSERT INTO stores(store_id, store_name) VALUES (?,?)", (s, sn.get(s, s)))
        for p in new_p:
            self.conn.execute("INSERT INTO products(sku, product_name, category, unit_cost) VALUES (?,?,?,?)",
                              (p, info.get("product_name", {}).get(p, p), info.get("category", {}).get(p),
                               info.get("unit_cost", {}).get(p)))
        if new_s:
            warnings.append(f"Unknown store id(s) added as placeholders: {', '.join(new_s[:10])}")
        if new_p:
            warnings.append(f"Unknown SKU(s) added as placeholders: {', '.join(new_p[:10])}")
        return warnings

    def _load_sales(self, df, source):
        warnings = self._ensure_masters(df)
        df = df.copy()
        if "unit_price" not in df.columns:
            df["unit_price"] = None
        prices = dict(self.conn.execute("SELECT sku, unit_price FROM products"))
        df["unit_price"] = pd.to_numeric(df["unit_price"], errors="coerce")
        missing = df["unit_price"].isna()
        if missing.any():
            df.loc[missing, "unit_price"] = pd.to_numeric(df.loc[missing, "sku"].map(prices), errors="coerce")
        if df["unit_price"].isna().any():
            warnings.append(f"{int(df['unit_price'].isna().sum())} row(s) have no price anywhere; revenue left empty.")
        calc = df["units_sold"] * df["unit_price"]
        df["revenue"] = df["revenue"].fillna(calc) if "revenue" in df.columns else calc
        df["source"] = source
        df = df[["date", "store_id", "sku", "units_sold", "unit_price", "revenue", "source"]]
        self.conn.executemany(
            "INSERT INTO sales VALUES (?,?,?,?,?,?,?) ON CONFLICT(date,store_id,sku) DO UPDATE SET "
            "units_sold=excluded.units_sold, unit_price=excluded.unit_price, revenue=excluded.revenue, "
            "source=excluded.source", _rows(df))
        return {"rows": len(df), "warnings": warnings}

    def _load_inventory(self, df, source):
        warnings = self._ensure_masters(df)
        df = df.copy()
        df["source"] = source
        df = df[["date", "store_id", "sku", "stock_on_hand", "source"]]
        self.conn.executemany(
            "INSERT INTO inventory VALUES (?,?,?,?,?) ON CONFLICT(date,store_id,sku) DO UPDATE SET "
            "stock_on_hand=excluded.stock_on_hand, source=excluded.source", _rows(df))
        return {"rows": len(df), "warnings": warnings}

    # ------------------------------------------------------------ reading (store filter = data segregation)
    @staticmethod
    def _store_filter(stores, alias="s"):
        if stores is None:
            return "", []
        stores = list(stores)
        if not stores:
            return " AND 1=0", []
        return f" AND {alias}.store_id IN ({','.join('?' * len(stores))})", stores

    def sales(self, stores=None, start=None, end=None) -> pd.DataFrame:
        where, params = self._store_filter(stores)
        if start:
            where += " AND s.date >= ?"; params.append(str(start))
        if end:
            where += " AND s.date <= ?"; params.append(str(end))
        df = self.query(
            "SELECT s.date, s.store_id, st.store_name, s.sku, p.product_name, p.category, "
            "s.units_sold, s.unit_price, s.revenue, p.unit_cost "
            "FROM sales s JOIN stores st ON st.store_id=s.store_id JOIN products p ON p.sku=s.sku "
            "WHERE 1=1" + where + " ORDER BY s.date", params)
        df["date"] = pd.to_datetime(df["date"])
        return df

    def inventory(self, stores=None, start=None, end=None) -> pd.DataFrame:
        where, params = self._store_filter(stores, "i")
        if start:
            where += " AND i.date >= ?"; params.append(str(start))
        if end:
            where += " AND i.date <= ?"; params.append(str(end))
        df = self.query(
            "SELECT i.date, i.store_id, st.store_name, i.sku, p.product_name, p.category, i.stock_on_hand "
            "FROM inventory i JOIN stores st ON st.store_id=i.store_id JOIN products p ON p.sku=i.sku "
            "WHERE 1=1" + where + " ORDER BY i.date", params)
        df["date"] = pd.to_datetime(df["date"])
        return df

    def products(self) -> pd.DataFrame:
        return self.query("SELECT * FROM products ORDER BY sku")

    def stores(self, stores=None) -> pd.DataFrame:
        where, params = self._store_filter(stores)
        return self.query("SELECT * FROM stores s WHERE 1=1" + where + " ORDER BY store_id", params)

    def date_range(self, stores=None) -> tuple[str | None, str | None]:
        where, params = self._store_filter(stores)
        r = self.conn.execute("SELECT MIN(date), MAX(date) FROM sales s WHERE 1=1" + where, params).fetchone()
        return r[0], r[1]

    # ------------------------------------------------------------ approvals (human in the loop)
    def create_approval(self, kind: str, body: str, user: str) -> int:
        cur = self.conn.execute("INSERT INTO approvals(kind, body, created_by, created_at) VALUES (?,?,?,?)",
                                (kind, body, user, now()))
        self.conn.commit()
        self.audit(user, f"create_{kind}", f"id={cur.lastrowid}")
        return cur.lastrowid

    def get_approval(self, item_id: int) -> dict | None:
        cur = self.conn.execute("SELECT * FROM approvals WHERE id=?", (item_id,))
        row = cur.fetchone()
        if row is None:
            return None
        return dict(zip([c[0] for c in cur.description], row))

    def list_approvals(self, kind: str | None = None) -> pd.DataFrame:
        if kind:
            return self.query("SELECT * FROM approvals WHERE kind=? ORDER BY id DESC", (kind,))
        return self.query("SELECT * FROM approvals ORDER BY id DESC")

    def update_approval(self, item_id: int, **fields) -> None:
        sets = ", ".join(f"{k}=?" for k in fields)
        self.conn.execute(f"UPDATE approvals SET {sets} WHERE id=?", (*fields.values(), item_id))
        self.conn.commit()

    # ------------------------------------------------------------ backup / restore (Week 12)
    def backup(self, target: str | Path) -> Path:
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        dest = sqlite3.connect(str(target))
        with dest:
            self.conn.backup(dest)
        dest.close()
        return target

    @classmethod
    def restore(cls, backup_file: str | Path, target: str | Path) -> "Database":
        src = sqlite3.connect(str(backup_file))
        dest = sqlite3.connect(str(target))
        with dest:
            src.backup(dest)
        src.close(); dest.close()
        return cls(target)


def _native(v):
    """Any cell -> a plain Python value SQLite accepts (None for empty / NaN / NaT / NA)."""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d")
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):  # numpy scalar
        v = v.item()
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, int) and abs(v) >= 2 ** 63:
        return float(v)
    if isinstance(v, (int, float, str, bytes)):
        return v
    return str(v)  # Decimal, date, anything else


def _rows(df: pd.DataFrame):
    """DataFrame -> list of tuples of plain Python values (empty cells become NULL)."""
    return [tuple(_native(v) for v in r) for r in df.itertuples(index=False, name=None)]
