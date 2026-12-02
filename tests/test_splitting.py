"""Lump sum vs tranches on synthetic series."""

import numpy as np
import pandas as pd
import pytest

from fxcost.analytics.splitting import (
    LUMP_RANDOM,
    interpret,
    split_outcomes,
    strategy_label,
    summarise_outcomes,
    tail_narrowing,
    tranche_offsets,
)


def test_offsets() -> None:
    assert list(tranche_offsets(4, 20)) == [2, 7, 12, 17]
    assert list(tranche_offsets(1, 20)) == [10]
    assert list(tranche_offsets(20, 20)) == list(range(20))
    with pytest.raises(ValueError, match="cannot fit"):
        tranche_offsets(30, 20)
    with pytest.raises(ValueError, match=">= 1"):
        tranche_offsets(0, 20)


def test_constant_rates_no_difference(constant_rates: pd.Series) -> None:
    summary = summarise_outcomes(split_outcomes(constant_rates, (2, 4), 20))
    assert np.allclose(summary[["mean_pct", "std_pct", "worst_pct"]].to_numpy(), 0)


def test_linear_trend_known_answer() -> None:
    idx = pd.bdate_range("2020-01-01", periods=50)
    rates = pd.Series(1 + 0.01 * np.arange(50), index=idx)
    out = split_outcomes(rates, (2,), 4)
    first = out[(out["strategy"] == strategy_label(2))].iloc[0]
    # tranches at days 1 and 3: mean(1.01, 1.03) / 1.00 - 1 = 2%
    assert first["outcome_pct"] == pytest.approx(2.0)


def test_splitting_narrows_tail(random_walk_rates: pd.Series) -> None:
    summary = summarise_outcomes(split_outcomes(random_walk_rates, (2, 4, 12), 20))
    by = summary.set_index("strategy")
    stds = [by.loc[s, "std_pct"] for s in (LUMP_RANDOM, *(strategy_label(n) for n in (2, 4, 12)))]
    assert stds == sorted(stds, reverse=True)  # more tranches, narrower outcomes
    assert tail_narrowing(summary, 12) > 0
    assert abs(by.loc[strategy_label(12), "mean_pct"] - by.loc[LUMP_RANDOM, "mean_pct"]) < 0.2
    text = interpret(summary, 12, 50_000)
    assert "12 tranches" in text and "€50,000" in text


def test_step_and_short_series(random_walk_rates: pd.Series) -> None:
    every_20 = split_outcomes(random_walk_rates, (4,), 20, step=20)
    tranche_starts = every_20.loc[every_20["strategy"] == strategy_label(4), "start"]
    assert tranche_starts.diff().dropna().min() >= pd.Timedelta(days=20)
    short = split_outcomes(random_walk_rates.iloc[:5], (2,), 20)
    assert short.empty
