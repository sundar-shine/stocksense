"""Excel/CSV upload, SMART column mapping and cleaning.

Flow:  read_file -> detect_dataset -> suggest_mapping -> apply_mapping -> clean
Every decision the cleaner makes is written into a ValidationReport so a
person can see exactly what was changed or rejected.

What is new compared with the first version (Week 2):
  * Column names are matched in 4 ways: exact synonym, word rules ("Total Qty
    Sold"), spelling-tolerant fuzzy match ("Quantiy"), and by looking at the
    VALUES (a column full of dates is the date column).
  * The header row can be anywhere in the first 40 rows (title lines are skipped),
    Excel files with several sheets pick the sheet that looks like sales/stock,
    and "Total" rows are dropped.
  * One file can hold sales AND stock together ("combined").
  * A file without a store column is treated as one shop; a file with only a
    product NAME (no code) uses the name as the code; an "Amount" column can
    replace the unit price.

Cleaning policy (also in docs/data_dictionary.md):
  * ids are trimmed and upper-cased
  * dates: ISO, dd/mm/yyyy, dd-mm-yyyy, dd.mm.yyyy, yyyy/mm/dd and Excel
    serial numbers are accepted. Day-first is assumed (Indian format).
  * numbers: rupee symbol, commas and spaces are removed
  * rows missing a required field, with a bad date, or with a negative
    quantity are REJECTED (never guessed)
  * exact duplicate rows are removed
  * sales: several rows for the same date+store+sku are summed (treated as
    separate bills); inventory: the last snapshot is kept
"""
from __future__ import annotations

import csv
import difflib
import io
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

import numpy as np
import pandas as pd


class IngestionError(Exception):
    """Raised when a file cannot be used at all (wrong type, empty, unmapped)."""


# --------------------------------------------------------------------------- schemas
SCHEMAS: dict[str, dict[str, list[str]]] = {
    "sales": {"required": ["date", "store_id", "sku", "units_sold"],
              "optional": ["unit_price", "revenue", "product_name", "category", "store_name", "unit_cost"]},
    "inventory": {"required": ["date", "store_id", "sku", "stock_on_hand"],
                  "optional": ["product_name", "category", "store_name", "unit_cost"]},
    "products": {"required": ["sku", "product_name"],
                 "optional": ["category", "unit_price", "unit_cost", "lead_time_days", "reorder_point"]},
    "stores": {"required": ["store_id", "store_name"], "optional": ["city"]},
}
COMBINED = "combined"   # one file with sales AND stock columns
ALL_KINDS = [COMBINED] + list(SCHEMAS)


def fields_for(dataset: str) -> list[str]:
    if dataset == COMBINED:
        return list(dict.fromkeys(SCHEMAS["sales"]["required"] + SCHEMAS["sales"]["optional"] + ["stock_on_hand"]))
    s = SCHEMAS[dataset]
    return s["required"] + s["optional"]


def missing_inputs(dataset: str, mapped_fields) -> list[str]:
    """What the USER'S FILE must still supply. (store is optional; a product code OR name is enough.)"""
    m = set(mapped_fields)
    miss: list[str] = []
    if dataset in ("sales", "inventory", COMBINED):
        if "date" not in m:
            miss.append("date")
        if dataset in ("sales", COMBINED) and "units_sold" not in m:
            miss.append("units_sold")
        if dataset in ("inventory", COMBINED) and "stock_on_hand" not in m:
            miss.append("stock_on_hand")
        if not ({"sku", "product_name"} & m):
            miss.append("sku or product_name")
    elif dataset == "products":
        if not ({"sku", "product_name"} & m):
            miss.append("sku or product_name")
    elif dataset == "stores":
        if not ({"store_id", "store_name"} & m):
            miss.append("store_id or store_name")
    return miss


