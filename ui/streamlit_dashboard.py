"""Streamlit dashboard for ANY company's sales / stock file (Fresh Retail theme).

    streamlit run ui/streamlit_dashboard.py

Same logic as the stdlib web app (app/webapp.py): app/workspace.py (one active dataset),
app/analytics.py (fast sellers, order suggestion, product detail), app/assistant.py (chat).
Dashboard and chat use ONLY the uploaded file.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import io
import datetime as _dt
import html as _html
import json

import altair as alt
import pandas as pd
import streamlit as st

from app import assistant
from app.analytics import Engine
from app.ingestion import ALL_KINDS, IngestionError, analyze, read_file
from app.workspace import Workspace
from ui import design_view
from ui.intro import INTRO_HTML
from ui.landing import LANDING_HTML, DEMO_HTML, DEMO_HEIGHT, SIDEBAR_BANNER, LANDING_THEME, SIDEBAR_BANNER_SAGE

st.set_page_config(page_title="StockSense", layout="wide")
st.markdown(f"<style>{(Path(__file__).parent / 'theme.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)
if not st.session_state.get("intro_done"):
    st.session_state["intro_done"] = True
    st.markdown(INTRO_HTML, unsafe_allow_html=True)

KIND = {"sales": "Sales file", "inventory": "Stock file", "combined": "Sales + stock in one file",
        "products": "Product list", "stores": "Shop list"}
LABEL = {"date": "Date", "store_id": "Shop / branch", "store_name": "Shop name", "sku": "Product code",
         "product_name": "Product name", "units_sold": "Quantity sold", "unit_price": "Price per unit",
         "revenue": "Amount / revenue", "stock_on_hand": "Stock in hand", "category": "Category",
         "unit_cost": "Cost price", "lead_time_days": "Delivery days", "reorder_point": "Reorder level", "city": "City"}


@st.cache_resource
def _ws() -> Workspace:
    return Workspace()


ws = _ws()
money = lambda n: "—" if n is None else f"₹{n:,.0f}"
def money_short(n):
    """Indian style short form for KPI cards: 529630 -> ₹5.30 L (full value is in the tooltip)."""
    if n is None:
        return "—"
    if abs(n) >= 1e7:
        return f"₹{n / 1e7:.2f} Cr"
    if abs(n) >= 1e5:
        return f"₹{n / 1e5:.2f} L"
    return f"₹{n:,.0f}"


num = lambda n: "—" if n is None else f"{n:,.0f}"


def download_buttons(df: pd.DataFrame, name: str, key: str):
    """CSV and Excel download for any table."""
    a, b, _ = st.columns([1, 1, 4])
    a.download_button("Download CSV", df.to_csv(index=False).encode("utf-8-sig"), f"{name}.csv", "text/csv", key=f"{key}_csv")
    buf = io.BytesIO()
    df.to_excel(buf, index=False, sheet_name=name[:30])
    b.download_button("Download Excel", buf.getvalue(), f"{name}.xlsx",
                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key=f"{key}_xlsx")


STATUS_NOTE = {"Order now": "stock ends before new stock can arrive", "Order soon": "stock ends within the safety days",
               "Overstock": "more stock than needed: do not order, consider a discount", "OK": "enough stock"}


def show_chart(c):
    """width='stretch' on new Streamlit, use_container_width on older ones."""
    try:
        st.altair_chart(c, width="stretch")
    except TypeError:
        st.altair_chart(c, use_container_width=True)


def line_chart(hist_dates, hist_vals, fc=None):
    h = pd.DataFrame({"date": pd.to_datetime(hist_dates), "units": hist_vals, "series": "Actual"})
    base = alt.Chart(h).mark_line(color="#14110f", strokeWidth=2.5).encode(x="date:T", y=alt.Y("units:Q", title="Units per day"))
    if not fc:
        return base
    f = pd.DataFrame({"date": pd.to_datetime(fc["dates"]), "units": fc["vals"], "lo": fc["lo"], "hi": fc["hi"]})
    band = alt.Chart(f).mark_area(color="#d4f55a", opacity=.6).encode(x="date:T", y="lo:Q", y2="hi:Q")
    line = alt.Chart(f).mark_line(color="#ff6b4a", strokeWidth=2.5, strokeDash=[6, 4]).encode(x="date:T", y="units:Q")
    return base + band + line


_PILL = {"Out of stock": ("#ffd0c7", "#8a1d0b"), "Order now": ("#ffc29a", "#6b2d00"), "Order soon": ("#ffe9a8", "#6b5200"),
         "Overstock": ("#d2c4ff", "#3b2a8a"), "OK": ("#c9f5df", "#0b5a3a"),
         "high": ("#ffd0c7", "#8a1d0b"), "medium": ("#ffe9a8", "#6b5200"), "low": ("#aadcff", "#0b3a5c")}


def tint(df):
    """Colour the Status / Severity column like the design. Falls back to the plain table if styling is unavailable."""
    try:
        cols = [c for c in df.columns if str(c).lower() in ("status", "severity")]
        if not cols:
            return df
        fn = lambda v: f"background-color:{_PILL[v][0]};color:{_PILL[v][1]};font-weight:700" if v in _PILL else ""
        return df.style.map(fn, subset=cols)
    except Exception:
        return df


# ------------------------------------------------------------------ sidebar
s = ws.summary()
with st.sidebar:
    st.markdown('<div class="ss-banner" style="background-image:url(' + SIDEBAR_BANNER_SAGE + ')"><div class="ss-bshade"></div>'
                '<div class="ss-bbrand"><div class="lg"><svg viewBox="40 30 220 240"><g stroke="#14110f" stroke-width="12" stroke-linejoin="round"><polygon points="50,95 150,150 150,260 50,205" fill="#7fe3b4"/><polygon points="150,150 250,95 250,205 150,260" fill="#fffdf8"/><polygon points="150,40 250,95 150,150 50,95" fill="#fff"/></g><g fill="#14110f" transform="matrix(1,-0.55,0,1,150,150)"><rect x="14" y="70" width="17" height="30"/><rect x="40" y="48" width="17" height="52"/><rect x="66" y="22" width="17" height="78"/></g></svg></div><div><b>StockSense</b><small>Sales &amp; Stock Assistant</small></div></div></div>', unsafe_allow_html=True)
    st.markdown('<div class="ss-lb">Your file</div>', unsafe_allow_html=True)
    if s["has_data"]:
        _names = _html.escape(" + ".join(dict.fromkeys(f["file"] for f in s["files"])))
        st.markdown(
            f'<div class="ss-file"><div class="ss-top"><div class="ss-xls">XLS</div><b>{_names}</b></div>'
            f'<div class="ss-note">{s["products"]} products · {s["shops"]} shop(s)<br>{s["date_from"]} → {s["date_to"]}</div>'
            f'<div class="ss-ok"><i></i>Data ready</div></div>', unsafe_allow_html=True)
    else:
        st.markdown('<div class="ss-file ss-none"><div class="ss-xls"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#14110f" '
                    'stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V5M7 9l5-5 5 5M5 19h14"/></svg></div>'
                    '<div><b>No file loaded</b><small>Upload one to begin</small></div></div>', unsafe_allow_html=True)
    st.markdown('<div class="ss-lb">Options</div>', unsafe_allow_html=True)
    try:
        _c1, _c2 = st.columns([5, 1], vertical_alignment="center")
    except TypeError:
        _c1, _c2 = st.columns([5, 1])
    _c1.markdown('<div class="ss-ctext">Classic table view</div>', unsafe_allow_html=True)
    if design_view._is_phone():   # phone: the sidebar is closed, so the switch lives on the page itself (just under the tabs)
        classic = bool(st.session_state.get("classic_toggle", False))
    else:
        classic = _c2.toggle("Classic table view", value=False, label_visibility="collapsed", key="classic_toggle")
    st.markdown('<div class="ss-row">Multiple files<span class="ss-soon">Soon</span></div>', unsafe_allow_html=True)
    if s["has_data"]:
        try:
            _zone = st.container(key="rm_zone")   # sits at the bottom of the sidebar (see theme.css)
        except TypeError:                          # older Streamlit without key=
            _zone = st.container()
        with _zone:
            if not st.session_state.get("confirm_remove"):
                if st.button("🗑 Remove this file", key="remove_btn"):
                    st.session_state["confirm_remove"] = True
                    st.rerun()
            else:
                st.warning("Remove the loaded file and all its data?")
                r1, r2 = st.columns(2)
                if r1.button("Yes, remove", type="primary"):
                    ws.reset()
                    st.cache_data.clear()
                    for k in list(st.session_state.keys()):
                        if k in ("chat", "confirm_remove", "load_msgs", "nav") or str(k).startswith(("map_", "up_")):
                            st.session_state.pop(k, None)
                    st.session_state["up_n"] = st.session_state.get("up_n", 0) + 1   # fresh uploader, forgets the old file
                    st.rerun()
                if r2.button("Cancel"):
                    st.session_state["confirm_remove"] = False
                    st.rerun()


# top navigation (same pages, same names)
if s["has_data"]:
    _NAV = ["Overview", "Products", "Orders", "Alerts", "Ask the assistant", "Upload new file"]
    if design_view._is_phone() and hasattr(st, "pills"):   # phone: tappable chips (no radio dots, wraps nicely)
        page = st.pills("Go to", _NAV, selection_mode="single", default="Overview", label_visibility="collapsed", key="nav") \
            or st.session_state.get("nav_last", "Overview")
    else:
        page = st.radio("Go to", _NAV, horizontal=True, label_visibility="collapsed", key="nav")
    st.session_state["nav_last"] = page
    if design_view._is_phone():
        st.toggle("Classic table view (plain tables)", key="classic_toggle")
else:
    page = "Upload new file"   # no file yet: show only the welcome screen, tabs appear after the upload


def report_messages(r):
    """Turn a load result into (kind, text) lines for st.success / st.caption."""
    out = []
    for rep in r["reports"]:
        out.append(("success", f"{KIND.get(rep['dataset'])}: {rep['rows_out']:,} rows loaded of {rep['rows_in']:,}. "
                               f"Duplicates removed: {rep['duplicates_removed']}. Problem rows skipped: {rep['rejected_count']}."))
        for w in rep["warnings"] + rep.get("load_warnings", []):
            out.append(("caption", "• " + w))
    return out


def load_all_sheets(raw_bytes, name, sheets):
    """Load every sheet of a workbook. Sales (or sales+stock) first, because loading sales starts a fresh dataset."""
    order = {"combined": 0, "sales": 1, "inventory": 2, "products": 3, "stores": 4}
    found = []
    for sh in sheets:
        try:
            kind = ws.preview(raw_bytes, name, sh)["dataset"]
        except Exception:
            kind = None
        found.append((order.get(kind, 9), sh, kind))
    msgs = []
    for _, sh, kind in sorted(found):
        if kind is None:
            msgs.append(("caption", f"• Sheet '{sh}' skipped: could not recognise its columns."))
            continue
        try:
            msgs.append(("caption", f"Sheet '{sh}':"))
            msgs += report_messages(ws.load(raw_bytes, name, kind, None, sh))
        except Exception as e:
            msgs.append(("warning", f"Sheet '{sh}' could not be loaded: {e}"))
    return msgs


@st.cache_data(show_spinner=False, max_entries=8)
def _preview(raw, name, sheet, kind):
    return ws.preview(raw, name, sheet, kind)


def finish(msgs):
    """Remember the messages, refresh the saved dashboard data and reload the page so the sidebar shows the new file."""
    st.session_state["load_msgs"] = msgs
    st.session_state.pop("chat", None)
    st.cache_data.clear()
    st.rerun()

# ------------------------------------------------------------------ upload
if page == "Upload new file" or not s["has_data"]:
    if s["has_data"]:
        st.title("Upload a new file")
        st.write("Excel (.xlsx) or CSV from any company. The new file replaces the one you have now.")
    else:
        st.markdown(LANDING_THEME, unsafe_allow_html=True)   # one colour theme for the welcome screen only
        st.markdown(LANDING_HTML, unsafe_allow_html=True)
    _msgs = st.session_state.pop("load_msgs", [])
    for _k, _t in _msgs:
        getattr(st, _k)(_t)
    if _msgs:
        if ws.summary()["has_data"] and ws.summary()["sales_rows"]:
            st.info("Done. Click **Overview** at the top to see your dashboard.")
        else:
            st.warning("No sales rows were loaded yet, so there is nothing to show. Upload the Sales sheet / file as well (or pick 'All sheets together').")
    if s["has_data"]:
        up = st.file_uploader("Drop your Excel or CSV file here", type=["csv", "xlsx", "xlsm"], key=f"up_file_{st.session_state.get('up_n', 0)}")
    else:
        # uploader and sample button share one row so the whole welcome page fits on one screen
        try:
            _c1, _c2 = st.columns([5, 1.4], vertical_alignment="center")
        except TypeError:
            _c1, _c2 = st.columns([5, 1.4])
        with _c1:
            up = st.file_uploader("Drop your Excel or CSV file here", type=["csv", "xlsx", "xlsm"], label_visibility="collapsed",
                                 key=f"up_file_{st.session_state.get('up_n', 0)}")
        with _c2:
            if st.button("Try with sample data", use_container_width=True):
                ws.load_sample()
                st.rerun()
    if up is None and not s["has_data"]:
        import streamlit.components.v1 as _components
        if design_view._is_phone():   # phone: the bazaar video as a wide strip under the upload box; the page scrolls normally
            _ph = ("html,body{height:auto !important;overflow:hidden !important}.card{width:auto !important;height:auto !important;"
                   "aspect-ratio:1260/330;margin:4px 0 !important;border-radius:20px !important}"
                   ".bz{position:static !important;display:block;width:100% !important;height:100% !important;object-fit:contain !important}")
            _components.html(DEMO_HTML.replace("</style>", _ph + "</style>", 1), height=112)   # whole picture, same as the website, no zoom
        else:
            # welcome screen must fit one screen: the picture shrinks with the window height, no page scrollbar
            st.markdown("<style>[data-testid=stMain] iframe{height:clamp(190px,calc(100vh - 430px),330px) !important}"
                        "[data-testid=stMain] .block-container{padding-bottom:0 !important}"
                        "[data-testid=stMain],[data-testid=stAppViewContainer]{overflow-y:hidden !important}</style>", unsafe_allow_html=True)
            _components.html(DEMO_HTML, height=DEMO_HEIGHT)
    if up is not None:
        raw_bytes = up.getvalue()
        try:
            sheet = None
            all_sheets = False
            p = _preview(raw_bytes, up.name, None, None)
            if len(p["sheets"]) > 1:
                ALL = "All sheets together (recommended)"
                chosen = st.selectbox("Sheet", [ALL] + p["sheets"])
                all_sheets = chosen == ALL
                if not all_sheets:
                    sheet = chosen
                    p = _preview(raw_bytes, up.name, sheet, None)
            if all_sheets:
                st.caption(f"This workbook has {len(p['sheets'])} sheets: " + ", ".join(p["sheets"]) +
                           ". All of them are loaded in one go (sales first, then stock, products and shops).")
                if st.button("Load all sheets & show dashboard", type="primary", use_container_width=True):
                    with st.spinner("Loading your file… this takes a few seconds"):
                        _m = load_all_sheets(raw_bytes, up.name, p["sheets"])
                    finish(_m)
            else:
                _k0 = ALL_KINDS.index(p["dataset"]) if p["dataset"] in ALL_KINDS else 1
                _need = bool(_preview(raw_bytes, up.name, sheet, ALL_KINDS[_k0])["missing"])
                _go = st.container()   # the Load button is shown on top; the column matches stay tucked away unless something is missing
                with st.expander("Check or change how your columns are matched", expanded=_need):
                    kind = st.selectbox("This file is a", ALL_KINDS, index=_k0, format_func=lambda k: KIND[k])
                    p = _preview(raw_bytes, up.name, sheet, kind)
                    if p["missing"]:
                        st.warning("Still needed from your file: " + ", ".join(p["missing"]))
                    mapping = {}
                    opts = ["— not in my file —"] + p["columns"]
                    for f in p["fields_by_kind"][kind]:
                        cur = p["mapping"].get(f)
                        choice = st.selectbox(LABEL.get(f, f), opts, index=opts.index(cur) if cur in opts else 0, key=f"map_{f}")
                        if choice != opts[0]:
                            mapping[f] = choice
                    st.dataframe(pd.DataFrame(p["sample"]), hide_index=True)
                with _go:
                    st.caption(f"{p['rows']:,} rows found" + (f" (column names on row {p['header_row']})" if (p['header_row'] or 1) > 1 else "")
                               + ("" if p["missing"] else " · all important columns matched"))
                    if st.button("Load & show dashboard", type="primary", use_container_width=True):
                        with st.spinner("Loading your file… this takes a few seconds"):
                            _m = report_messages(ws.load(raw_bytes, up.name, kind, mapping, sheet))
                        finish(_m)
        except IngestionError as e:
            st.error(str(e))
        except Exception as e:  # database / unexpected problem: show it plainly instead of a crash page
            st.error(f"Could not load this file: {type(e).__name__}: {e}. Please send this message and the file to your mentor/developer.")
    st.stop()

# ------------------------------------------------------------------ data pages
eng = Engine(ws.db, ws.settings)
shops = eng.shops()
c1, c2 = st.columns(2)
shop = None
days = 30
if page in ("Overview", "Products"):
    if len(shops) > 1:
        names = {x["name"]: x["id"] for x in shops}
        shop = names.get(c1.selectbox("Shop", ["All shops"] + list(names)))
    days = c2.selectbox("Period", [7, 30, 90], index=1, format_func=lambda d: f"Last {d} days")


def product_panel(sku):
    p = eng.product_detail(sku, shop, days)
    o, f = p["order"], p["forecast"]
    st.subheader(p["name"])
    st.caption(f"{p['category'] or ''} · code {p['sku']}" + (f" · price ≈ {money(p['price'])}" if p["price"] else ""))
    a, b, c = st.columns(3)
    a.metric("Sold (whole file)", f"{num(p['sold_total']['units'])} units", p["sold_total"]["revenue"] and money(p["sold_total"]["revenue"]), delta_color="off")
    b.metric(f"Last {p['sold_recent']['days']} days", f"{num(p['sold_recent']['units'])} units",
             p["sold_recent"]["revenue"] and money(p["sold_recent"]["revenue"]), delta_color="off")
    c.metric("Stock now", num(o["stock"]), o["cover_days"] and f"≈ {o['cover_days']} days of sales", delta_color="off")
    d, e, g = st.columns(3)
    d.metric("Forecast next 7 days", f"{num(f['next7'])} units", f["revenue_next7"] and f"≈ {money(f['revenue_next7'])}", delta_color="off")
    e.metric("Expected tomorrow", f"{o['tomorrow']:.0f} units")
    g.metric("Suggested order", num(o["order"]), o["status"], delta_color="off")
    show_chart(line_chart(p["history"]["dates"], p["history"]["units"],
                               {"dates": f["dates"], "vals": f["units"], "lo": f["lower"], "hi": f["upper"]}))
    if len(p["by_shop"]) > 1:
        st.dataframe(pd.DataFrame(p["by_shop"]).rename(columns={"shop": "Shop", "units": "Units", "revenue": "Revenue", "stock": "Stock"}),
                     hide_index=True)
    st.caption(f"How this forecast was made: {p['model_explanation'] or p['model']}"
               + (f" Back-test accuracy ≈ {p['accuracy_pct']:.0f}%." if p["accuracy_pct"] is not None else ""))
    for n in p["notes"]:
        st.caption("• " + n)


def settings_box():
    with st.expander("Change delivery time / safety days / overstock limit"):
        lt = st.number_input("Supplier delivery time (days)", 1, 60, eng.lead)
        sf = st.number_input("Safety days", 0, 30, eng.safety)
        ov = st.number_input("Overstock limit (days of stock)", 7, 365, eng.overstock)
        if st.button("Save"):
            ws.set_settings(lt, sf, ov)
            st.rerun()


def _sig():
    """Changes whenever the loaded data or settings change, so the saved dashboard data is reused only while it is still correct."""
    return json.dumps([s["files"], s["products"], s["sales_rows"], s["stock_rows"], s["date_to"], ws.settings], sort_keys=True, default=str)


@st.cache_data(show_spinner="Preparing your dashboard (only the first time)…", max_entries=12)
def _design_data(sig, shop, days, fname, _eng):
    return design_view.build_data(_eng, shop, days, fname)


# designed pages (the video look); falls back to the classic tables if the file lacks the needed columns
design_ok = False
if not classic and page in ("Overview", "Products", "Orders", "Alerts"):
    try:
        if page == "Overview":   # the picture is exactly as tall as its content, so the settings tab sits right under the tiles
            st.markdown("<style>@media (min-width:761px){"
                        "[data-testid=stMain] iframe{aspect-ratio:1560/1016 !important;height:auto !important;min-height:0 !important;max-height:1030px !important;width:100% !important}"
                        "[data-testid=stMain] :is([data-testid=stElementContainer],[data-testid=element-container],[data-testid=stIFrame],[data-testid=stCustomComponentV1]):has(> iframe),"
                        "[data-testid=stMain] :is([data-testid=stElementContainer],[data-testid=element-container]):has(iframe){height:auto !important;min-height:0 !important}"
                        "}</style>", unsafe_allow_html=True)
        design_ok = design_view.show(page.lower(), _design_data(_sig(), shop, days, s["files"][0]["file"] if s["files"] else "your file", eng))
    except Exception:
        design_ok = False
if design_ok and page == "Overview":
    settings_box()
    st.stop()
if design_ok and page in ("Products", "Alerts"):
    st.stop()


if page == "Overview":
    st.title("Overview")
    o = eng.overview(shop, days)
    if not o["fast"]:
        st.info("No sales found for this selection. Choose another shop / period, or upload your file again.")
        st.stop()
    k = o["kpis"]
    if k["to_order"]:
        st.markdown(f'<div class="hero"><h2>Hello 👋 <b>{k["to_order"]} products</b> need ordering from tomorrow</h2>'
                    f'<p>Delivery takes {eng.lead} days, so the plan covers delivery + safety days of forecast demand. Open <b>Orders</b> for the full list.</p></div>',
                    unsafe_allow_html=True)
    cols = st.columns([1.3, 1, 1, 1, 1, 1, 1])
    cols[0].metric(f"Revenue ({days}d)", money_short(k["revenue"]), help=money(k["revenue"]))
    cols[1].metric(f"Units ({days}d)", num(k["units"]))
    cols[2].metric("Products sold", num(k["products"]))
    cols[3].metric("Stock in hand", num(k["stock_units"]))
    cols[4].metric("Products to order", num(k["to_order"]))
    cols[5].metric("Out of stock", num(k["out_of_stock"]))
    cols[6].metric("Overstock", num(k["overstock"]), help=f"More than {eng.overstock} days of stock")
    if k["stock_units"] is None:
        st.info("Your file has no stock numbers, so 'what to order' is off. Upload a stock file to turn it on.")
    left, right = st.columns([3, 2])
    with left:
        st.subheader("Sales & forecast")
        fc = o["forecast"]
        show_chart(line_chart(o["trend"]["dates"], o["trend"]["units"],
                              fc and {"dates": fc["dates"], "vals": fc["forecast"], "lo": fc["lower"], "hi": fc["upper"]}))
        st.caption("Coral dashed = forecast for the next 14 days, lime band = likely range (80%).")
    with right:
        st.subheader("Fast-selling products")
        fast = pd.DataFrame(o["fast"][:6])[["name", "units"] + (["revenue"] if k["revenue"] is not None else [])]
        st.dataframe(fast.rename(columns={"name": "Product", "units": "Units", "revenue": "Revenue"}), hide_index=True)
    if o["orders"]:
        st.subheader(f"What to order — from {o['tomorrow_date']} onwards")
        st.caption(f"Order = expected sales for {eng.lead + eng.safety} days ({eng.lead} delivery + {eng.safety} safety) minus stock in hand.")
        t = pd.DataFrame(o["orders"])[["name", "stock", "tomorrow", "next7", "order", "status"]]
        st.dataframe(tint(t.rename(columns={"name": "Product", "stock": "Stock now", "tomorrow": "Expected tomorrow",
                                       "next7": "Next 7 days", "order": "Order quantity", "status": "Status"})), hide_index=True)
    cats = eng.category_rows(shop, days)
    if cats:
        st.subheader("Sales by category")
        cdf = pd.DataFrame(cats)
        metric = "revenue" if k["revenue"] is not None else "units"
        ch = alt.Chart(cdf).mark_bar(color="#14110f", cornerRadiusEnd=4).encode(
            y=alt.Y("category:N", sort="-x", title=None), x=alt.X(f"{metric}:Q", title=metric.capitalize()),
            tooltip=["category", "products", "units"] + (["revenue"] if metric == "revenue" else []) + ["share_pct"])
        show_chart(ch)
        st.dataframe(cdf.rename(columns={"category": "Category", "products": "Products", "units": "Units", "revenue": "Revenue",
                                         "share_pct": "Share %"}).dropna(axis=1, how="all"), hide_index=True)
    st.caption("Full order list with download: open the **Orders** page. Stock and sales problems: **Alerts** page.")
    settings_box()
    st.caption("To see one product's sales, revenue and forecast, open the Products page and click the product.")

elif page == "Products":
    st.title("Products")
    rows = pd.DataFrame(eng.product_rows(shop, days))
    if rows.empty:
        st.info("No products found for this selection. Choose another shop / period, or upload your file again.")
        st.stop()
    q = st.text_input("Search product")
    if q:
        rows = rows[rows["name"].str.contains(q, case=False) | rows["sku"].astype(str).str.contains(q, case=False)]
    show = rows[["name", "category", "units", "revenue", "per_day", "stock", "next7", "order", "status"]].dropna(axis=1, how="all")
    st.caption("Click a row to see how much it sold, its revenue and its forecast.")
    ev = st.dataframe(tint(show), hide_index=True, on_select="rerun", selection_mode="single-row")
    sel = ev.selection.rows if ev is not None else []
    if sel:
        st.divider()
        product_panel(rows.iloc[sel[0]]["sku"])

elif page == "Orders":
    if design_ok and design_view._is_phone():   # phone: the designed page already shows the list; keep only the download buttons
        _rows = eng.order_list() if eng.has_stock else []
        if _rows:
            _df = pd.DataFrame(_rows)
            _df["Why"] = _df["status"].map(STATUS_NOTE)
            _out = _df[["name", "category", "stock", "per_day", "cover_days", "tomorrow", "next7", "order", "status", "Why"]].rename(columns={
                "name": "Product", "category": "Category", "stock": "Stock now", "per_day": "Sells per day", "cover_days": "Days of stock",
                "tomorrow": "Expected tomorrow", "next7": "Next 7 days", "order": "Order quantity", "status": "Status"}).dropna(axis=1, how="all")
            _out["Expected tomorrow"] = _out["Expected tomorrow"].round(0).astype(int)
            download_buttons(_out, "order_list_all_shops", "ord_all")
        st.stop()
    if design_ok:
        st.subheader("Full order list and download")
    else:
        st.title("Orders")
    if not eng.has_stock:
        st.info("Your file has no stock numbers, so I can't suggest orders. Upload a stock file too.")
        st.stop()
    st.caption(f"Order = forecast demand for {eng.lead + eng.safety} days ({eng.lead} delivery + {eng.safety} safety) minus stock now. "
               f"Planning from the day after {eng.last_date.date()}.")
    tab1, tab2 = st.tabs(["All shops together", "Shop by shop"])
    with tab1:
        rows = eng.order_list()
        if not rows:
            st.success("Nothing to order: stock covers expected demand for every product.")
        else:
            df = pd.DataFrame(rows)
            df["Why"] = df["status"].map(STATUS_NOTE)
            out = df[["name", "category", "stock", "per_day", "cover_days", "tomorrow", "next7", "order", "status", "Why"]].rename(columns={
                "name": "Product", "category": "Category", "stock": "Stock now", "per_day": "Sells per day", "cover_days": "Days of stock",
                "tomorrow": "Expected tomorrow", "next7": "Next 7 days", "order": "Order quantity", "status": "Status"}).dropna(axis=1, how="all")
            out["Expected tomorrow"] = out["Expected tomorrow"].round(0).astype(int)
            st.write(f"**{len(out)} products need an order.**")
            st.dataframe(tint(out), hide_index=True)
            download_buttons(out, "order_list_all_shops", "ord_all")
    with tab2:
        if len(shops) < 2:
            st.info("Your file has only one shop, so this is the same as the first tab.")
        else:
            key = ("shop_orders", ws.summary()["sales_rows"], eng.lead, eng.safety, tuple(f["file"] for f in s["files"]))
            if st.session_state.get("shop_orders_key") != key:
                with st.spinner("Calculating a forecast for every shop and product…"):
                    st.session_state["shop_orders"] = eng.shop_orders()
                    st.session_state["shop_orders_key"] = key
            so = pd.DataFrame(st.session_state["shop_orders"])
            if so.empty:
                st.success("Nothing to order in any shop.")
            else:
                pick = st.selectbox("Shop", ["All shops"] + [x["name"] for x in shops])
                if pick != "All shops":
                    so = so[so["shop"] == pick]
                out = so[["shop", "name", "stock", "per_day", "cover_days", "tomorrow", "next7", "order", "status"]].rename(columns={
                    "shop": "Shop", "name": "Product", "stock": "Stock now", "per_day": "Sells per day", "cover_days": "Days of stock",
                    "tomorrow": "Expected tomorrow", "next7": "Next 7 days", "order": "Order quantity", "status": "Status"})
                out["Expected tomorrow"] = out["Expected tomorrow"].round(0).astype(int)
                st.write(f"**{len(out)} shop-product lines need an order.**")
                st.dataframe(tint(out), hide_index=True)
                download_buttons(out, "order_list_by_shop", "ord_shop")
                st.caption("Each shop is forecast on its own sales, so the shop totals can differ a little from the combined list.")

elif page == "Alerts":
    st.title("Alerts")
    al = pd.DataFrame(eng.alerts())
    if al.empty:
        st.success("No alerts: stock and sales look normal.")
        st.stop()
    names = {"LOW_STOCK": "Low stock", "OUT_OF_STOCK": "Out of stock", "OVERSTOCK": "Overstock",
             "SALES_DROP": "Sales drop", "SALES_SPIKE": "Sales spike"}
    al["type"] = al["type"].map(names).fillna(al["type"])
    cA, cB, cC = st.columns(3)
    cA.metric("High", int((al.severity == "high").sum()), help="Stock will end before new stock arrives, or already out")
    cB.metric("Medium", int((al.severity == "medium").sum()), help="Sales dropped 40% or more")
    cC.metric("Low", int((al.severity == "low").sum()), help="Overstock or unusual spike")
    f1, f2 = st.columns(2)
    sev = f1.selectbox("Severity", ["All", "high", "medium", "low"])
    typ = f2.selectbox("Type", ["All"] + sorted(al["type"].unique()))
    view = al
    if sev != "All":
        view = view[view.severity == sev]
    if typ != "All":
        view = view[view.type == typ]
    out = view.rename(columns={"severity": "Severity", "type": "Type", "shop": "Shop", "product": "Product", "message": "What is happening"})
    st.write(f"**{len(out)} alerts**")
    st.dataframe(tint(out), hide_index=True)
    download_buttons(out, "alerts", "alerts")
    st.caption(f"Rules: low stock = days of stock left is below delivery time ({eng.lead} days); overstock = more than {eng.overstock} days; "
               "sales drop = last 7 days at least 40% below the 28 days before; spike = last day far above normal.")

else:  # Ask the assistant
    st.title("Ask the assistant")
    st.caption("I answer only from your uploaded file: " + " + ".join(f["file"] for f in s["files"]))
    with st.expander("What can I ask?"):
        st.text(assistant.HELP_TEXT)
    chat = st.session_state.setdefault("chat", [{"r": "assistant", "t": "Ask me about the products in your file: sold, revenue, stock, forecast, what to order."}])
    for m in chat:
        with st.chat_message(m["r"]):
            if m.get("title"):
                st.markdown(f"**{m['title']}**")
            if m.get("table"):
                st.dataframe(pd.DataFrame(m["table"]), hide_index=True)   # table first ...
            if m["t"]:
                st.write(m["t"])                                          # ... reason below it
    q = st.chat_input("e.g. How much stock of <product>?  Forecast for <product>  What should I order tomorrow?")
    if q:
        chat.append({"r": "user", "t": q})
        a = assistant.answer(q, ws)
        chat.append({"r": "assistant", "t": a["text"], "title": a.get("title"), "table": a.get("table")})
        st.rerun()
