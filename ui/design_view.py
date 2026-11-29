"""Shows the video design (ui/design/view.html) inside Streamlit, using the real numbers from the Engine."""
from __future__ import annotations

import json
from pathlib import Path

_HTML = Path(__file__).parent / "design" / "view.html"
LIMIT = 5000  # every product is listed (the list scrolls); only the biggest sellers get the full forecast model


def build_data(eng, shop, days, filename):
    ov = eng.overview(shop, days)
    if not ov["fast"]:
        return None
    rows = sorted(eng.product_rows(shop, days), key=lambda r: -r["units"])[:LIMIT]
    det = {}
    for r in rows:
        d = eng.product_detail(r["sku"], shop, days)
        if not d:
            continue
        h, f = d["history"], d["forecast"]
        det[r["sku"]] = {"name": d["name"], "category": d["category"], "price": d["price"], "sold_total": d["sold_total"],
                         "recent": d["sold_recent"], "order": d["order"], "by_shop": d["by_shop"], "model": d["model"],
                         "acc": d.get("accuracy_pct"), "h": {"d": h["dates"][-max(days, 14):], "u": h["units"][-max(days, 14):]},
                         "f": {"d": f["dates"], "u": f["units"], "lo": f["lower"], "hi": f["upper"]}}
    rows = [r for r in rows if r["sku"] in det]
    so = eng.shop_orders()
    fc = ov["forecast"] or {"dates": [], "forecast": [], "lower": [], "upper": []}
    return {"file": filename, "kpis": ov["kpis"], "tomorrow": ov["tomorrow_date"], "settings": ov["settings"],
            "trend": {"d": ov["trend"]["dates"], "u": ov["trend"]["units"]},
            "fc": {"d": fc["dates"], "u": fc["forecast"], "lo": fc["lower"], "hi": fc["upper"]},
            "fast": ov["fast"][:6], "rows": rows, "orders": eng.order_list(shop)[:12], "cats": eng.category_rows(shop, days),
            "shops": eng.shops(), "shop_orders": so[:40] if isinstance(so, list) else [],
            "alerts": eng.alerts()[:6], "detail": det}


def _clean(o):
    """NaN / infinity / numpy numbers -> plain JSON values (missing numbers become null)."""
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if hasattr(o, "item") and not isinstance(o, (str, bytes)):
        try:
            o = o.item()
        except Exception:
            pass
    if isinstance(o, float) and (o != o or o in (float("inf"), float("-inf"))):
        return None
    return o


def html_for(page, data):
    blob = json.dumps(_clean(data), default=lambda o: float(o) if hasattr(o, "__float__") else str(o)).replace("</", "<\\/")
    return _HTML.read_text(encoding="utf-8").replace("__DATA__", blob).replace("__PAGE__", page)


def _is_phone():
    """True when the visitor is on a phone (looks at the browser's User-Agent). Any failure -> False (desktop layout)."""
    try:
        import streamlit as st
        ua = str(st.context.headers.get("User-Agent", "")).lower()
        return any(k in ua for k in ("android", "iphone", "ipod", "mobile"))
    except Exception:
        return False


def show(page, data, height=None):
    """Draw the page from already-built data. Returns True when shown, False when the caller should use the classic tables."""
    try:
        import streamlit.components.v1 as components
        if not data or not data["rows"]:
            return False
        if height is None:   # Overview is shorter than the other pages, so its picture is shorter too (no big empty gap before the settings tab)
            height = 660 if page == "overview" else 1030
        phone = _is_phone()
        if phone:   # phone: the picture sets its own height (no scrolling box inside the page); this is only the starting height
            height = 1800
        components.html(html_for(page, data), height=height, scrolling=False)
        return True
    except Exception:
        return False
