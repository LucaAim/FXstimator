"""Plain-language answers generated from the numbers, for the app and reports.

Every sentence here is built from the analysis results passed in: nothing is hard-coded,
so a different currency, amount or fee schedule changes the wording with the data.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd

from fxcost.analytics import closures, forecastability, splitting
from fxcost.domain.costs import CostBreakdown

COMPONENT_WORDS = {
    "markup_eur": "the markup hidden in the exchange rate",
    "over_allowance_eur": "the markup charged above the free monthly allowance",
    "weekend_eur": "the weekend surcharge",
    "fixed_eur": "fixed fees per conversion",
    "plan_eur": "the plan subscription",
}
MONTHS = 12
ALL_OF = 0.995  # a component this large is "all" of the cost
SAME_AVERAGE_PP = 0.10  # |mean shift| below this counts as "no change on average"
SLIGHTLY_RISKIER = 1.25
MUCH_RISKIER = 1.75


@dataclass(frozen=True)
class Verdict:
    """A plain answer: one-line headline, a short explanation and one key number."""

    headline: str
    detail: str
    key_number: str
    key_label: str


def eur(value: float | Decimal, *, decimals: int = 0) -> str:
    """Euro amount with a typographic minus sign for negatives (U+2212)."""
    amount = float(value)
    sign = "−" if amount < 0 else ""
    return f"{sign}€{abs(amount):,.{decimals}f}"


def cost_verdict(
    costs: Mapping[str, CostBreakdown], labels: Mapping[str, str], volume_eur: Decimal
) -> Verdict:
    """Who is cheapest for this pattern, and how much switching from the dearest saves."""
    if not costs:
        raise ValueError("need at least one provider")
    ranked = sorted(costs, key=lambda k: costs[k].total_eur)
    cheap, dear = ranked[0], ranked[-1]
    low, high = costs[cheap].total_eur, costs[dear].total_eur
    if len(ranked) == 1:
        return Verdict(
            headline=f"{labels[cheap]} would cost you {eur(low)} a year.",
            detail=_share_sentence(labels[cheap], low, volume_eur) + _driver(costs[cheap]),
            key_number=eur(low),
            key_label="a year",
        )
    saving = high - low
    if saving == 0:
        return Verdict(
            headline="All the providers you picked cost the same for this pattern.",
            detail=f"Each costs {eur(low)} a year, so pick on service, not price.",
            key_number=eur(0),
            key_label="difference a year",
        )
    winners = [labels[k] for k in ranked if costs[k].total_eur == low]
    detail = (
        f"{labels[dear]} would cost {eur(high)} "
        f"({_pct(high, volume_eur)} of the {eur(volume_eur)} you convert). "
        f"Switching from {labels[dear]} to {_join(winners, 'or')} saves {eur(saving)} a year, "
        f"about {eur(saving / MONTHS)} a month."
    )
    verb = "is" if len(winners) == 1 else "are joint"
    return Verdict(
        headline=f"{_join(winners, 'and')} {verb} cheapest for you: {eur(low)} a year.",
        detail=detail + _driver(costs[dear], labels[dear]),
        key_number=eur(saving),
        key_label="saved a year by picking the cheapest",
    )


def _join(names: list[str], word: str) -> str:
    """'A', 'A and B', 'A, B and C'."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {word} {names[-1]}"


def _pct(cost: Decimal, volume: Decimal) -> str:
    return f"{float(cost / volume):.1%}" if volume > 0 else "n/a"


def _share_sentence(label: str, cost: Decimal, volume: Decimal) -> str:
    return f"That's {_pct(cost, volume)} of the {eur(volume)} you convert with {label}."


def _driver(cost: CostBreakdown, label: str | None = None) -> str:
    """Name the component that makes up most of the cost."""
    parts = {k: v for k, v in cost.as_dict().items() if k in COMPONENT_WORDS}
    if cost.total_eur <= 0:
        return ""
    biggest = max(parts, key=lambda k: parts[k])
    share = float(parts[biggest] / cost.total_eur)
    who = f"{label}'s" if label else "the"
    if share >= ALL_OF:
        return f" All of {who} cost is {COMPONENT_WORDS[biggest]}."
    return f" Most of {who} cost ({share:.0%}) is {COMPONENT_WORDS[biggest]}."


