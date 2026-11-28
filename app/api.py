"""REST API (FastAPI). Start with:  uvicorn app.api:app --reload
Open http://127.0.0.1:8000/docs for the interactive API page.

Demo authentication: send the header  X-User: <username>  (users come from
config/users.example.json). This is NOT real security - replace with SSO
(Microsoft Entra ID) before any client use. See docs/security.md.
"""
from __future__ import annotations

import pandas as pd
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app import alerts as alert_mod
from app.config import OUTBOX_DIR, FORECAST_HORIZON_DAYS
from app.export import to_excel
from app.forecast import build_series, forecast_series
from app.ingestion import IngestionError, ingest
from app.kpi import inventory_status, inventory_summary, monthly_trend, revenue_by, sales_summary
from app.nl_query import answer_question
from app.rbac import AccessDenied, User, allowed_stores, check_store_access, require
from app.service import get_db, get_users
from app.storage import file_hash
from app.summary import weekly_summary

app = FastAPI(title="KGIT Business Analytics Assistant", version="1.0.0")
db = get_db()
USERS = get_users()


def current_user(x_user: str = Header(..., description="Demo username, e.g. ops_manager")) -> User:
    if x_user not in USERS:
        raise HTTPException(401, "Unknown user")
    return USERS[x_user]


@app.exception_handler(AccessDenied)
async def _denied(request, exc):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=403, content={"detail": str(exc)})


def _scope(user: User, store_id: str | None):
    if store_id:
        check_store_access(user, store_id)
        return [store_id]
    return allowed_stores(user)


@app.get("/health")
def health():
    first, last = db.date_range()
    return {"status": "ok", "data_from": first, "data_to": last}


@app.post("/upload")
async def upload(file: UploadFile = File(...), dataset: str | None = Form(None), user: User = Depends(current_user)):
    require(user, "upload")
    raw = await file.read()
    try:
        df, report = ingest(raw, file_name=file.filename, dataset=dataset)
    except IngestionError as e:
        raise HTTPException(400, str(e))
    if report.rows_out == 0:
        return {"loaded": 0, "report": report.to_dict()}
    out = db.load(report.dataset, df, source=file.filename)
    db.log_ingest(file.filename, file_hash(raw), report.dataset, out["rows"], len(report.rejected), user.username)
    db.audit(user.username, "upload", f"{file.filename} -> {report.dataset} ({out['rows']} rows)")
    return {"loaded": out["rows"], "warnings": out["warnings"], "report": report.to_dict()}


@app.get("/kpis")
def kpis(store_id: str | None = None, start: str | None = None, end: str | None = None,
         user: User = Depends(current_user)):
    scope = _scope(user, store_id)
    s, i = db.sales(scope, start, end), db.inventory(scope, start, end)
    st = inventory_status(s, i, db.products())
    return {"sales": sales_summary(s), "inventory": inventory_summary(st, s, i),
            "by_store": revenue_by(s, "store_name").to_dict("records"),
            "by_category": revenue_by(s, "category").to_dict("records"),
            "monthly": monthly_trend(s).to_dict("records"),
            "inventory_status": st.to_dict("records")}


@app.get("/alerts")
def get_alerts(store_id: str | None = None, user: User = Depends(current_user)):
    scope = _scope(user, store_id)
    return [a.to_dict() for a in alert_mod.run_alerts(db.sales(scope), db.inventory(scope), db.products())]


@app.get("/forecast")
def forecast(sku: str | None = None, store_id: str | None = None, horizon: int = FORECAST_HORIZON_DAYS,
             user: User = Depends(current_user)):
    scope = _scope(user, store_id)
    series = build_series(db.sales(scope), store_id, sku)
    if series.empty:
        raise HTTPException(404, "No sales history for this selection")
    return forecast_series(series, horizon=max(1, min(horizon, 90))).to_dict()


class Question(BaseModel):
    question: str


@app.post("/ask")
def ask(q: Question, user: User = Depends(current_user)):
    a = answer_question(q.question, db, user)
    db.audit(user.username, "ask", q.question[:200])
    return a.to_dict()


@app.post("/digests")
def create_digest(user: User = Depends(current_user)):
    scope = allowed_stores(user)
    s = db.sales(scope)
    first, last = db.date_range(scope)
    alerts = alert_mod.run_alerts(s, db.inventory(scope), db.products())
    return {"id": alert_mod.create_digest(db, alerts, user, last, f"{first} to {last}")}


@app.post("/summaries")
def create_summary(user: User = Depends(current_user)):
    scope = allowed_stores(user)
    body = weekly_summary(db.sales(scope), db.inventory(scope), db.products())
    return {"id": db.create_approval("weekly_summary", body, user.username)}


@app.get("/approvals")
def approvals(user: User = Depends(current_user)):
    return db.list_approvals().to_dict("records")


@app.post("/approvals/{item_id}/approve")
def approve(item_id: int, user: User = Depends(current_user)):
    try:
        alert_mod.approve(db, item_id, user)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"status": "approved"}


@app.post("/approvals/{item_id}/send")
def send(item_id: int, user: User = Depends(current_user)):
    require(user, "approve")
    try:
        path = alert_mod.send(db, item_id, user, OUTBOX_DIR)
    except (PermissionError, ValueError) as e:
        raise HTTPException(400, str(e))
    return {"status": "sent", "file": path.name}


@app.get("/export")
def export(store_id: str | None = None, user: User = Depends(current_user)):
    require(user, "export")
    scope = _scope(user, store_id)
    s, i = db.sales(scope), db.inventory(scope)
    st = inventory_status(s, i, db.products())
    first, last = db.date_range(scope)
    data = to_excel({
        "Summary": pd.DataFrame([sales_summary(s)]),
        "By store": revenue_by(s, "store_name"),
        "By category": revenue_by(s, "category"),
        "Monthly": monthly_trend(s),
        "Inventory": st,
        "Alerts": alert_mod.alerts_frame(alert_mod.run_alerts(s, i, db.products())),
    }, meta={"Exported by": user.username, "Stores": scope or "all", "Data period": f"{first} to {last}"})
    db.audit(user.username, "export", f"stores={scope}")
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=kpi_report.xlsx"})
