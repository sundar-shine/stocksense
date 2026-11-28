# Forecast edge-case report

Each case was run through `forecast_series`. The system must not crash, must not produce negative forecasts, and must warn the user.

## Sparse (80% zero days)
- Model chosen: `moving_avg_28`
- Backtest WAPE: 179.03
- Min forecast: 0.36 (never negative)
- Notes shown to user:
  - Sparse demand: 81% of days have zero sales. Daily forecasts will look flat; use the total for the period, not individual days. MAPE is not meaningful here.
  - Volatile demand (variation 2.6x the average). Expect wide ranges; review before ordering.
  - For sparse items the zero-forecast models (naive, seasonal naive) are not allowed to win.
  - Chosen model 'moving_avg_28' had backtest WAPE 179.03% (79.0 points worse than the naive baseline).
  - Warning: this model tended to over-forecast by 29% in testing.
  - The 80% range comes from this model's own past errors (10th-90th percentile), assuming the future behaves like the backtest period.
  - Sales on stock-out days are recorded as low/zero, so true demand may be under-estimated.

## Volatile (lognormal)
- Model chosen: `naive`
- Backtest WAPE: 84.96
- Min forecast: 0.56 (never negative)
- Notes shown to user:
  - Volatile demand (variation 1.4x the average). Expect wide ranges; review before ordering.
  - Chosen model 'naive' had backtest WAPE 84.96% (0.0 points better than the naive baseline).
  - Warning: this model tended to under-forecast by 67% in testing.
  - The 80% range comes from this model's own past errors (10th-90th percentile), assuming the future behaves like the backtest period.
  - Sales on stock-out days are recorded as low/zero, so true demand may be under-estimated.

## Short history (28 days)
- Model chosen: `seasonal_naive`
- Backtest WAPE: n/a
- Min forecast: 1.0 (never negative)
- Notes shown to user:
  - Short history (28 days). Backtest uses fewer folds, so the error numbers are less reliable.
  - Not enough history to backtest; using seasonal_naive without an error estimate.
  - The 80% range comes from this model's own past errors (10th-90th percentile), assuming the future behaves like the backtest period.
  - Sales on stock-out days are recorded as low/zero, so true demand may be under-estimated.

## All zeros
- Model chosen: `zero`
- Backtest WAPE: n/a
- Min forecast: 0.0 (never negative)
- Notes shown to user:
  - No sales at all in the history, so the forecast is zero. Check the product is active.

## Level shift at end
- Model chosen: `naive`
- Backtest WAPE: 3.45
- Min forecast: 40.0 (never negative)
- Notes shown to user:
  - Chosen model 'naive' had backtest WAPE 3.45% (0.0 points better than the naive baseline).
  - The 80% range comes from this model's own past errors (10th-90th percentile), assuming the future behaves like the backtest period.
  - Sales on stock-out days are recorded as low/zero, so true demand may be under-estimated.

## Real: Pooja Lamp Oil, Chennai
- Model chosen: `moving_avg_28`
- Backtest WAPE: 110.2
- Min forecast: 0.75 (never negative)
- Notes shown to user:
  - Sparse demand: 59% of days have zero sales. Daily forecasts will look flat; use the total for the period, not individual days. MAPE is not meaningful here.
  - Volatile demand (variation 1.5x the average). Expect wide ranges; review before ordering.
  - For sparse items the zero-forecast models (naive, seasonal naive) are not allowed to win.
  - Chosen model 'moving_avg_28' had backtest WAPE 110.2% (10.2 points worse than the naive baseline).
  - Warning: this model tended to under-forecast by 14% in testing.
  - The 80% range comes from this model's own past errors (10th-90th percentile), assuming the future behaves like the backtest period.
  - Sales on stock-out days are recorded as low/zero, so true demand may be under-estimated.

## Real: Masala Chips, Chennai
- Model chosen: `moving_avg_28`
- Backtest WAPE: 49.43
- Min forecast: 93.36 (never negative)
- Notes shown to user:
  - Chosen model 'moving_avg_28' had backtest WAPE 49.43% (0.1 points better than the naive baseline).
  - The 80% range comes from this model's own past errors (10th-90th percentile), assuming the future behaves like the backtest period.
  - Sales on stock-out days are recorded as low/zero, so true demand may be under-estimated.
