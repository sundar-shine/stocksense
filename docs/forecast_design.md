# Forecasting design (Weeks 1, 4, 8)

## Baselines (the bar every model must beat)
- **Naive** – tomorrow = today.
- **Seasonal naive** – same weekday last week.
- **Moving average 28** – flat average of last 4 weeks.

## Candidate models
- **Holt-Winters (additive, damped trend, weekly season)** – own numpy implementation, parameters picked by a small grid search on in-sample error.
- **Linear regression (Ridge)** – trend + day of week + yearly sine/cosine.

## Evaluation
- Rolling-origin backtest: hide the last 28 days, forecast, measure; repeat for the 28 days before that (3 folds). The model never sees the hidden window.
- Metrics: **MAE** (units), **MAPE** (only days with sales > 0), **WAPE** (main), **bias %**.
- Model with the lowest WAPE is chosen per series. For sparse series (> 50 % zero days) models that forecast zero are not allowed to win, because a zero forecast never triggers a reorder.

## Explainability shown to the user
- Which model, in one sentence.
- Backtest WAPE and improvement vs naive.
- Bias warning when |bias| > 10 %.
- 80 % range = forecast + 10th…90th percentile of that model's own backtest errors.
- Warnings for short history, sparse demand, volatile demand, and stock-out censoring.

## Results on synthetic data (from `reports/backtest_report.md`)
- Business total: Holt-Winters WAPE ≈ 9.8 % vs naive ≈ 24.5 %.
- Single store-product daily series: ≈ 27 % WAPE for regular items, > 100 % for sparse items.
- Conclusion: use daily forecasts for totals and planning; for slow items plan on weekly/monthly sums plus safety stock.

## Not done / next ideas
- Exclude stock-out days from training (needs reliable stock data).
- Croston/TSB method for intermittent demand.
- Holiday calendar (Diwali, Pongal) as an explicit feature.