# --------------------------------------------------------------------------- synonyms (normalised: lower case, letters+digits only)
SYNONYMS: dict[str, list[str]] = {
    "date": ["date", "saledate", "billdate", "txndate", "transactiondate", "invoicedate", "day", "stockdate",
             "snapshotdate", "orderdate", "dateofsale", "salesdate", "trandate", "posdate", "docdate", "transdate",
             "billingdate", "entrydate", "businessdate", "reportdate", "asofdate", "dt", "datetime", "timestamp"],
    "store_id": ["storeid", "store", "storecode", "branch", "branchcode", "branchid", "outlet", "outletid", "location",
                 "shopid", "shop", "shopcode", "outletcode", "locationcode", "warehouse", "godown", "site", "storeno"],
    "store_name": ["storename", "branchname", "outletname", "shopname", "locationname", "sitename"],
    "sku": ["sku", "itemcode", "productcode", "productid", "itemid", "itemno", "itemnumber", "articlecode", "barcode",
            "upc", "ean", "partno", "materialcode", "skucode", "code", "productno", "stockcode", "item", "product",
            "article", "material"],
    "product_name": ["productname", "itemname", "name", "description", "product", "item", "itemdescription",
                     "particulars", "goods", "productdescription", "itemdesc", "articlename", "materialname",
                     "materialdescription", "article", "material"],
    "units_sold": ["unitssold", "qty", "quantity", "units", "qtysold", "salesqty", "soldqty", "quantitysold",
                   "salesquantity", "salesunits", "unitsale", "unitsales", "saleqty", "pieces", "pcs", "volume",
                   "sold", "salesvolume", "soldunits", "billedqty", "billedquantity", "invoicedqty", "issuedqty",
                   "noofunits", "nos"],
    "unit_price": ["unitprice", "price", "rate", "sellingprice", "mrp", "sp", "saleprice", "salesprice", "unitrate",
                   "priceperunit", "sellprice", "retailprice", "itemprice", "sellingrate"],
    "revenue": ["revenue", "amount", "salesamount", "totalamount", "netamount", "value", "salesvalue", "linetotal",
                "grossamount", "billamount", "netsales", "turnover", "amt", "saleamount", "totalsales",
                "totalrevenue", "lineamount", "extendedprice"],
    "stock_on_hand": ["stockonhand", "stock", "closingstock", "onhand", "soh", "qtyonhand", "balanceqty", "balance",
                      "currentstock", "availablestock", "availableqty", "stockqty", "closingqty", "closingbalance",
                      "inventory", "instock", "stockbalance", "quantityonhand", "onhandqty", "currentqty",
                      "availablequantity", "endingstock", "closing"],
    "unit_cost": ["unitcost", "cost", "costprice", "purchaseprice", "cp", "buyingprice", "purchasecost", "landedcost",
                  "unitpurchaseprice", "purchaserate", "buyprice"],
    "lead_time_days": ["leadtimedays", "leadtime", "supplierleadtime", "deliverydays", "leaddays", "leadtimeindays"],
    "reorder_point": ["reorderpoint", "rop", "reorderlevel", "minstock", "minimumstock", "minqty", "reorderlvl"],
    "category": ["category", "group", "department", "itemgroup", "productgroup", "productcategory", "class", "type",
                 "segment", "subcategory", "categoryname", "itemcategory", "dept", "family"],
    "city": ["city", "town", "district"],
}
# for a STOCK file a plain "Qty / Quantity / Units" means stock on hand
INVENTORY_EXTRA = {"stock_on_hand": ["qty", "quantity", "units", "qtyavailable", "quantityavailable", "nos"]}
AMBIG_ITEM = {"item", "product", "article", "material"}   # could be a code OR a name -> decided by looking at values

NUMERIC_FIELDS = {"units_sold", "unit_price", "revenue", "stock_on_hand", "unit_cost", "lead_time_days", "reorder_point"}
ID_FIELDS = {"store_id", "sku"}
KEYS = {"sales": ["date", "store_id", "sku"], "inventory": ["date", "store_id", "sku"],
        "products": ["sku"], "stores": ["store_id"]}


