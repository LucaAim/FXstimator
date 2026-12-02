"""Plain-language verdicts follow the numbers they are built from."""

from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from fxcost.analytics.forecastability import AR1, MOMENTUM, RANDOM_WALK
from fxcost.analytics.splitting import LUMP_RANDOM, split_outcomes, summarise_outcomes
from fxcost.domain.costs import CostBreakdown
from fxcost.insights import (
    cost_verdict,
    eur,
    forecast_verdict,
    split_verdict,
    weekend_verdict,
)

D = Decimal


def test_eur_format() -> None:
    assert eur(1398.4) == "€1,398"
    assert eur(-1398.4) == "−€1,398"
    assert eur(D("7.5"), decimals=2) == "€7.50"


def test_cost_verdict_ranks_and_names_driver() -> None:
    costs = {
        "bank": CostBreakdown(markup_eur=D(1200)),
        "fintech": CostBreakdown(plan_eur=D(120)),
    }
    labels = {"bank": "Bank card", "fintech": "Fintech"}
    v = cost_verdict(costs, labels, D(60_000))
    assert v.headline == "Fintech is cheapest for you: €120 a year."
    assert "saves €1,080 a year, about €90 a month" in v.detail
    assert "2.0% of the €60,000" in v.detail
    assert "All of Bank card's cost is the markup hidden" in v.detail
    assert v.key_number == "€1,080"


def test_cost_verdict_single_and_tie() -> None:
    one = cost_verdict({"a": CostBreakdown(fixed_eur=D(12))}, {"a": "A"}, D(1200))
    assert one.headline == "A would cost you €12 a year."
    assert "1.0%" in one.detail and "fixed fees" in one.detail
    tie = cost_verdict({"a": CostBreakdown(), "b": CostBreakdown()}, {"a": "A", "b": "B"}, D(1000))
    assert "cost the same" in tie.headline
    joint = cost_verdict(
        {
            "a": CostBreakdown(),
            "b": CostBreakdown(),
            "c": CostBreakdown(markup_eur=D(60), fixed_eur=D(40)),
        },
        {"a": "A", "b": "B", "c": "C"},
        D(1000),
    )
    assert joint.headline == "A and B are joint cheapest for you: €0 a year."
    assert "from C to A or B" in joint.detail
    assert "Most of C's cost (60%) is the markup" in joint.detail
    with pytest.raises(ValueError, match="at least one"):
        cost_verdict({}, {}, D(1))


def test_split_verdict_on_random_walk(random_walk_rates: pd.Series) -> None:
    summary = summarise_outcomes(split_outcomes(random_walk_rates, (12,), 20))
    v = split_verdict(summary, 12, 50_000)
    assert "protects you from a bad day" in v.headline
    assert "1 in 20" in v.detail and "€50,000 in one go loses" in v.detail
    assert v.key_label == "less lost in a bad month"
    assert not v.key_number.startswith("−")


def test_split_verdict_no_help() -> None:
    summary = pd.DataFrame(
        {
            "strategy": [LUMP_RANDOM, "4 tranches"],
            "mean_pct": [0.0, 0.0],
            "p5_pct": [-1.0, -1.0],
            "worst_pct": [-2.0, -2.0],
        }
    )
    assert "doesn't reduce your risk" in split_verdict(summary, 4, 1000).headline
    summary.loc[1, ["mean_pct", "p5_pct"]] = [0.5, 1.0]
    v = split_verdict(summary, 4, 1000)
    assert "0.50 points better" in v.headline and "still gains €10" in v.detail


def test_weekend_verdict_known_answer() -> None:
    idx = pd.bdate_range("2020-01-06", periods=200)
    log_ret = np.where(idx.dayofweek == 0, 0.02, 0.001)  # every Monday jumps 2%
    rates = pd.Series(np.exp(np.cumsum(log_ret)), index=idx)
    v = weekend_verdict(rates, 0.01, surcharge_pct=1.0, surcharge_label="Fintech")
    assert v.headline == "Weekends are much riskier than weekdays."
    assert "over 100% of weekends, versus 0% of weekdays" in v.detail
    assert "Fintech's 1% weekend fee exceeds the actual move 0% of the time" in v.detail
    assert v.key_number == "20.0×"


def test_weekend_verdict_calm_weekends(random_walk_rates: pd.Series) -> None:
    v = weekend_verdict(random_walk_rates, 0.01, surcharge_pct=5.0)
    assert v.headline == "Weekends are only slightly riskier than weekdays."
    assert "A 5% weekend fee exceeds the actual move 100%" in v.detail
    assert "fee" not in weekend_verdict(random_walk_rates).detail


def results(momentum_ratio: float, pvalue: float) -> pd.DataFrame:
    rows = [(h, RANDOM_WALK, 1.0, 1.0) for h in (1, 20)] + [
        (1, AR1, 1.001, 0.5),
        (20, MOMENTUM, momentum_ratio, pvalue),
    ]
    return pd.DataFrame(rows, columns=["horizon_days", "model", "rmse_vs_rw", "dm_pvalue"])


def test_forecast_verdict() -> None:
    honest = forecast_verdict(results(1.39, 0.001))
    assert honest.headline.startswith("Nobody can predict the rate")
    assert "39% less accurate over 20 days" in honest.detail
    assert honest.key_number == "0 of 2"
    lucky = forecast_verdict(results(0.95, 0.01))
    assert "only slightly" in lucky.headline
    assert lucky.key_number == "1 of 2"
    assert "5% more accurate" in lucky.detail


def test_forecast_verdict_in_euros() -> None:
    frame = results(1.39, 0.001)
    frame["rmse_pct"] = [0.5, 2.5, 0.5, 3.5]
    v = forecast_verdict(frame, amount_eur=10_000)
    assert v.key_number == "±€250"
    assert v.key_label == "typical swing while you wait 20 days"
    assert "about 2.5% away from today's, up or down: ±€250 on €10,000" in v.detail
    assert "39% less accurate" in v.detail
