# Alert rules (Weeks 3 and 5)

Thresholds live in `app/config.py → ALERT_RULES` and can be overridden per call.

| Rule | Severity | Fires when | Evidence stored |
|---|---|---|---|
| OUT_OF_STOCK | high | latest stock_on_hand = 0 | stock, avg daily units, cover, lead time |
| LOW_STOCK | high | days of cover < supplier lead time | same |
| SALES_DROP | medium | avg of last 7 days ≤ −40 % vs previous 28 days (only if previous avg ≥ 1 unit/day) | both averages, % change |
| SALES_SPIKE | low | last day > mean + 3 × std of previous 28 days and ≥ 5 units | units, mean, std, z-score |
| OVERSTOCK | low | days of cover > 120 | cover |

## Digest workflow (human in the loop)
1. Anyone creates a digest draft from current alerts → status `pending_approval`.
2. A `manager` or `admin` reviews, may edit the text, then **Approve** or **Reject**.
3. Only `approved` items can be **sent**. "Send" writes a text file to `data/outbox/` (real e-mail/Teams needs approval).
4. Every step is in `audit_log`. Tests: `tests/test_alerts_approvals.py`.

## Known gap
LOW_STOCK does not know about orders already placed (no purchase-order data). It may warn about items that are already on order.
