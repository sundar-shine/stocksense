# Setup guide and data mapping instructions (Week 9 / 11)

## 1. Install
Python 3.10+ is needed.
```bash
git clone <repo-url> && cd kgit-analytics
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp config/.env.example .env                          # optional
```

## 2. First run with sample data
```bash
python scripts/setup_demo.py
streamlit run ui/streamlit_app.py
```
Pick `admin` or `ops_manager` in the sidebar.

## 3. Load a client's own data
1. Give the client `templates/client_data_template.xlsx`.
2. Load in this order: **stores → products → sales → inventory** (Upload data page).
3. On the upload page the column mapping is guessed; check each dropdown, then **Validate**.
4. Read the validation report. Fix rejected rows in the source file if there are many, then re-upload (re-uploading replaces, never doubles).
5. Click **Load**.

## 4. Automatic refresh
Put new files in `data/incoming/` and run:
```bash
python -m app.refresh --move
```
- Linux cron (daily 06:00): `0 6 * * * cd /opt/kgit-analytics && .venv/bin/python -m app.refresh --move >> refresh.log 2>&1`
- Windows Task Scheduler: Program `C:\kgit-analytics\.venv\Scripts\python.exe`, arguments `-m app.refresh --move`, start in `C:\kgit-analytics`.

## 5. Users
Edit `config/users.example.json` (copy to your own file and set `KGA_USERS_FILE`). Roles: admin, manager, analyst, store_manager (+ `stores` list).

## 6. API
`uvicorn app.api:app --reload`, open `/docs`, add header `X-User: ops_manager`.
Endpoints: `/health, /upload, /kpis, /alerts, /forecast, /ask, /digests, /summaries, /approvals, /export`.

## 7. Backup and restore
Admin page → **Back up database now** (or call `Database.backup(path)`). To restore, stop the app and run:
```python
from app.storage import Database
Database.restore("data/backups/analytics_YYYYMMDD_HHMMSS.db", "data/analytics.db")
```
Then re-run the refresh to load any files that arrived after the backup.

## 8. Tests and reports
```bash
python -m pytest
python scripts/make_reports.py
```
