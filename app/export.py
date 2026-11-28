"""Week 6: Excel / CSV report export."""
from __future__ import annotations

import io

import pandas as pd
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter


def to_excel(sheets: dict[str, pd.DataFrame], meta: dict | None = None) -> bytes:
    """Write several DataFrames to one .xlsx (one sheet each) and return the bytes.
    A first 'About' sheet records who exported it, the filters and data period."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        if meta:
            pd.DataFrame({"Item": list(meta.keys()), "Value": [str(v) for v in meta.values()]}).to_excel(
                xw, sheet_name="About", index=False)
        for name, df in sheets.items():
            safe = "".join(ch for ch in name if ch not in r"[]:*?/\\")[:31] or "Sheet"
            out = df.copy()
            for c in out.columns:
                if pd.api.types.is_datetime64_any_dtype(out[c]):
                    out[c] = out[c].dt.strftime("%Y-%m-%d")
            out.to_excel(xw, sheet_name=safe, index=False)
        for ws in xw.book.worksheets:
            for cell in ws[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="1F4E78")
            for i, col in enumerate(ws.columns, 1):
                width = max((len(str(c.value)) for c in col if c.value is not None), default=8)
                ws.column_dimensions[get_column_letter(i)].width = min(max(width + 2, 10), 50)
            ws.freeze_panes = "A2"
    return buf.getvalue()


def to_csv(df: pd.DataFrame) -> bytes:
    # utf-8-sig so Excel opens the rupee symbol and Tamil text correctly
    return df.to_csv(index=False).encode("utf-8-sig")
