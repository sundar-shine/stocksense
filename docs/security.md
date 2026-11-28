# Security, data governance and checklist (Weeks 6, 8, 11)

## Unsafe query protection (question interface)
- User text is **never** executed as SQL. Only 3 fixed read-only templates exist (`SQL_TOTAL`, `SQL_BREAKDOWN`, `SQL_STOCK`) and all values are bound with `?` parameters.
- Column/sort choices come from a whitelist in code, never from user text.
- Text containing `drop, delete, insert, alter, truncate, attach, pragma, exec, grant, UPDATE … SET, ;, --, /*` is refused and logged as `blocked_query`.
- Store / product names are matched against the master tables; ambiguous → the user is asked, unknown → refused.
- Tests: `tests/test_nl_query_security.py` (6 injection attempts, data unchanged afterwards).

## Data exposure
- `allowed_stores(user)` is applied to every read (UI, API, Q&A, alerts, export, forecast).
- A store manager asking about another store gets "no access" and the attempt is logged.
- Exports record who exported what in an "About" sheet and in `audit_log`.

## Roles
| Permission | admin | manager | analyst | store_manager |
|---|---|---|---|---|
| View all stores | ✓ | ✓ | ✓ | own only |
| Upload data | ✓ | ✓ | | |
| Approve / send | ✓ | ✓ | | |
| Export | ✓ | ✓ | ✓ | ✓ (own) |
| Refresh | ✓ | ✓ | | |
| Admin page | ✓ | | | |

## Governance policies (proposal – needs KGIT sign-off)
| Topic | Policy |
|---|---|
| Refresh | Daily 06:00 folder refresh; manual refresh any time by manager. Each file loaded once (hash check). |
| Access | Least privilege; store managers see only their stores; review users quarterly. |
| Retention | Raw sales/inventory: 3 years. Audit log: 1 year. Outbox: 90 days. Backups: 30 daily + 12 monthly. |
| Personal data | Not collected. Templates tell clients not to include customer names/phones. |
| Secrets | Never in code or git. Graph token only at run time from an approved login. |
| AI output | Forecasts and summaries are labelled estimates/drafts; nothing customer-facing without approval. |

## Security checklist
- [x] No secrets in repository (`.env` ignored, only `.env.example`)
- [x] Parameterised SQL everywhere
- [x] Store-level data segregation + tests
- [x] Approval before any outbound message
- [x] Audit log for upload, ask, approve, send, export, blocked queries, sync
- [x] Graph integration disabled by default
- [x] Backup/restore tested
- [ ] **Real authentication** (demo user picker is NOT secure) – required before any client use
- [ ] HTTPS + hosting hardening
- [ ] Upload size limit at the web server
- [ ] Penetration test / mentor security review
