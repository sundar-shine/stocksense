# Forecast backtest report (MAE / MAPE / WAPE)

Method: rolling-origin backtest, 3 folds x 28 days held out, on all 30 store-product daily series (2025-11-01 to 2026-10-31). Each model only sees data before each hidden window.

## Average over all 30 series
| model | mae | mape | wape | bias_pct |
|---|---|---|---|---|
| holt_winters | 6.87 | 36.23 | 37.42 | -6.41 |
| linear_regression | 7.12 | 35.7 | 38.39 | -13.43 |
| moving_avg_28 | 7.19 | 37.34 | 38.7 | -8.77 |
| seasonal_naive | 8.85 | 45.69 | 45.12 | -2.61 |
| naive | 9.78 | 55.4 | 47.94 | 16.09 |

## WAPE % by demand segment
| segment | holt_winters | linear_regression | moving_avg_28 | naive | seasonal_naive |
|---|---|---|---|---|---|
| regular | 26.9 | 28.3 | 28.6 | 40.5 | 35.0 |
| sparse | 132.1 | 129.3 | 129.5 | 114.8 | 136.0 |

## How often each model was the best
| model | series_won |
|---|---|
| holt_winters | 19 |
| moving_avg_28 | 4 |
| linear_regression | 4 |
| naive | 2 |
| seasonal_naive | 1 |

## Business total (all stores, all products)
| model | mae | mape | wape | bias_pct | folds |
|---|---|---|---|---|---|
| holt_winters | 68.479 | 9.22 | 9.84 | -4.01 | 3 |
| seasonal_naive | 92.536 | 13.1 | 13.3 | -1.04 | 3 |
| linear_regression | 103.724 | 13.31 | 14.91 | -12.8 | 3 |
| moving_avg_28 | 116.416 | 15.32 | 16.73 | -8.48 | 3 |
| naive | 170.369 | 26.95 | 24.48 | 17.7 | 3 |

## Weakest series (best model still has high error)
| store_id | sku | segment | model | wape | mape |
|---|---|---|---|---|---|
| S003 | P010 | sparse | seasonal_naive | 122.22 | 75.0 |
| S001 | P010 | sparse | naive | 100.0 | 70.72 |
| S002 | P010 | sparse | naive | 100.0 | 100.0 |
| S003 | P007 | regular | linear_regression | 63.25 | 124.63 |
| S001 | P007 | regular | moving_avg_28 | 49.43 | 64.49 |

## Reading the results
- WAPE is the main metric: total error divided by total sales.
- MAPE is shown but is unreliable for slow sellers (small numbers blow it up).
- Store-level daily forecasts for single products are noisy; totals and weekly sums are much more accurate.
- Sparse and volatile items have the highest error. They need human review and safety stock, not trust in the point forecast.
- Data is synthetic; these numbers show the method works, not how it will do on a real client.
