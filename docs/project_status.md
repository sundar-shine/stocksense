# Project status – what is done and what is not

Legend: ✅ done in code with evidence · 🟡 done as far as possible without people/permissions · ⛔ needs a person, approval or access (cannot be done in code)

| Week | Work package | Status | Evidence |
|---|---|---|---|
| 1 | Requirements & KPIs | ✅ | docs/kpi_definitions.md |
| 1 | 12 months synthetic data + data dictionary | ✅ | app/data_gen.py, data/sample/, docs/data_dictionary.md |
| 1 | Baselines & metrics | ✅ | docs/forecast_design.md |
| 1 | Architecture | ✅ | docs/architecture.md |
| 1 | Skills assessment, mentor agreement on baseline | ⛔ | mentor meeting |
| 2 | Excel/CSV upload + schema mapping | ✅ | app/ingestion.py, Upload page |
| 2 | Dates, missing values, duplicates | ✅ | reports/validation_report_messy_upload.md |
| 2 | Normalized data model | ✅ | app/storage.py |
| 2 | Invalid/mixed-format tests | ✅ | tests/test_ingestion.py (17 tests) |
| 3 | KPI API | ✅ | app/kpi.py, GET /kpis |
| 3 | Dashboard v1 charts | ✅ | ui/streamlit_app.py → Dashboard |
| 3 | Rule-based alerts | ✅ | app/alerts.py, docs/alert_rules.md |
| 3 | Reconciliation vs spreadsheet | ✅ | reports/reconciliation_report.md (18/18 match) |
| 4 | Naive & seasonal baselines | ✅ | app/forecast.py |
| 4 | Regression / time-series candidates + backtest | ✅ | reports/backtest_report.md |
| 4 | Assumptions, errors, confidence limits | ✅ | Forecast page notes + 80 % range |
| 4 | Sparse/volatile edge cases | ✅ | reports/edge_case_report.md, tests/test_forecast.py |
| 5 | Natural-language KPI query (safe templates) | ✅ | app/nl_query.py, Ask page |
| 5 | Traceable answers | ✅ | evidence block on every answer |
| 5 | Exception digest with approval before send | ✅ | reports/alert_digest_sample.txt, tests |
| 5 | Mentor checkpoint on hallucinations | ⛔ | mentor review |
| 6 | Upload + mapping wizard | ✅ | Upload page (5 steps) |
| 6 | Management dashboard + filters | ✅ | Dashboard (store, date, category) |
| 6 | Excel/CSV export | ✅ | app/export.py, Export page, GET /export |
| 6 | Roles & data segregation + tests | ✅ | app/rbac.py, tests/test_nl_query_security.py |
| 7 | Lists/SharePoint schema | ✅ | docs/sharepoint_mapping.md |
| 7 | Mock adapter | ✅ | app/sharepoint.py, tests |
| 7 | Real Graph sandbox connector | 🟡 | code written, disabled; needs tenant + approval |
| 7 | Scheduled/manual refresh | ✅ | app/refresh.py, Data refresh page |
| 7 | Sync error & duplicate tests | ✅ | tests/test_integration.py |
| 8 | MAE/MAPE/WAPE backtest report | ✅ | reports/backtest_report.md, backtest_all_series.csv |
| 8 | Unsafe query & data exposure tests | ✅ | tests/test_nl_query_security.py, docs/security.md |
| 8 | Cost model | 🟡 | reports/cost_model.md – placeholder prices, need real quotes |
| 8 | Improve weak segments | 🟡 | sparse-item rule added; more ideas in forecast_design.md |
| 8 | Mentor sign-off | ⛔ | mentor |
| 9 | Industry KPI templates | ✅ | app/templates.py, KPI templates page |
| 9 | Charts, definitions, empty states | 🟡 | captions + empty-state messages; usability test with real users ⛔ |
| 9 | Weekly executive summary with review | ✅ | app/summary.py, reports/weekly_summary_sample.txt |
| 9 | Setup & data-mapping docs | ✅ | docs/setup_guide.md |
| 10 | Synthetic client pilot scenario | 🟡 | sample data is the pilot scenario; running it with KGIT ⛔ |
| 10 | Stakeholder feedback, demo recording | ⛔ | people |
| 11 | Onboarding pack + data template | ✅ | templates/client_data_template.xlsx, setup guide |
| 11 | Commercial worksheet (pricing tiers) | ⛔ | needs KGIT business input |
| 11 | Governance checklist | ✅ | docs/security.md |
| 11 | Regression/acceptance tests | ✅ | 77 automated tests |
| 12 | Accessibility | 🟡 | text status labels, captions, no colour-only meaning; formal audit ⛔ |
| 12 | Restore & refresh recovery | ✅ | backup/restore + test_restore_after_corruption |
| 12 | Final review, presentation, signed acceptance, 5-min video | ⛔ | people |

## Handover checklist
- [ ] Git repository and tagged release – push this folder to GitHub, `git tag v1.0`
- [x] README, installation guide, configuration example (no secrets)
- [x] Architecture and data-flow diagram
- [x] Automated test results and evaluation metrics
- [x] Risk register, known limitations, operating-cost estimate
- [ ] Five-minute video and live demo
- [ ] Signed project acceptance and next-step backlog

## Next-step backlog
1. Real login (Entra ID SSO) – blocker for any client use.
2. PostgreSQL + per-client separation.
3. Purchase-order data so LOW_STOCK knows what is already ordered.
4. Croston/TSB model for sparse items; holiday features.
5. Real Graph connection on a sandbox tenant.
6. Optional LLM layer that only rephrases questions into the existing templates.

## Update: dataset-scoped dashboard
- `ui/streamlit_dashboard.py` (Streamlit, Fresh Retail theme) + `app/webapp.py` (stdlib fallback) share `app/workspace.py`, `app/analytics.py`, `app/assistant.py`.
- Streamlit version was checked only with a stub of Streamlit (Streamlit cannot be installed in the build sandbox), so run it once on your machine and report any layout problems.
- 86 automated tests pass.