@dataclass
class ValidationReport:
    dataset: str
    file_name: str = ""
    rows_in: int = 0
    rows_out: int = 0
    duplicates_removed: int = 0
    rows_merged: int = 0
    date_formats_seen: dict = field(default_factory=dict)
    rejected: list = field(default_factory=list)   # [{"row": n, "reason": "..."}]
    warnings: list = field(default_factory=list)
    mapping: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.rows_out > 0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["rejected_count"] = len(self.rejected)
        d["rejected"] = self.rejected[:50]
        return d

    def to_markdown(self) -> str:
        lines = [f"# Validation report: {self.file_name or self.dataset}",
                 f"- Dataset: **{self.dataset}**",
                 f"- Rows in file: {self.rows_in}",
                 f"- Rows loaded: {self.rows_out}",
                 f"- Exact duplicates removed: {self.duplicates_removed}",
                 f"- Rows merged (same key): {self.rows_merged}",
                 f"- Rows rejected: {len(self.rejected)}",
                 f"- Date formats seen: {self.date_formats_seen or '-'}",
                 f"- Column mapping: {self.mapping}"]
        if self.warnings:
            lines.append("\n## Warnings")
            lines += [f"- {w}" for w in self.warnings]
        if self.rejected:
            lines.append("\n## Rejected rows (first 50)")
            lines.append("| Row in file | Reason |\n|---|---|")
            lines += [f"| {r['row']} | {r['reason']} |" for r in self.rejected[:50]]
        return "\n".join(lines)


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def _tokens(name: str) -> list[str]:
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name))
    return [t for t in re.split(r"[^A-Za-z0-9]+", s.lower()) if t]


