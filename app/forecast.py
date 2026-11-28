"""Week 4 + Week 8: explainable demand forecasting with backtesting.

Models (all simple and explainable, no black box):
  naive            tomorrow = today
  seasonal_naive   next Monday = last Monday (weekly pattern)
  moving_avg_28    average of the last 28 days
  holt_winters     level + damped trend + weekly season (implemented here in numpy)
  linear_regression  trend + day-of-week + yearly sin/cos (scikit-learn Ridge)

How the model is chosen
  Rolling-origin backtest: we hide the last 28 days, forecast them, measure the
  error, then repeat for earlier 28-day windows (3 folds by default). The model
  with the lowest WAPE wins. Its backtest errors are also used to build an
  empirical 80% range (10th-90th percentile of past errors).

Metrics
  MAE   average absolute error in units
  MAPE  average % error on days with sales > 0 (unstable for small numbers)
  WAPE  total absolute error / total actual units  (main metric)
  Bias  (forecast - actual) / actual; + means over-forecasting
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

SEASON = 7


# --------------------------------------------------------------------- models
def naive(y: np.ndarray, h: int) -> np.ndarray:
    return np.repeat(y[-1], h).astype(float)


def seasonal_naive(y: np.ndarray, h: int, m: int = SEASON) -> np.ndarray:
    if len(y) < m:
        return naive(y, h)
    last = y[-m:]
    return np.array([last[i % m] for i in range(h)], dtype=float)


def moving_avg_28(y: np.ndarray, h: int) -> np.ndarray:
    return np.repeat(y[-28:].mean(), h).astype(float)


def _hw_run(y, h, m, alpha, beta, gamma, phi=0.9):
    level = y[:m].mean()
    trend = (y[m:2 * m].mean() - y[:m].mean()) / m
    season = (y[:m] - level).astype(float)
    sse = 0.0
    for t in range(len(y)):
        s = season[t % m]
        fitted = level + phi * trend + s
        sse += (y[t] - fitted) ** 2
        new_level = alpha * (y[t] - s) + (1 - alpha) * (level + phi * trend)
        trend = beta * (new_level - level) + (1 - beta) * phi * trend
        season[t % m] = gamma * (y[t] - new_level) + (1 - gamma) * s
        level = new_level
    n = len(y)
    damp = np.cumsum(phi ** np.arange(1, h + 1))
    fc = np.array([level + damp[i] * trend + season[(n + i) % m] for i in range(h)])
    return fc, sse


def holt_winters(y: np.ndarray, h: int, m: int = SEASON) -> np.ndarray:
    if len(y) < 2 * m:
        return moving_avg_28(y, h)
    best = None
    for a in (0.05, 0.15, 0.3):
        for b in (0.0, 0.05):
            for g in (0.05, 0.2):
                fc, sse = _hw_run(y.astype(float), h, m, a, b, g)
                if best is None or sse < best[1]:
                    best = (fc, sse)
    return np.clip(best[0], 0, None)


def _features(t: np.ndarray, dow: np.ndarray) -> np.ndarray:
    X = [t / 365.0, np.sin(2 * np.pi * t / 365.25), np.cos(2 * np.pi * t / 365.25)]
    X += [(dow == d).astype(float) for d in range(6)]
    return np.column_stack(X)


def linear_regression(y: np.ndarray, h: int, start_dow: int = 0) -> np.ndarray:
    n = len(y)
    if n < 28:
        return moving_avg_28(y, h)
    t = np.arange(n + h)
    dow = (start_dow + t) % 7
    X = _features(t, dow)
    model = Ridge(alpha=1.0).fit(X[:n], y)
    return np.clip(model.predict(X[n:]), 0, None)


MODELS = {
    "naive": naive,
    "seasonal_naive": seasonal_naive,
    "moving_avg_28": moving_avg_28,
    "holt_winters": holt_winters,
    "linear_regression": linear_regression,
}

MODEL_EXPLANATION = {
    "naive": "Repeats the last day's sales. Used as the minimum bar every model must beat.",
    "seasonal_naive": "Repeats the same weekday from last week, so the weekend pattern is kept.",
    "moving_avg_28": "Flat line at the average of the last 28 days. Robust for slow or patchy sellers.",
    "holt_winters": "Tracks the current level, a gently fading trend and the weekday pattern.",
    "linear_regression": "Fits a trend, the weekday effect and a yearly wave to the full history.",
}


def _predict(name, y, h, start_date):
    if name == "linear_regression":
        return linear_regression(y, h, start_dow=pd.Timestamp(start_date).dayofweek)
    return MODELS[name](y, h)


# --------------------------------------------------------------------- metrics
def metrics(actual: np.ndarray, forecast: np.ndarray) -> dict:
    actual = np.asarray(actual, float)
    forecast = np.asarray(forecast, float)
    err = forecast - actual
    nz = actual != 0
    total = actual.sum()
    return {
        "mae": round(float(np.abs(err).mean()), 3),
        "mape": round(float(100 * np.mean(np.abs(err[nz]) / actual[nz])), 2) if nz.any() else None,
        "wape": round(float(100 * np.abs(err).sum() / total), 2) if total > 0 else None,
        "bias_pct": round(float(100 * err.sum() / total), 2) if total > 0 else None,
    }


# --------------------------------------------------------------------- series building
def build_series(sales: pd.DataFrame, store_id: str | None = None, sku: str | None = None,
                 value: str = "units_sold") -> pd.Series:
    """Daily total for a store/sku (or everything) with missing days filled as 0."""
    df = sales
    if store_id:
        df = df[df["store_id"] == store_id]
    if sku:
        df = df[df["sku"] == sku]
    if df.empty:
        return pd.Series(dtype=float)
    s = df.groupby("date")[value].sum()
    idx = pd.date_range(sales["date"].min(), sales["date"].max(), freq="D")
    return s.reindex(idx, fill_value=0).astype(float)


# --------------------------------------------------------------------- backtest + forecast
@dataclass
class ForecastResult:
    model: str
    forecast: pd.DataFrame            # date, forecast, lower_80, upper_80
    backtest: pd.DataFrame            # one row per model with mae/mape/wape/bias
    notes: list[str] = field(default_factory=list)
    data_period: str = ""
    history_days: int = 0

    def to_dict(self) -> dict:
        return {
            "model": self.model,
            "explanation": MODEL_EXPLANATION.get(self.model, ""),
            "data_period": self.data_period,
            "history_days": self.history_days,
            "notes": self.notes,
            "forecast": self.forecast.assign(date=self.forecast["date"].dt.strftime("%Y-%m-%d")).to_dict("records"),
            "backtest": self.backtest.to_dict("records"),
        }


def backtest(series: pd.Series, horizon: int = 28, folds: int = 3, models=None) -> tuple[pd.DataFrame, dict]:
    """Rolling-origin backtest. Returns (metrics table, {model: list of errors}).
    Folds that would leave less than 56 days of training are skipped."""
    models = models or list(MODELS)
    y = series.values.astype(float)
    n = len(y)
    rows, errors = [], {m: [] for m in models}
    actual_all = {m: [] for m in models}
    fc_all = {m: [] for m in models}
    used_folds = 0
    for k in range(folds, 0, -1):
        cut = n - k * horizon
        if cut < 56:
            continue
        used_folds += 1
        train, test = y[:cut], y[cut:cut + horizon]
        for m in models:
            f = _predict(m, train, len(test), series.index[cut])
            actual_all[m].extend(test)
            fc_all[m].extend(f)
            errors[m].extend(test - f)  # actual - forecast
    for m in models:
        if not actual_all[m]:
            continue
        rows.append({"model": m, **metrics(np.array(actual_all[m]), np.array(fc_all[m])), "folds": used_folds})
    table = pd.DataFrame(rows)
    if not table.empty:
        table = table.sort_values(["wape", "mae"], na_position="last").reset_index(drop=True)
    return table, errors


def forecast_series(series: pd.Series, horizon: int = 28, folds: int = 3, label: str = "") -> ForecastResult:
    notes: list[str] = []
    if series is None or len(series) == 0:
        raise ValueError("No sales history for this selection")
    n = len(series)
    period = f"{series.index.min().date()} to {series.index.max().date()}"
    y = series.values.astype(float)
    future = pd.date_range(series.index.max() + pd.Timedelta(days=1), periods=horizon, freq="D")

    # ---- edge cases first
    if y.sum() == 0:
        notes.append("No sales at all in the history, so the forecast is zero. Check the product is active.")
        fc = pd.DataFrame({"date": future, "forecast": 0.0, "lower_80": 0.0, "upper_80": 0.0})
        return ForecastResult("zero", fc, pd.DataFrame(), notes, period, n)

    zero_share = float((y == 0).mean())
    recent = y[-56:] if n >= 56 else y
    cv = float(recent.std() / recent.mean()) if recent.mean() > 0 else np.inf
    if n < 2 * horizon + 56:
        notes.append(f"Short history ({n} days). Backtest uses fewer folds, so the error numbers are less reliable.")
    if zero_share > 0.5:
        notes.append(f"Sparse demand: {zero_share:.0%} of days have zero sales. Daily forecasts will look flat; "
                     "use the total for the period, not individual days. MAPE is not meaningful here.")
    if cv > 1.0:
        notes.append(f"Volatile demand (variation {cv:.1f}x the average). Expect wide ranges; review before ordering.")

    table, errs = backtest(series, horizon, folds)
    if table.empty:
        model = "moving_avg_28" if zero_share > 0.5 else "seasonal_naive"
        notes.append(f"Not enough history to backtest; using {model} without an error estimate.")
        resid = np.array([0.0])
    else:
        candidates = table
        if zero_share > 0.5:
            # A forecast of 0 scores well on error but would never trigger a reorder,
            # so for patchy products only average-type models may be chosen.
            candidates = table[table["model"].isin(["moving_avg_28", "holt_winters", "linear_regression"])]
            notes.append("For sparse items the zero-forecast models (naive, seasonal naive) are not allowed to win.")
        best = candidates.iloc[0]
        model = best["model"]
        resid = np.array(errs[model])
        naive_row = table[table["model"] == "naive"]
        if len(naive_row) and best["wape"] is not None and naive_row.iloc[0]["wape"] is not None:
            gain = naive_row.iloc[0]["wape"] - best["wape"]
            word = "better" if gain >= 0 else "worse"
            notes.append(f"Chosen model '{model}' had backtest WAPE {best['wape']}% "
                         f"({abs(gain):.1f} points {word} than the naive baseline).")
        if best["bias_pct"] is not None and abs(best["bias_pct"]) > 10:
            side = "over" if best["bias_pct"] > 0 else "under"
            notes.append(f"Warning: this model tended to {side}-forecast by {abs(best['bias_pct']):.0f}% in testing.")

    point = _predict(model, y, horizon, future[0])
    lo_q, hi_q = (np.percentile(resid, 10), np.percentile(resid, 90)) if len(resid) > 1 else (0.0, 0.0)
    fc = pd.DataFrame({
        "date": future,
        "forecast": np.round(point, 2),
        "lower_80": np.round(np.clip(point + lo_q, 0, None), 2),
        "upper_80": np.round(np.clip(point + hi_q, 0, None), 2),
    })
    notes.append("The 80% range comes from this model's own past errors (10th-90th percentile), "
                 "assuming the future behaves like the backtest period.")
    notes.append("Sales on stock-out days are recorded as low/zero, so true demand may be under-estimated.")
    if label:
        notes.insert(0, f"Series: {label}")
    return ForecastResult(model, fc, table, notes, period, n)


def backtest_all(sales: pd.DataFrame, horizon: int = 28, folds: int = 3) -> pd.DataFrame:
    """Week 8 evaluation: backtest every store+sku series. One row per series+model."""
    out = []
    for (store, sku), _ in sales.groupby(["store_id", "sku"]):
        s = build_series(sales, store, sku)
        table, _ = backtest(s, horizon, folds)
        y = s.values
        seg = ("sparse" if (y == 0).mean() > 0.5 else
               "volatile" if y[-56:].std() / max(y[-56:].mean(), 1e-9) > 1 else "regular")
        for r in table.to_dict("records"):
            out.append({"store_id": store, "sku": sku, "segment": seg, **r})
    return pd.DataFrame(out)
