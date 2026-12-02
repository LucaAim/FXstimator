"""Closure (weekend) risk on synthetic series with known answers."""

import numpy as np
import pandas as pd
import pytest

from fxcost.analytics.closures import (
    CLOSURE,
    ORDINARY,
    closure_ratio,
    closure_stats,
    closure_table,
    gap_returns,
    summarise,
)


def test_constant_series_has_zero_risk(constant_rates: pd.Series) -> None:
    stats = closure_stats(constant_rates).set_index("kind")
    assert stats.loc[CLOSURE, "mean_abs"] == 0
    assert stats.loc[ORDINARY, "share_gt_1%"] == 0


def test_gaps_classified_from_data() -> None:
    idx = pd.to_datetime(
        ["2020-01-02", "2020-01-03", "2020-01-06", "2020-01-07"]
    )  # Thu Fri Mon Tue
    returns = gap_returns(pd.Series([1.0, 1.0, 1.1, 1.1], index=idx))
    assert list(returns["kind"]) == [ORDINARY, CLOSURE, ORDINARY]
    assert list(returns["gap_days"]) == [1, 3, 1]
    assert returns["log_ret"].iloc[1] == pytest.approx(np.log(1.1))


def test_closure_moves_detected() -> None:
    idx = pd.bdate_range("2020-01-01", periods=300)
    rates = np.ones(300)
    for i in range(1, 300):  # 2% jump every Monday, flat otherwise
        rates[i] = rates[i - 1] * (1.02 if idx[i].weekday() == 0 else 1.0)
    stats = closure_stats(pd.Series(rates, index=idx)).set_index("kind")
    assert stats.loc[CLOSURE, "share_gt_1%"] == 1.0
    assert stats.loc[ORDINARY, "mean_abs"] == 0


def test_table_and_ratio(random_walk_rates: pd.Series) -> None:
    wide = pd.DataFrame({"USD": random_walk_rates, "GBP": random_walk_rates * 0.9})
    table = closure_table(wide)
    assert set(table["quote"]) == {"USD", "GBP"} and len(table) == 4
    usd = table[table["quote"] == "USD"]
    assert closure_ratio(usd) == pytest.approx(1.0, abs=0.2)  # synthetic: no weekend effect


def test_summarise_empty() -> None:
    out = summarise(np.array([]), (0.01,))
    assert out["n"] == 0 and np.isnan(out["mean_abs"])
    assert summarise(np.array([0.5]), (0.01,))["std"] == 0.0