def _slug(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    return re.sub(r"[^A-Za-z0-9]+", "-", str(v)).strip("-").upper() or None


# --------------------------------------------------------------------------- reading
def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _read_csv_raw(raw: bytes) -> pd.DataFrame:
    text = _decode(raw)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    width = max((len(r) for r in rows), default=0)
    return pd.DataFrame([r + [""] * (width - len(r)) for r in rows], dtype=object)


def _numberish(v) -> bool:
    if isinstance(v, (int, float, np.integer, np.floating)):
        return True
    return bool(re.fullmatch(r"[₹$]?\s*-?[\d,]+(\.\d+)?\s*%?", str(v).strip()))


def _find_header(raw: pd.DataFrame, max_scan: int = 40) -> int:
    """First row that looks like column names: several cells, all text, no numbers."""
    width = int(raw.notna().sum(axis=1).head(60).max())
    for i in range(min(len(raw), max_scan)):
        vals = [v for v in raw.iloc[i] if v is not None]
        if len(vals) >= max(2, int(0.6 * width)) and not any(_numberish(v) for v in vals):
            return i
    return 0


_TOTAL_WORDS = {"total", "grand total", "subtotal", "sub total", "sub-total", "grand-total"}


def _frame_from_raw(raw: pd.DataFrame) -> pd.DataFrame:
    raw = raw.map(lambda v: None if (v is None or (isinstance(v, float) and np.isnan(v))
                                     or (isinstance(v, str) and v.strip() == "")) else v)
    raw = raw.dropna(how="all").dropna(axis=1, how="all")
    if raw.empty:
        raise IngestionError("The file has no data rows")
    orig_index = raw.index.to_list()               # 0-based position in the sheet
    raw = raw.reset_index(drop=True)
    h = _find_header(raw)
    names, seen = [], {}
    for i, v in enumerate(raw.iloc[h]):
        n = str(v).strip() if v is not None else f"Column {i + 1}"
        if n in seen:
            seen[n] += 1
            n = f"{n} ({seen[n]})"
        else:
            seen[n] = 1
        names.append(n)
    body = raw.iloc[h + 1:].copy()
    rownums = [orig_index[i] + 1 for i in body.index]  # row number as seen in Excel
    body.columns = names
    # drop "Total" lines that exports like to add at the bottom
    is_total = body.apply(lambda r: any(isinstance(v, str) and v.strip().lower() in _TOTAL_WORDS for v in r), axis=1)
    keep = ~is_total
    body = body[keep].reset_index(drop=True)
    rownums = [r for r, k in zip(rownums, keep) if k]
    if body.empty:
        raise IngestionError("The file has no data rows")
    body.attrs["row_numbers"] = rownums
    body.attrs["header_row"] = orig_index[h] + 1
    return body


def read_file(source, file_name: str | None = None, sheet: str | None = None) -> pd.DataFrame:
    """Read CSV or Excel from a path, bytes or file-like object.

    The header row is found automatically. For Excel files with several sheets the
    sheet that looks most like sales/stock data is used (or the one you name)."""
    if isinstance(source, (str, Path)):
        file_name = file_name or Path(source).name
        if not Path(source).exists():
            raise IngestionError(f"File not found: {source}")
        raw = Path(source).read_bytes()
    elif isinstance(source, bytes):
        raw = source
    else:
        raw = source.read()
    if not file_name:
        raise IngestionError("file_name is needed to know the file type")
    if not raw or not raw.strip():
        raise IngestionError("The file is empty")

    ext = Path(file_name).suffix.lower()
    if ext not in (".csv", ".xlsx", ".xlsm"):
        raise IngestionError(f"Unsupported file type '{ext}'. Use .csv or .xlsx")
    try:
        if ext == ".csv":
            df = _frame_from_raw(_read_csv_raw(raw))
            df.attrs.update(sheet=None, sheets=[])
            return df
        xl = pd.ExcelFile(io.BytesIO(raw), engine="openpyxl")
        best = None
        for name in ([sheet] if sheet else xl.sheet_names):
            try:
                cand = _frame_from_raw(xl.parse(name, header=None, dtype=object))
            except IngestionError:
                continue
            score = (1 if detect_dataset(cand.columns, cand) else 0, len(cand))
            if best is None or score > best[0]:
                best = (score, name, cand)
        if best is None:
            raise IngestionError("The file has no data rows")
        df = best[2]
        df.attrs.update(sheet=best[1], sheets=list(xl.sheet_names))
        return df
    except IngestionError:
        raise
    except Exception as e:  # broken file, wrong content, etc.
        raise IngestionError(f"Could not read '{file_name}': {e}") from e


# --------------------------------------------------------------------------- smart mapping
_MONEY = {"price", "rate", "mrp", "amount", "amt", "value", "revenue", "cost", "total"}
_QTY = {"qty", "quantity", "units", "unit", "pcs", "pieces", "volume", "nos"}


def _rule_score(tokens: list[str], field_name: str) -> float:
    """Word rules, e.g. 'Total Qty Sold' -> units_sold, 'Closing Stock Qty' -> stock_on_hand."""
    t = set(tokens)
    if field_name == "units_sold":
        if t & {"sold", "sales", "sale", "billed", "invoiced", "issued"} and t & _QTY and not t & (_MONEY - {"total"}):
            return 0.9
    elif field_name == "stock_on_hand":
        if (t & {"closing", "current", "available", "ending", "balance", "bal", "onhand", "soh", "stock", "inventory"}
                and t & (_QTY | {"stock", "balance", "bal", "onhand", "soh", "inventory", "hand"})
                and not t & {"value", "amount", "cost", "price", "reorder", "min", "max", "opening", "date",
                             "location", "store", "code", "name", "type", "category", "group", "status", "id", "no"}):
            return 0.88
    elif field_name == "unit_price":
        if t & {"price", "rate", "mrp"} and not t & {"cost", "purchase", "buying", "total", "amount", "landed"}:
            return 0.88
    elif field_name == "unit_cost":
        if t & {"cost", "purchase", "buying", "landed"} and t & {"price", "rate", "cost"}:
            return 0.88
    elif field_name == "revenue":
        if t & {"amount", "revenue", "amt", "turnover"} and not t & {"tax", "gst", "discount", "cost", "purchase"}:
            return 0.85
    elif field_name == "category":
        if t & {"category", "categories"}:
            return 0.9
    return 0.0


def _score(col: str, field_name: str, dataset: str) -> float:
    n, toks = _norm(col), _tokens(col)
    syns = list(SYNONYMS.get(field_name, []))
    if dataset == "inventory":
        syns += INVENTORY_EXTRA.get(field_name, [])
    best = 0.0
    if n in syns or n == _norm(field_name):
        return 1.0
    best = max(best, _rule_score(toks, field_name))
    if len(n) >= 5:                        # spelling-tolerant: "Quantiy", "Closing Stok"
        for s in syns:
            if len(s) >= 5:
                r = difflib.SequenceMatcher(None, n, s).ratio()
                if r >= 0.86:
                    best = max(best, 0.95 * r)
    return best


def _looks_like_name(values: pd.Series) -> bool:
    v = values.dropna().astype(str).head(200)
    if v.empty:
        return False
    texty = v.map(lambda s: (" " in s.strip()) or (any(ch.islower() for ch in s) and any(ch.isalpha() for ch in s)))
    return texty.mean() > 0.5


def _looks_like_dates(values: pd.Series) -> bool:
    v = values.dropna().head(200)
    if v.empty:
        return False
    def datey(x):
        if hasattr(x, "year") and hasattr(x, "month"):
            return True
        s = str(x).strip()
        return bool(re.search(r"[/\-.]", s)) and bool(re.search(r"\d", s)) and not _numberish(s)
    if v.map(datey).mean() < 0.9:
        return False
    parsed, _ = parse_dates(v.astype(object).where(v.notna(), ""))
    return parsed.notna().mean() >= 0.9


def suggest_mapping(columns, dataset: str, df: pd.DataFrame | None = None) -> dict[str, str]:
    """Return {canonical_field: source_column}. Pass df to let the VALUES help (dates, codes vs names)."""
    cols = list(columns)
    cand = []
    for ci, c in enumerate(cols):
        for f in fields_for(dataset):
            sc = _score(c, f, dataset)
            if sc >= 0.8:
                cand.append((sc, -ci, f, c))
    cand.sort(reverse=True)
    mapping: dict[str, str] = {}
    used: set = set()
    for sc, _, f, c in cand:
        if f in mapping or c in used:
            continue
        mapping[f] = c
        used.add(c)

    if df is not None:
        # "Item" / "Product": a code or a name? look at the values
        for f in ("sku", "product_name"):
            c = mapping.get(f)
            if c and _norm(c) in AMBIG_ITEM and c in df.columns:
                target = "product_name" if _looks_like_name(df[c]) else "sku"
                if target != f and target not in mapping:
                    mapping[target] = mapping.pop(f)
        # still no date column? find a column full of dates
        if "date" in fields_for(dataset) and "date" not in mapping:
            for c in cols:
                if c not in used and c in df.columns and c not in mapping.values() and _looks_like_dates(df[c]):
                    mapping["date"] = c
                    break
    return mapping


def detect_dataset(columns, df: pd.DataFrame | None = None, file_name: str | None = None) -> str | None:
    """Decide what the file contains: combined (sales+stock), sales, inventory, products or stores."""
    cols = list(columns)
    stockish = bool(re.search(r"stock|inventory|closing|on.?hand|soh|balance", (file_name or "").lower()))
    order = [COMBINED, "inventory", "sales", "products", "stores"] if stockish else \
        [COMBINED, "sales", "inventory", "products", "stores"]
    for ds in order:
        m = set(suggest_mapping(cols, ds, df))
        if ds == "products":
            ok = bool({"sku", "product_name"} & m) and "date" not in m and \
                 bool(m & {"unit_price", "unit_cost", "category", "lead_time_days", "reorder_point"})
        elif ds == "stores":
            ok = bool({"store_id", "store_name"} & m) and not ({"sku", "product_name", "date"} & m)
        else:
            ok = not missing_inputs(ds, m)
        if ok:
            return ds
    return None


def apply_mapping(df: pd.DataFrame, mapping: dict[str, str], dataset: str) -> pd.DataFrame:
    mapping = {f: c for f, c in mapping.items() if c in df.columns}
    miss = missing_inputs(dataset, mapping)
    if miss:
        raise IngestionError(f"Required column(s) not mapped for {dataset}: {', '.join(miss)}")
    out = pd.DataFrame({f: df[src] for f, src in mapping.items()})
    out["_row"] = df.attrs.get("row_numbers") or list(range(2, len(df) + 2))
    notes: list[str] = []
    if dataset in ("sales", "inventory", COMBINED):
        if "store_id" not in out and "store_name" not in out:
            out["store_id"], out["store_name"] = "MAIN", "Main shop"
            notes.append("No store/branch column found, so all rows are treated as one shop ('Main shop').")
    if "store_id" not in out and "store_name" in out:
        out["store_id"] = out["store_name"].map(_slug)
    elif "store_name" not in out and "store_id" in out and dataset in ("sales", "inventory", COMBINED, "stores"):
        out["store_name"] = out["store_id"]                       # shop names are often typed in the id column
    if dataset == "stores":
        pass
    elif "sku" not in out:
        out["sku"] = out["product_name"].map(_slug)
        notes.append("No product-code column found, so the product name is used as the product code.")
    elif "product_name" not in out and dataset == "products":
        out["product_name"] = out["sku"]
    if dataset in ("sales", COMBINED) and "unit_price" not in out and "revenue" not in out:
        notes.append("No price or amount column found: revenue cannot be calculated, so the dashboard will show units only.")
    out.attrs["notes"] = notes
    return out


def split_combined(mapped: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    common = ["_row", "date", "store_id", "sku", "store_name", "product_name", "category", "unit_cost"]
    s_cols = [c for c in common + ["units_sold", "unit_price", "revenue"] if c in mapped.columns]
    i_cols = [c for c in common + ["stock_on_hand"] if c in mapped.columns]
    return mapped[s_cols].copy(), mapped[i_cols].copy()


# --------------------------------------------------------------------------- cleaning helpers
DATE_FORMATS = [("%Y-%m-%d", "yyyy-mm-dd"), ("%d/%m/%Y", "dd/mm/yyyy"), ("%d-%m-%Y", "dd-mm-yyyy"),
                ("%d.%m.%Y", "dd.mm.yyyy"), ("%Y/%m/%d", "yyyy/mm/dd"), ("%d/%m/%y", "dd/mm/yy"),
                ("%d-%b-%Y", "dd-Mon-yyyy"), ("%d %b %Y", "dd Mon yyyy"), ("%d-%m-%y", "dd-mm-yy"),
                ("%Y-%m-%d %H:%M:%S", "yyyy-mm-dd hh:mm:ss"), ("%d/%m/%Y %H:%M", "dd/mm/yyyy hh:mm"),
                ("%d/%m/%Y %H:%M:%S", "dd/mm/yyyy hh:mm:ss")]


def parse_dates(values: pd.Series) -> tuple[pd.Series, dict]:
    """Parse a column that may contain several date formats. Returns (dates, format counts)."""
    result = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
    seen: dict[str, int] = {}
    remaining = values.copy()

    is_dt = remaining.map(lambda v: isinstance(v, (pd.Timestamp,)) or hasattr(v, "year") and hasattr(v, "month"))
    if is_dt.any():
        result[is_dt] = pd.to_datetime(remaining[is_dt], errors="coerce")
        seen["excel date"] = int(is_dt.sum())
    text = remaining[~is_dt].astype(str).str.strip()

    num = pd.to_numeric(text, errors="coerce")
    serial = num.between(20000, 80000)
    if serial.any():
        result[serial[serial].index] = pd.to_datetime(num[serial], unit="D", origin="1899-12-30")
        seen["excel serial"] = int(serial.sum())
    text = text[~serial]

    for fmt, label in DATE_FORMATS:
        todo = result[text.index].isna()
        if not todo.any():
            break
        parsed = pd.to_datetime(text[todo], format=fmt, errors="coerce")
        hit = parsed.notna()
        if hit.any():
            result[parsed[hit].index] = parsed[hit]
            seen[label] = seen.get(label, 0) + int(hit.sum())
    return result.dt.normalize(), seen


def to_number(values: pd.Series) -> pd.Series:
    cleaned = values.astype(str).str.replace(r"[₹,\s]|Rs\.?|INR", "", regex=True)
    cleaned = cleaned.replace({"": None, "nan": None, "None": None, "NaN": None, "-": None})
    return pd.to_numeric(cleaned, errors="coerce")


# --------------------------------------------------------------------------- main cleaner
def clean(df: pd.DataFrame, dataset: str, report: ValidationReport | None = None) -> tuple[pd.DataFrame, ValidationReport]:
    report = report or ValidationReport(dataset=dataset)
    report.rows_in = len(df)
    schema = SCHEMAS[dataset]
    df = df.copy()

    # 1. exact duplicates (ignoring our row-number column)
    data_cols = [c for c in df.columns if c != "_row"]
    dup = df.duplicated(subset=data_cols, keep="first")
    report.duplicates_removed = int(dup.sum())
    df = df[~dup]
    n_raw_dups = report.duplicates_removed

    bad = pd.Series("", index=df.index, dtype=object)

    def mark(mask, reason):
        nonlocal bad
        mask = mask & (bad == "")
        bad = bad.mask(mask, reason)

    # 2. ids / text
    for f in df.columns:
        if f == "_row" or f in NUMERIC_FIELDS or f == "date":
            continue
        s = df[f].astype(object).where(df[f].notna(), None)
        s = s.map(lambda v: None if v is None else str(v).strip())
        s = s.replace({"": None, "nan": None, "None": None})
        if f in ID_FIELDS:
            s = s.map(lambda v: v.upper() if isinstance(v, str) else v)
        df[f] = s

    # 3. dates
    if "date" in df.columns:
        raw = df["date"]
        parsed, seen = parse_dates(raw.where(raw.notna(), ""))
        report.date_formats_seen = seen
        mark(parsed.isna() & raw.notna() & (raw.astype(str).str.strip() != ""), "invalid date")
        df["date"] = parsed

    # 4. numbers
    for f in NUMERIC_FIELDS & set(df.columns):
        raw = df[f]
        num = to_number(raw)
        not_blank = raw.notna() & (raw.astype(str).str.strip().isin(["", "nan", "None"]) == False)  # noqa: E712
        mark(num.isna() & not_blank, f"{f} is not a number")
        df[f] = num

    # 4b. rows that only became identical after cleaning ("₹480" vs 480, "Soap " vs "SOAP")
    dup2 = df.duplicated(subset=data_cols, keep="first")
    if dup2.any():
        report.duplicates_removed += int(dup2.sum())
        df = df[~dup2]
        bad = bad[df.index]

    # 5. required fields present
    for f in schema["required"]:
        mark(df[f].isna(), f"missing {f}")

    # 6. business rules
    for f in ("units_sold", "stock_on_hand"):
        if f in df.columns:
            mark(df[f] < 0, f"negative {f}")
    for f in ("unit_price", "revenue"):
        if f in df.columns:
            mark(df[f] < 0, f"negative {f}")
    if "unit_price" in df.columns and dataset == "sales" and df["unit_price"].isna().any() \
            and "revenue" not in df.columns:
        report.warnings.append(
            f"{int(df['unit_price'].isna().sum())} sales row(s) have no unit_price; "
            "the product master price will be used when loading.")

    rejected = df[bad != ""]
    report.rejected = [{"row": int(r), "reason": why} for r, why in zip(rejected["_row"], bad[bad != ""])]
    df = df[bad == ""].drop(columns="_row")

    # 7. same key more than once
    keys = KEYS[dataset]
    if df.duplicated(subset=keys).any():
        before = len(df)
        if dataset == "sales":
            agg = {c: "first" for c in df.columns if c not in keys}
            agg["units_sold"] = "sum"
            if "revenue" in df.columns:
                agg["revenue"] = lambda s: s.sum(min_count=1)
            if "unit_price" in df.columns:
                agg["unit_price"] = "mean"
            df = df.groupby(keys, as_index=False).agg(agg)
            report.warnings.append("Several rows for the same date+store+sku were summed as separate bills.")
        else:
            df = df.drop_duplicates(subset=keys, keep="last")
            report.warnings.append(f"Repeated {'+'.join(keys)} found; the last row was kept.")
        report.rows_merged = before - len(df)

    # 8. an Amount column can stand in for the price
    if dataset == "sales" and "revenue" in df.columns:
        if "unit_price" not in df.columns:
            df["unit_price"] = np.nan
        m = df["unit_price"].isna() & df["revenue"].notna() & (df["units_sold"] > 0)
        df.loc[m, "unit_price"] = df.loc[m, "revenue"] / df.loc[m, "units_sold"]

    if "date" in df.columns and len(df):
        df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    report.rows_out = len(df)
    if report.rows_out == 0:
        report.warnings.append("No valid rows left after cleaning.")
    return df.reset_index(drop=True), report


# --------------------------------------------------------------------------- one-call helpers
def analyze(raw: pd.DataFrame, file_name: str = "", dataset: str | None = None) -> dict:
    """What the upload screen shows before loading: detected type, mapping, what is missing."""
    kind = dataset or detect_dataset(raw.columns, raw, file_name)
    mapping = suggest_mapping(raw.columns, kind, raw) if kind else {}
    miss = missing_inputs(kind, mapping) if kind else ["could not recognise the columns"]
    return {"dataset": kind, "mapping": mapping, "missing": miss, "fields": [f for f in fields_for(kind) if f in _must_show(kind)] if kind else [],
            "fields_by_kind": {k: [f for f in fields_for(k) if f in _must_show(k)] for k in ALL_KINDS}}


def _must_show(kind: str) -> set:
    return {"sales": {"date", "units_sold", "sku", "product_name", "store_id", "unit_price", "revenue"},
            "inventory": {"date", "stock_on_hand", "sku", "product_name", "store_id"},
            COMBINED: {"date", "units_sold", "stock_on_hand", "sku", "product_name", "store_id", "unit_price", "revenue"},
            "products": {"sku", "product_name", "category", "unit_price", "unit_cost", "lead_time_days"},
            "stores": {"store_id", "store_name", "city"}}[kind]


def ingest_all(source, file_name: str | None = None, dataset: str | None = None,
               mapping: dict[str, str] | None = None, sheet: str | None = None
               ) -> list[tuple[str, pd.DataFrame, ValidationReport]]:
    """read + detect + map + clean. A combined file returns two parts (sales, inventory)."""
    raw = read_file(source, file_name, sheet)
    name = file_name or (Path(source).name if isinstance(source, (str, Path)) else "upload")
    kind = dataset or detect_dataset(raw.columns, raw, name)
    if kind is None:
        raise IngestionError("Could not recognise the columns. Columns found: " + ", ".join(map(str, raw.columns)))
    mapping = mapping or suggest_mapping(raw.columns, kind, raw)
    mapped = apply_mapping(raw, mapping, kind)
    notes = mapped.attrs.get("notes", [])
    if kind == COMBINED:
        s, i = split_combined(mapped)
        parts = [("sales", s), ("inventory", i)]
    else:
        parts = [(kind, mapped)]
    out = []
    for ds, part in parts:
        rep = ValidationReport(dataset=ds, file_name=name, mapping=mapping)
        cleaned, rep = clean(part, ds, rep)
        rep.warnings = list(notes) + rep.warnings
        out.append((ds, cleaned, rep))
    return out


def ingest(source, file_name: str | None = None, dataset: str | None = None,
           mapping: dict[str, str] | None = None) -> tuple[pd.DataFrame, ValidationReport]:
    """Same as ingest_all but returns only the first part (kept for the old UI and tests)."""
    _, df, rep = ingest_all(source, file_name, dataset, mapping)[0]
    return df, rep
