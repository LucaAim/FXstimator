"""Forecast evaluation: no look-ahead, known answers on synthetic data."""

import numpy as np
import pandas as pd
import pytest

from fxcost.analytics.forecastability import (
    AR1,
    MOMENTUM,
    RANDOM_WALK,
    beats_random_walk,
    conclusion,
    daily_log_returns,
    diebold_mariano,
    evaluate,
    forecast_ar1,
    make_momentum,
    newey_west_variance,
    targets,
)


def test_targets_are_future_cumulative_returns() -> None:
    log_ret = np.array([np.nan, 0.1, 0.2, 0.3, 0.4])
    assert targets(log_ret, np.array([1]), 2) == pytest.approx([0.5])


def test_ar1_recovers_coefficient() -> None:
    rng = np.random.default_rng(1)
    r = np.zeros(5000)
    for i in range(1, 5000):
        r[i] = 0.5 * r[i - 1] + rng.normal(0, 0.01)
    log_ret = np.concatenate([[np.nan], r])
    origin = np.array([4999])
    one_step = forecast_ar1(log_ret, 1, origin)[0]
    assert one_step == pytest.approx(0.5 * log_ret[4999], abs=0.002)


def test_ar1_has_no_look_ahead() -> None:
    rng = np.random.default_rng(2)
    log_ret = np.concatenate([[np.nan], rng.normal(0, 0.01, 600)])
    origins = np.arange(300, 400)
    before = forecast_ar1(log_ret, 5, origins)
    tampered = log_ret.copy()
    tampered[401:] = 1.0  # change the future only
    assert np.array_equal(before, forecast_ar1(tampered, 5, origins))


def test_momentum_extrapolates_trend() -> None:
    log_ret = np.concatenate([[np.nan], np.full(100, 0.001)])
    assert make_momentum(20)(log_ret, 5, np.array([50]))[0] == pytest.approx(0.005)


def test_random_walk_not_beaten_on_random_walk(random_walk_rates: pd.Series) -> None:
    results = evaluate(random_walk_rates, (1, 20), min_train=250)
    assert set(results["model"]) == {RANDOM_WALK, AR1, MOMENTUM}
    assert beats_random_walk(results).empty
    assert conclusion(results).startswith("No model beats")
    rw = results[results["model"] == RANDOM_WALK]
    assert (rw["rmse_vs_rw"] == 1).all()


def test_trending_series_is_predictable() -> None:
    rng = np.random.default_rng(3)
    log_ret = 0.002 + rng.normal(0, 0.0005, 1500)
    rates = pd.Series(np.exp(np.cumsum(log_ret)), index=pd.bdate_range("2010-01-01", periods=1500))
    results = evaluate(rates, (20,), min_train=250)
    assert not beats_random_walk(results).empty
    assert "beat the random walk" in conclusion(results)


def test_dm_and_hac_edge_cases() -> None:
    assert diebold_mariano(np.zeros(10), np.zeros(10), 1) == (0.0, 1.0)
    assert newey_west_variance(np.array([1.0, -1.0, 1.0, -1.0]), 1) >= 0
    stat, p = diebold_mariano(np.full(100, 0.1), np.full(100, 0.2) + np.linspace(0, 0.01, 100), 1)
    assert stat < 0 and p < 0.05


def test_short_series_gives_empty() -> None:
    rates = pd.Series([1.0, 1.1, 1.2], index=pd.bdate_range("2020-01-01", periods=3))
    assert evaluate(rates, (1,), min_train=250).empty
    assert np.isnan(daily_log_returns(rates)[0])
