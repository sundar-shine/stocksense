# Risk register and known limitations

## Risk register
| # | Risk | Likelihood | Impact | Mitigation | Owner |
|---|---|---|---|---|---|
| 1 | Demo login used in production | Medium | High | Block deployment until SSO is added (security checklist) | Mentor |
| 2 | Client data quality worse than synthetic | High | Medium | Validation report, reject-don't-guess rules, onboarding template | Intern |
| 3 | Forecast trusted blindly for ordering | Medium | High | Ranges, bias warnings, "estimate – review" labels, no auto-ordering | Ops lead |
| 4 | Stock-outs make demand look lower | High | Medium | Warning shown; future: exclude stock-out days | Intern |
| 5 | SharePoint permissions not granted | Medium | Low | Folder refresh works without SharePoint | KGIT IT |
| 6 | SQLite limits with many users | Low (pilot) | Medium | Move to PostgreSQL before multi-client use | Mentor |
| 7 | Wrong date format (mm/dd) from a US-format export | Low | High | Day-first documented; check validation report date formats | Intern |
| 8 | Alerts noise (too many LOW_STOCK) | Medium | Low | Thresholds configurable; add purchase-order data | Ops lead |

## Known limitations
- Authentication is a demo user picker – **not secure**.
- No purchase-order / on-order data, so LOW_STOCK can repeat for items already ordered.
- Sales on stock-out days are under-stated demand; models are trained on them as-is.
- Sparse items have very high daily error (> 100 % WAPE); use period totals.
- Question interface understands a fixed set of question types (English only); no LLM.
- "Send" writes to a folder – no real e-mail/Teams integration.
- Real Microsoft Graph adapter is untested (no tenant access).
- Returns (negative quantities) are rejected, not processed.
- All evaluation is on synthetic data.
- Streamlit UI and FastAPI were syntax-checked but the automated tests cover the logic layer, not clicks in the browser.
