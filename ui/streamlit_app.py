"""Streamlit dashboard. Start with:  streamlit run ui/streamlit_app.py

Pages: Dashboard, Upload data, Forecast, Ask a question, Alerts & approvals,
Weekly summary, Export, Data refresh, Admin.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import streamlit as st

from app import alerts as alert_mod
from app.config import INCOMING_DIR, MOCK_SHAREPOINT_DIR, OUTBOX_DIR
from app.export import to_csv, to_excel
from app.forecast import MODEL_EXPLANATION, build_series, forecast_series
from app.ingestion import SCHEMAS, IngestionError, apply_mapping, clean, detect_dataset, read_file, suggest_mapping, ValidationReport
from app.kpi import inventory_status, inventory_summary, monthly_trend, revenue_by, sales_summary, daily_trend
from app.nl_query import EXAMPLES, answer_question
from app.rbac import allowed_stores
from app.refresh import refresh_folder
from app.service import get_db, get_users, load_sample_data
from app.storage import file_hash
from app.summary import weekly_summary
from app.templates import KPI_TEMPLATES

st.set_page_config(page_title="KGIT Analytics Assistant", layout="wide")


@st.cache_resource
def _db():
    return get_db()


db = _db()
USERS = get_users()

# ------------------------------------------------------------------ sidebar: user + page
st.sidebar.title("KGIT Analytics")
username = st.sidebar.selectbox("Signed in as (demo)", list(USERS),
                                format_func=lambda u: f"{USERS[u].display_name or u} ({USERS[u].role})")
user = USERS[username]
scope = allowed_stores(user)
st.sidebar.caption("Demo login only. Real deployment needs single sign-on.")
PAGES = ["Dashboard", "Upload data", "Forecast", "Ask a question", "Alerts & approvals",
         "Weekly summary", "Export", "Data refresh", "KPI templates", "Admin"]
page = st.sidebar.radio("Page", PAGES)

first, last = db.date_range(scope)
if first is None and page not in ("Upload data", "Admin", "Data refresh", "KPI templates"):
    st.info("No data loaded yet. Go to **Admin** to load the sample data, or **Upload data** to add your own files.")
    st.stop()


def store_filter(key: str):
    stores = db.stores(scope)
    options = ["All my stores"] + stores["store_id"].tolist()
    names = dict(zip(stores["store_id"], stores["store_name"]))
    choice = st.selectbox("Store", options, key=key, format_func=lambda s: names.get(s, s))
    return None if choice == "All my stores" else choice


def scoped(store):
    return [store] if store else scope


# ------------------------------------------------------------------ Dashboard
if page == "Dashboard":
    st.title("Management dashboard")
    c1, c2, c3 = st.columns(3)
    with c1:
        store = store_filter("dash_store")
    with c2:
        start = st.date_input("From", pd.Timestamp(first), min_value=pd.Timestamp(first), max_value=pd.Timestamp(last))
    with c3:
        end = st.date_input("To", pd.Timestamp(last), min_value=pd.Timestamp(first), max_value=pd.Timestamp(last))
    cats = sorted(db.products()["category"].dropna().unique())
    sel_cats = st.multiselect("Categories", cats, default=cats)

    s = db.sales(scoped(store), start, end)
    s = s[s["category"].isin(sel_cats)]
    i = db.inventory(scoped(store), None, end)
    i = i[i["category"].isin(sel_cats)]
    if s.empty:
        st.warning("No sales match these filters. Try a wider date range or more categories.")
        st.stop()
    k = sales_summary(s)
    st_df = inventory_status(db.sales(scoped(store), None, end), i, db.products())
    ik = inventory_summary(st_df, s, i)
    m = st.columns(5)
    m[0].metric("Revenue", f"₹{k['total_revenue']:,.0f}")
    m[1].metric("Units sold", f"{k['total_units']:,.0f}")
    m[2].metric("Gross margin", f"{k['gross_margin_pct']}%" if k["gross_margin_pct"] is not None else "n/a")
    m[3].metric("Out of stock items", ik["out_of_stock"])
    m[4].metric("Low stock items", ik["low_stock"])
    st.caption(f"Data period: {k['period_start']} to {k['period_end']} · {k['days']} days. "
               "Gross margin = (revenue − cost) ÷ revenue. Low stock = days of cover below supplier lead time.")

    st.subheader("Daily revenue trend")
    st.line_chart(daily_trend(s).set_index("date")["revenue"], y_label="Revenue (₹)")
    a, b = st.columns(2)
    with a:
        st.subheader("Revenue by store")
        rs = revenue_by(s, "store_name")
        st.bar_chart(rs.set_index("store_name")["revenue"], horizontal=True)
        st.dataframe(rs, hide_index=True)
    with b:
        st.subheader("Revenue by category")
        rc = revenue_by(s, "category")
        st.bar_chart(rc.set_index("category")["revenue"], horizontal=True)
        st.dataframe(rc, hide_index=True)
    st.subheader("Monthly trend")
    st.dataframe(monthly_trend(s), hide_index=True)
    st.subheader("Top 10 products")
    st.dataframe(revenue_by(s, "product_name", top=10), hide_index=True)
    st.subheader("Inventory status (latest)")
    st.caption("Status is written as text so it does not depend on colour.")
    st.dataframe(st_df, hide_index=True)

# ------------------------------------------------------------------ Upload wizard
elif page == "Upload data":
    st.title("Upload data (Excel / CSV)")
    if not user.can("upload"):
        st.error("Your role cannot upload data.")
        st.stop()
    f = st.file_uploader("Step 1 - choose a file", type=["csv", "xlsx"])
    if f is not None:
        raw = f.getvalue()
        try:
            df = read_file(raw, f.name)
        except IngestionError as e:
            st.error(str(e))
            st.stop()
        st.write(f"{len(df)} rows, {len(df.columns)} columns. Preview:")
        st.dataframe(df.head(10))
        guess = detect_dataset(df.columns)
        ds_list = list(SCHEMAS)
        dataset = st.selectbox("Step 2 - what is in this file?", ds_list,
                               index=ds_list.index(guess) if guess else 0)
        st.write("Step 3 - check the column mapping (* = required)")
        sugg = suggest_mapping(df.columns, dataset)
        mapping = {}
        cols = ["(not in file)"] + list(df.columns)
        for fld in SCHEMAS[dataset]["required"] + SCHEMAS[dataset]["optional"]:
            star = " *" if fld in SCHEMAS[dataset]["required"] else ""
            pick = st.selectbox(f"{fld}{star}", cols, index=cols.index(sugg[fld]) if fld in sugg else 0,
                                key=f"map_{fld}")
            if pick != "(not in file)":
                mapping[fld] = pick
        if st.button("Step 4 - validate"):
            try:
                mapped = apply_mapping(df, mapping, dataset)
                cleaned, rep = clean(mapped, dataset, ValidationReport(dataset=dataset, file_name=f.name, mapping=mapping))
                st.session_state["staged"] = (dataset, cleaned, rep, f.name, raw)
            except IngestionError as e:
                st.error(str(e))
        if "staged" in st.session_state and st.session_state["staged"][3] == f.name:
            dataset, cleaned, rep, name, raw = st.session_state["staged"]
            st.markdown(rep.to_markdown())
            st.download_button("Download validation report", rep.to_markdown().encode(), f"validation_{name}.md")
            if rep.rows_out and st.button(f"Step 5 - load {rep.rows_out} rows into the database"):
                if db.already_loaded(file_hash(raw), dataset):
                    st.warning("This exact file was loaded before. Loading again will overwrite the same rows (no doubling).")
                out = db.load(dataset, cleaned, source=name)
                db.log_ingest(name, file_hash(raw), dataset, out["rows"], len(rep.rejected), user.username)
                db.audit(user.username, "upload", f"{name} -> {dataset}")
                st.success(f"Loaded {out['rows']} rows.")
                for w in out["warnings"]:
                    st.warning(w)
                del st.session_state["staged"]

# ------------------------------------------------------------------ Forecast
elif page == "Forecast":
    st.title("Demand forecast")
    c1, c2, c3 = st.columns(3)
    with c1:
        store = store_filter("fc_store")
    prods = db.products()
    with c2:
        sku = st.selectbox("Product", ["All products"] + prods["sku"].tolist(),
                           format_func=lambda x: x if x == "All products" else
                           f"{x} - {prods.set_index('sku').loc[x, 'product_name']}")
    with c3:
        horizon = st.slider("Days ahead", 7, 90, 28, step=7)
    series = build_series(db.sales(scoped(store)), store, None if sku == "All products" else sku)
    if series.empty:
        st.warning("No history for this selection.")
        st.stop()
    res = forecast_series(series, horizon=horizon)
    st.markdown(f"**Model chosen:** `{res.model}` – {MODEL_EXPLANATION.get(res.model, '')}")
    hist = series.iloc[-90:].rename("actual").to_frame()
    fc = res.forecast.set_index("date")[["forecast", "lower_80", "upper_80"]]
    st.line_chart(pd.concat([hist, fc], axis=1), y_label="Units per day")
    st.metric(f"Total expected units, next {horizon} days", f"{res.forecast['forecast'].sum():,.0f}")
    st.subheader("Assumptions and warnings")
    for n in res.notes:
        st.write("• " + n)
    st.caption(f"History used: {res.data_period} ({res.history_days} days)")
    st.subheader("Backtest – how each model did on hidden past weeks")
    st.caption("WAPE = total error ÷ total actual sales (lower is better). Bias + = over-forecast.")
    st.dataframe(res.backtest, hide_index=True)
    st.download_button("Download forecast (CSV)", to_csv(res.forecast), "forecast.csv")

# ------------------------------------------------------------------ Ask
elif page == "Ask a question":
    st.title("Ask a question about your data")
    st.caption("Answers come only from fixed, read-only queries on your data. "
               "Relative dates (\"last month\") count back from the latest date in the data.")
    with st.expander("Example questions"):
        for e in EXAMPLES:
            st.write("• " + e)
    q = st.text_input("Your question", placeholder=EXAMPLES[0])
    if q:
        a = answer_question(q, db, user)
        db.audit(user.username, "ask", q[:200])
        (st.success if a.understood else st.warning)(a.text)
        if a.table is not None and not a.table.empty:
            st.dataframe(a.table, hide_index=True)
        with st.expander("How this answer was calculated (evidence)"):
            st.json(a.evidence)

# ------------------------------------------------------------------ Alerts & approvals
elif page == "Alerts & approvals":
    st.title("Exception alerts")
    store = store_filter("al_store")
    s, i = db.sales(scoped(store)), db.inventory(scoped(store))
    alerts = alert_mod.run_alerts(s, i, db.products())
    df = alert_mod.alerts_frame(alerts)
    st.write(f"{len(df)} alert(s) as of {last}")
    st.dataframe(df, hide_index=True)
    with st.expander("Evidence for each alert"):
        for a in alerts:
            st.write(f"**{a.rule}** – {a.store_name} / {a.product_name}")
            st.json(a.evidence)
    if st.button("Create digest draft for approval"):
        new_id = alert_mod.create_digest(db, alerts, user, last, f"{first} to {last}")
        st.success(f"Draft #{new_id} created. A manager must approve it before it is sent.")

    st.header("Waiting for approval")
    items = db.list_approvals()
    pending = items[items["status"] == "pending_approval"] if not items.empty else items
    if pending.empty:
        st.write("Nothing pending.")
    for row in pending.itertuples():
        with st.expander(f"#{row.id} {row.kind} – created by {row.created_by} at {row.created_at}"):
            body = st.text_area("Text (you can edit before approving)", row.body, height=250, key=f"body_{row.id}")
            if user.can("approve"):
                c1, c2 = st.columns(2)
                if c1.button("Approve", key=f"ap_{row.id}"):
                    alert_mod.approve(db, row.id, user, edited_body=body)
                    st.rerun()
                if c2.button("Reject", key=f"rj_{row.id}"):
                    alert_mod.reject(db, row.id, user)
                    st.rerun()
            else:
                st.info("Your role cannot approve.")
    approved = items[items["status"] == "approved"] if not items.empty else items
    if not approved.empty:
        st.header("Approved – ready to send")
        for row in approved.itertuples():
            if st.button(f"Send #{row.id} ({row.kind})", key=f"send_{row.id}", disabled=not user.can("approve")):
                path = alert_mod.send(db, row.id, user, OUTBOX_DIR)
                st.success(f"Written to outbox: {path.name}")
    st.header("History")
    st.dataframe(items, hide_index=True)

# ------------------------------------------------------------------ Weekly summary
elif page == "Weekly summary":
    st.title("Weekly executive summary")
    st.caption("Built only from calculated numbers. Must be reviewed and approved before sending.")
    text = weekly_summary(db.sales(scope), db.inventory(scope), db.products())
    st.text(text)
    if st.button("Submit this draft for approval"):
        new_id = db.create_approval("weekly_summary", text, user.username)
        st.success(f"Draft #{new_id} created – approve it on the Alerts & approvals page.")

# ------------------------------------------------------------------ Export
elif page == "Export":
    st.title("Export reports")
    store = store_filter("ex_store")
    s, i = db.sales(scoped(store)), db.inventory(scoped(store))
    st_df = inventory_status(s, i, db.products())
    sheets = {"Summary": pd.DataFrame([sales_summary(s)]), "By store": revenue_by(s, "store_name"),
              "By category": revenue_by(s, "category"), "By product": revenue_by(s, "product_name"),
              "Monthly": monthly_trend(s), "Inventory": st_df,
              "Alerts": alert_mod.alerts_frame(alert_mod.run_alerts(s, i, db.products()))}
    meta = {"Exported by": user.username, "Store filter": store or "all allowed", "Data period": f"{first} to {last}"}
    st.download_button("Download Excel report (all sheets)", to_excel(sheets, meta), "kpi_report.xlsx",
                       on_click=lambda: db.audit(user.username, "export", f"store={store}"))
    which = st.selectbox("Or one table as CSV", list(sheets))
    st.download_button(f"Download {which} (CSV)", to_csv(sheets[which]), f"{which.lower().replace(' ', '_')}.csv")

# ------------------------------------------------------------------ Refresh
elif page == "Data refresh":
    st.title("Data refresh")
    st.write(f"Incoming folder: `{INCOMING_DIR}`. New CSV/XLSX files there are loaded; files already loaded are skipped.")
    if not user.can("refresh"):
        st.error("Your role cannot run a refresh.")
        st.stop()
    use_sp = st.checkbox("Also sync the mock SharePoint list 'SalesList'")
    if st.button("Refresh now"):
        INCOMING_DIR.mkdir(parents=True, exist_ok=True)
        sp = None
        if use_sp:
            from app.sharepoint import MockSharePointAdapter
            sp = (MockSharePointAdapter(MOCK_SHAREPOINT_DIR), [("SalesList", "sales")])
        res = refresh_folder(db, INCOMING_DIR, user.username, sharepoint=sp)
        st.write(res if res else "No files found.")
    st.subheader("Load history")
    st.dataframe(db.query("SELECT * FROM ingest_log ORDER BY id DESC"), hide_index=True)

# ------------------------------------------------------------------ Templates
elif page == "KPI templates":
    st.title("Industry KPI templates")
    for key, t in KPI_TEMPLATES.items():
        st.subheader(t["label"])
        st.caption("Data needed: " + ", ".join(t["data_needed"]))
        st.dataframe(pd.DataFrame(t["kpis"]), hide_index=True)

# ------------------------------------------------------------------ Admin
elif page == "Admin":
    st.title("Admin")
    if not user.can("manage"):
        st.error("Admin only.")
        st.stop()
    if st.button("Load synthetic sample data"):
        st.write(load_sample_data(db, user=user.username))
        st.rerun()
    if st.button("Back up database now"):
        from datetime import datetime
        from app.config import DATA_DIR
        path = db.backup(DATA_DIR / "backups" / f"analytics_{datetime.now():%Y%m%d_%H%M%S}.db")
        st.success(f"Backup written: {path}")
    st.subheader("Audit log (latest 200)")
    st.dataframe(db.query("SELECT * FROM audit_log ORDER BY id DESC LIMIT 200"), hide_index=True)
