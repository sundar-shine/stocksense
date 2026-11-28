# Requirements and KPI definitions (Week 1)

## Pilot use cases
1. **Sales** – How much did we sell, where, and what is growing or falling?
2. **Inventory** – What will run out before the next delivery, what is overstocked, and how much will we need?

## Users
| Role | Needs |
|---|---|
| Owner / operations manager | All-store KPIs, weekly summary, approve alerts |
| Store manager | Own store only: stock status, alerts, forecast |
| Analyst | Upload data, explore, export |

## KPIs
| KPI | Formula | Where |
|---|---|---|
| Revenue | Σ units_sold × unit_price | Dashboard, API, Q&A |
| Units sold | Σ units_sold | Dashboard, API, Q&A |
| Gross margin % | (revenue − Σ units × unit_cost) ÷ revenue | Dashboard |
| Average daily revenue | revenue ÷ days with data | API |
| Revenue share | group revenue ÷ total revenue | By store / category / product |
| Month-on-month growth | (this month − last month) ÷ last month | Monthly trend |
| Days of cover | stock on hand ÷ average daily units (last 28 days) | Inventory status |
| Inventory status | Out of stock / Low (cover < lead time) / At reorder point / Overstock (> 120 days) / OK | Inventory status |
| Stock-out rate (90 d) | store-sku-days with 0 stock ÷ all store-sku-days | Inventory summary |
| Inventory turnover | COGS ÷ average stock value, annualised | Inventory summary |
| Forecast accuracy | WAPE = Σ\|forecast − actual\| ÷ Σ actual | Forecast page, backtest report |

## Success measures for the pilot
- KPI totals reconcile exactly with the spreadsheet (see `reports/reconciliation_report.md` – 18/18 match).
- Forecast beats the naive baseline on WAPE (see `reports/backtest_report.md`).
- No answer without evidence; unknown questions are refused, not guessed.
- Nothing is sent without a human approval.
