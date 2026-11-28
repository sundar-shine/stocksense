# Architecture and data flow

```mermaid
flowchart LR
    A[Excel / CSV upload] --> B[Ingestion<br/>read + map + clean]
    S[Microsoft Lists<br/>mock or Graph] --> SY[SharePoint sync]
    F[Incoming folder] --> R[Refresh job<br/>manual or scheduled]
    R --> B
    SY --> B
    B -->|validation report| U((User))
    B --> D[(SQLite<br/>stores, products,<br/>sales, inventory,<br/>ingest_log, approvals,<br/>audit_log)]
    D --> K[KPI engine]
    D --> FC[Forecast engine<br/>5 models + backtest]
    D --> AL[Alert rules]
    D --> Q[Question interface<br/>fixed SQL templates]
    AL --> AP[Approval queue<br/>draft → approved → sent]
    K --> SM[Weekly summary draft] --> AP
    AP --> O[Outbox folder]
    K & FC & AL & Q --> UI[Streamlit dashboard]
    K & FC & AL & Q --> API[FastAPI]
    UI --> X[Excel / CSV export]
    RB[RBAC: allowed_stores] -.filters every read.-> D
```

## Layers

1. **Ingestion** (`app/ingestion.py`) – one cleaner for every source (upload, folder, SharePoint), so rules are applied the same way everywhere.
2. **Storage** (`app/storage.py`) – normalized tables with primary keys `(date, store_id, sku)`. Loads are upserts inside one transaction, so a re-load never doubles numbers and a failed load changes nothing.
3. **Analytics** – `kpi.py`, `forecast.py`, `alerts.py`, `summary.py` are pure functions on DataFrames: easy to test and reconcile.
4. **Access** – `rbac.allowed_stores(user)` is passed into every database read.
5. **Interfaces** – Streamlit UI and FastAPI both call the same functions.

## Technology choices

| Need | Choice | Why |
|---|---|---|
| Data handling | pandas | Same mental model as Excel |
| Models | numpy + scikit-learn | Simple, explainable models; no heavy dependency (statsmodels-style Holt-Winters written in ~30 lines) |
| Database | SQLite | Zero setup for the pilot. Plain SQL, so PostgreSQL is a small change (connection + `ON CONFLICT` already standard) |
| UI | Streamlit | Fast to build; dashboards, uploads, downloads built in |
| API | FastAPI | Auto docs at `/docs`, easy for a React front-end later |
| LLM | none (yet) | Avoids hallucination and cost; question interface uses templates |

## Moving to production (not done – needs approval)
- PostgreSQL instead of SQLite; one schema or row-level security per client.
- Real login (Microsoft Entra ID SSO) instead of the demo user picker.
- HTTPS reverse proxy, secrets in a vault, nightly backups off the server.
