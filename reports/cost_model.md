# Operating cost model (estimate)

**All prices are placeholder assumptions, not quotes.** Replace them in `app/cost.py` with real prices before sharing with a client.

| users | infrastructure_inr | llm_api_inr | support_inr | total_inr | per_user_inr |
|---|---|---|---|---|---|
| 5 | 2960 | 0 | 3200 | 6160 | 1232 |
| 20 | 2960 | 0 | 3200 | 6160 | 308 |
| 50 | 2960 | 0 | 3200 | 6160 | 123 |
| 20 + LLM (10 calls/user/day) | 2960 | 2600 | 3200 | 8760 | 438 |

## Assumptions
- vm_per_month_inr: 2500.0
- storage_gb: 20.0
- storage_per_gb_month_inr: 8.0
- backup_per_month_inr: 300.0
- llm_calls_per_user_per_day: 0.0
- llm_cost_per_call_inr: 0.5
- support_hours_per_month: 4.0
- support_rate_inr_per_hour: 800.0
- working_days: 26

The current version makes no paid API calls. Cost grows mainly with support hours, not users.