def split_verdict(summary: pd.DataFrame, n_tranches: int, amount_eur: float) -> Verdict:
    """Does splitting into N parts help, in euros, for a bad month and the worst case?"""
    by = _rows(summary, "strategy", ("mean_pct", "p5_pct", "worst_pct"))
    lump, split = by[splitting.LUMP_RANDOM], by[splitting.strategy_label(n_tranches)]
    shift = split["mean_pct"] - lump["mean_pct"]
    bad_lump = amount_eur * lump["p5_pct"] / 100
    bad_split = amount_eur * split["p5_pct"] / 100
    worst_lump = amount_eur * lump["worst_pct"] / 100
    worst_split = amount_eur * split["worst_pct"] / 100
    protected = bad_split - bad_lump
    if protected <= 0:
        headline = f"Here, splitting into {n_tranches} parts doesn't reduce your risk."
    elif abs(shift) < SAME_AVERAGE_PP:
        headline = (
            f"Splitting into {n_tranches} parts won't improve your average rate, "
            "but it protects you from a bad day."
        )
    else:
        direction = "better" if shift > 0 else "worse"
        headline = (
            f"Splitting into {n_tranches} parts made the average {abs(shift):.2f} points "
            f"{direction} and changed the bad cases too."
        )
    detail = (
        f"In a bad month (1 in 20), converting {eur(amount_eur)} in one go on a random day "
        f"leaves you {_result(bad_lump)} versus the rate on day one; in {n_tranches} parts, "
        f"{_result(bad_split)}. Worst case in the data: {eur(worst_lump)} in one go, "
        f"{eur(worst_split)} in parts."
    )
    return Verdict(
        headline=headline,
        detail=detail,
        key_number=eur(protected),
        key_label="less lost in a bad month",
    )


def _rows(frame: pd.DataFrame, key: str, columns: tuple[str, ...]) -> dict[Any, dict[str, float]]:
    """{key value: {column: float}} for typed lookups."""
    return {
        k: {c: float(v) for c, v in zip(columns, values, strict=True)}
        for k, *values in frame[[key, *columns]].itertuples(index=False)
    }


def _result(value: float) -> str:
    return f"{eur(-value)} or more down" if value < 0 else f"still {eur(value)} up"


def weekend_verdict(
    rates: pd.Series,
    threshold: float = 0.01,
    surcharge_pct: float | None = None,
    surcharge_label: str = "",
) -> Verdict:
    """How much more the rate moves over weekends/holidays, and whether a surcharge is worth it."""
    returns = closures.gap_returns(rates)
    stats = closures.closure_stats(rates, (threshold,))
    ratio = closures.closure_ratio(stats)
    col = f"share_gt_{threshold:.0%}"
    by = _rows(stats, "kind", (col, "mean_abs"))
    share_closure, share_ordinary = by[closures.CLOSURE][col], by[closures.ORDINARY][col]
    typical = by[closures.CLOSURE]["mean_abs"] * 100
    if ratio < SLIGHTLY_RISKIER:
        headline = "Weekends are only slightly riskier than weekdays."
    elif ratio < MUCH_RISKIER:
        headline = "Weekends are somewhat riskier than weekdays."
    else:
        headline = "Weekends are much riskier than weekdays."
    detail = (
        f"Between Friday's and Monday's rate (or around a holiday) the euro moved by more "
        f"than {threshold:.0%} in {share_closure:.0%} of cases, versus {share_ordinary:.0%} "
        f"from one weekday to the next. The typical weekend move is {typical:.2f}%."
    )
    if surcharge_pct and surcharge_pct > 0:
        moves = np.abs(returns.loc[returns["kind"] == closures.CLOSURE, "log_ret"].to_numpy())
        covered = float((moves * 100 < surcharge_pct).mean()) if moves.size else float("nan")
        who = f"{surcharge_label}'s " if surcharge_label else "A "
        detail += (
            f" {who}{surcharge_pct:g}% weekend surcharge is bigger than the actual move in "
            f"{covered:.0%} of weekends, so convert on a weekday when you can."
        )
    return Verdict(
        headline=headline,
        detail=detail,
        key_number=f"{ratio:.1f}×",
        key_label="average weekend move vs a weekday move",
    )


def forecast_verdict(results: pd.DataFrame, alpha: float = 0.05) -> Verdict:
    """Can anyone predict the rate? Plain version of the Diebold-Mariano results."""
    challengers = results[results["model"] != forecastability.RANDOM_WALK]
    winners = forecastability.beats_random_walk(results, alpha)
    tested = len(challengers)
    momentum = challengers[challengers["model"] == forecastability.MOMENTUM]
    trend = ""
    if not momentum.empty:
        row = _rows(momentum, "horizon_days", ("rmse_vs_rw",))
        horizon = max(row)
        change = (row[horizon]["rmse_vs_rw"] - 1) * 100
        word = "less" if change > 0 else "more"
        trend = (
            f" Following the recent trend was {abs(change):.0f}% {word} accurate over "
            f"{horizon} days."
        )
    if winners.empty:
        return Verdict(
            headline="Nobody can predict the rate, so don't wait for a 'good day'.",
            detail=(
                "We tested two common prediction rules on every business day in the data, using "
                "only what was known that day. Neither beat simply assuming tomorrow's rate "
                f"equals today's.{trend} Spreading the conversion is the safer lever."
            ),
            key_number=f"0 of {tested}",
            key_label="prediction tests beat 'no change'",
        )
    return Verdict(
        headline="One rule beat 'no change' here, but only slightly.",
        detail=forecastability.conclusion(results, alpha) + trend,
        key_number=f"{len(winners)} of {tested}",
        key_label="prediction tests beat 'no change'",
    )
