# KGIT Business Analytics & Forecasting Assistant

An Excel/CSV-first analytics assistant for small retail and service businesses:
upload spreadsheets, get a clean database, KPI dashboard, explainable demand
forecasts, exception alerts with human approval, safe natural-language questions,
Excel exports and an optional (mock) Microsoft Lists / SharePoint connector.

Intern: Sundarapandiyan S · KGIT · 04 Nov 2026 – 26 Jan 2027
All data in this repository is **synthetic**. No customer data, no credentials.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python scripts/setup_demo.py         # creates sample data + data/analytics.db
streamlit run ui/streamlit_dashboard.py   # NEW Streamlit dashboard (Fresh Retail theme) - upload ANY company file
python -m app.webapp                 # same dashboard without Streamlit (stdlib server) at http://127.0.0.1:8765
streamlit run ui/streamlit_app.py    # older Streamlit admin UI (needs `pip install streamlit`)
uvicorn app.api:app --reload         # API at http://127.0.0.1:8000/docs  (header X-User: ops_manager)
python -m pytest                     # 77 automated tests
python scripts/make_reports.py       # rebuilds every evidence report in reports/
```

Demo users (pick in the sidebar): `admin`, `ops_manager`, `analyst`,
`chennai_sm` (sees only Chennai), `madurai_sm` (sees only Madurai).

## What is in the box

| Folder / file | What it does | Plan week |
|---|---|---|
| `app/data_gen.py` | Synthetic 12-month sales + inventory data, plus a messy upload file | 1 |
| `app/ingestion.py` | Read CSV/Excel, auto column mapping, cleaning, validation report | 2 |
| `app/storage.py` | SQLite data model, upsert loading, approvals, audit log, backup/restore | 2, 12 |
| `app/kpi.py` | Sales and inventory KPIs | 3 |
| `app/alerts.py` | Rule-based alerts, digest, approve-before-send workflow | 3, 5 |
| `app/forecast.py` | 5 explainable models, rolling backtest, MAE/MAPE/WAPE, 80% ranges | 4, 8 |
| `app/nl_query.py` | Natural-language questions → fixed safe SQL templates + evidence | 5 |
| `app/rbac.py` | Roles and store-level data segregation | 6 |
| `app/export.py` | Excel/CSV report export | 6 |
| `app/sharepoint.py` | Microsoft Lists mapping, mock adapter, (disabled) Graph adapter, sync | 7 |
| `app/refresh.py` | Manual/scheduled refresh of an incoming folder | 7 |
| `app/cost.py` | Operating-cost model (placeholder prices) | 8 |
| `app/templates.py` | Industry KPI templates | 9 |
| `app/summary.py` | Weekly executive summary draft (needs approval) | 9 |
| `app/api.py` | FastAPI REST API | – |
| `ui/streamlit_app.py` | Dashboard, upload wizard, forecast, Q&A, alerts, export, refresh, admin | 3, 6 |
| `tests/` | 77 pytest tests (ingestion, KPI, forecast, alerts, security, RBAC, integration) | all |
| `reports/` | Generated evidence: validation, reconciliation, backtest, edge cases, samples, cost | 2–9 |
| `docs/` | Architecture, data dictionary, KPIs, security, governance, setup, status | all |
| `templates/client_data_template.xlsx` | Client onboarding data template | 11 |

## Documentation

- [Project status – done vs not done](docs/project_status.md) ← start here
- [Architecture & data flow](docs/architecture.md)
- [Setup guide & data mapping instructions](docs/setup_guide.md)
- [Data dictionary & cleaning rules](docs/data_dictionary.md)
- [KPI definitions & requirements](docs/kpi_definitions.md)
- [Forecasting design](docs/forecast_design.md)
- [Alert rules](docs/alert_rules.md)
- [Security, governance & checklist](docs/security.md)
- [SharePoint / Microsoft Lists mapping](docs/sharepoint_mapping.md)
- [Risk register & known limitations](docs/risks_and_limitations.md)


## New: dataset-scoped dashboard (python -m app.webapp)
Upload any company Excel/CSV (sales, stock, or both). The app finds the header row, matches column names
(exact synonyms, word rules, spelling-tolerant, and by looking at the values), removes duplicates and
shows ONLY that file's data in the dashboard and in the chat. Click any product to see units sold, revenue,
stock, forecast and suggested order. One dataset at a time; "Multiple files" is shown disabled for later.
Files: `app/ingestion.py` (smart mapping), `app/workspace.py`, `app/analytics.py`, `app/assistant.py`,
`app/webapp.py`, `web/`. Order formula: `max(0, ceil(forecast for lead_time+safety days - stock))`,
defaults 7 + 2 days, changeable on the Overview page. Tests: `tests/test_smart_upload.py`.
Not done: login for the web app (single local user), currency is shown as rupees, chat is template-based (not an LLM),
wide files (one column per date) and multi-dataset mode.
