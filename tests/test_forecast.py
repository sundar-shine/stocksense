"""Week 4 + 8: forecast models, metrics and edge cases (sparse / volatile / short / zero)."""
import numpy as np
import pandas as pd
import pytest

from app.forecast import MODELS, backtest, build_series, forecast_series, metrics


def series(values, start="2026-01-01"):
    return pd.Series(np.asarray(values, float), index=pd.date_range(start, periods=len(values), freq="D"))


def test_metrics_known_values():
    m = metrics(np.array([10, 0, 20]), np.array([12, 1, 15]))
    assert m["mae"] == pytest.approx((2 + 1 + 5) / 3, abs=1e-3)
    assert m["wape"] == pytest.approx(100 * 8 / 30, abs=0.01)
    assert m["mape"] == pytest.approx(100 * (0.2 + 0.25) / 2, abs=0.01)  # zero actual excluded
    assert m["bias_pct"] == pytest.approx(100 * (-2) / 30, abs=0.01)


def test_metrics_all_zero_actuals():
    m = metrics(np.zeros(5), np.ones(5))
    assert m["mape"] is None and m["wape"] is None


@pytest.mark.parametrize("name", list(MODELS))
def test_every_model_returns_horizon_non_negative(name):
    y = np.abs(np.random.default_rng(1).normal(10, 3, 200))
    f = MODELS[name](y, 14)
    assert len(f) == 14 and (f >= 0).all()


def test_seasonal_pattern_is_learned():
    pattern = [10, 10, 10, 10, 10, 30, 30]
    y = series(pattern * 30, start="2026-01-05")  # a Monday, so the 30s fall on Sat/Sun
    res = forecast_series(y, horizon=14)
    assert res.backtest.iloc[0]["wape"] < 5
    fc = res.forecast["forecast"].values
    assert fc[res.forecast["date"].dt.dayofweek.values >= 5].mean() > 2 * fc[res.forecast["date"].dt.dayofweek.values < 5].mean()


def test_best_model_beats_naive_on_real_series(db):
    res = forecast_series(build_series(db.sales(), "S001", "P001"))
    naive = res.backtest.set_index("model").loc["naive", "wape"]
    chosen = res.backtest.set_index("model").loc[res.model, "wape"]
    assert chosen <= naive


def test_interval_contains_point_forecast(db):
    res = forecast_series(build_series(db.sales(), "S002", "P003"))
    f = res.forecast
    assert (f["lower_80"] <= f["forecast"] + 1e-9).all() and (f["upper_80"] >= f["forecast"] - 1e-9).all()


def test_sparse_series_warning_and_no_zero_model():
    rng = np.random.default_rng(3)
    y = series((rng.random(300) < 0.2) * rng.integers(1, 4, 300))
    res = forecast_series(y)
    assert any("Sparse" in n for n in res.notes)
    assert res.model not in ("naive", "seasonal_naive")
    assert res.forecast["forecast"].sum() > 0


def test_volatile_series_warning():
    rng = np.random.default_rng(4)
    y = series(rng.lognormal(1, 1.5, 300))
    assert any("Volatile" in n for n in forecast_series(y).notes)


def test_short_history_still_forecasts():
    y = series([5, 6, 7, 5, 6, 8, 9] * 4)
    res = forecast_series(y, horizon=7)
    assert len(res.forecast) == 7
    assert any("Short history" in n or "Not enough history" in n for n in res.notes)


def test_all_zero_history():
    res = forecast_series(series([0] * 100))
    assert res.model == "zero" and res.forecast["forecast"].sum() == 0


def test_empty_series_raises():
    with pytest.raises(ValueError):
        forecast_series(pd.Series(dtype=float))


def test_backtest_does_not_peek_into_future():
    # A series that jumps only in the very last 28 days: no model trained before the jump can know it
    y = series([10] * 300 + [100] * 28)
    table, _ = backtest(y, horizon=28, folds=1)
    assert (table["bias_pct"] < -50).all()


def test_build_series_fills_missing_days(db):
    s = build_series(db.sales(), "S001", "P010")
    assert len(s) == 365 and s.index.is_monotonic_increasing
