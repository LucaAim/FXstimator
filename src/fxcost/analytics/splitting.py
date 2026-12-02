"""Lump sum vs tranches (handoff §9.3).

For each start date t, every strategy is scored by the foreign currency it receives
relative to converting everything at t's fixing ("lump sum today"), in %:

* ``N tranches``: N equal parts, one in the middle of each of N equal slices of the next
  K business days.
* ``Lump sum, random day``: everything on one day of the window, each day equally likely.
  This is the timing risk of someone who converts once but can't pick the day.

Both have the same average timing (the middle of the window), so the comparison isolates
the effect of spreading. Start dates overlap, so outcomes are autocorrelated; we report
summary statistics, not p-values (see docs/methodology.md).
"""

from collections.abc import Sequence

import numpy as np
import numpy.typing as npt
import pandas as pd

LUMP_RANDOM = "Lump sum, random day"
QUANTILES = (5, 25, 50, 75, 95)
FloatArray = npt.NDArray[np.float64]


def tranche_offsets(n_tranches: int, window_days: int) -> npt.NDArray[np.int64]:
    """Offsets of N equal tranches, each centred in its 1/N slice of a K-day window."""
    if n_tranches < 1 or window_days < 1:
        raise ValueError("n_tranches and window_days must be >= 1")
    if n_tranches > window_days:
        raise ValueError(f"cannot fit {n_tranches} tranches in {window_days} business days")
    return np.floor((np.arange(n_tranches) + 0.5) * window_days / n_tranches).astype(np.int64)


def strategy_label(n_tranches: int) -> str:
    """Display name for a tranche strategy."""
    return f"{n_tranches} tranches"


def _windows(rates: FloatArray, window_days: int) -> FloatArray:
    """Matrix of rates[t + k] / rates[t] for k in 0..K-1, one row per start t."""
    if rates.size < window_days:
        return np.empty((0, window_days))
    view = np.lib.stride_tricks.sliding_window_view(rates, window_days)
    out: FloatArray = view / view[:, :1]
    return out


def split_outcomes(
    rates: pd.Series, tranches: Sequence[int], window_days: int, step: int = 1
) -> pd.DataFrame:
    """Long table (strategy, start, outcome_pct) for every start date, every `step` days."""
    ordered = rates.sort_index()
    rel_all = _windows(ordered.to_numpy(dtype=float), window_days)
    rel = rel_all[::step]
    starts = pd.DatetimeIndex(ordered.index[: len(rel_all)])[::step]
    frames = []
    for n in tranches:
        received = rel[:, tranche_offsets(n, window_days)].mean(axis=1)
        frames.append(
            pd.DataFrame(
                {
                    "strategy": strategy_label(n),
                    "start": starts,
                    "outcome_pct": (received - 1) * 100,
                }
            )
        )
    frames.append(
        pd.DataFrame(
            {
                "strategy": LUMP_RANDOM,
                "start": np.repeat(starts, window_days),
                "outcome_pct": (rel.ravel() - 1) * 100,
            }
        )
    )
    return pd.concat(frames, ignore_index=True)


def summarise_outcomes(outcomes: pd.DataFrame) -> pd.DataFrame:
    """Mean, std, quantiles, 5th percentile ("bad case") and worst case per strategy."""
    rows = []
    for strategy, grp in outcomes.groupby("strategy", sort=False):
        values = grp["outcome_pct"].to_numpy()
        row = {
            "strategy": strategy,
            "n": len(values),
            "mean_pct": float(values.mean()),
            "std_pct": float(values.std(ddof=1)) if len(values) > 1 else 0.0,
            "worst_pct": float(values.min()),
            "best_pct": float(values.max()),
        }
        row.update({f"p{q}_pct": float(np.percentile(values, q)) for q in QUANTILES})
        rows.append(row)
    return pd.DataFrame(rows)


def tail_narrowing(summary: pd.DataFrame, n_tranches: int) -> float:
    """How much less bad the 5th percentile is with N tranches than a random-day lump sum (pp)."""
    by = summary.set_index("strategy")["p5_pct"]
    return float(by[strategy_label(n_tranches)] - by[LUMP_RANDOM])


def interpret(summary: pd.DataFrame, n_tranches: int, amount_eur: float) -> str:
    """One plain sentence generated from the numbers."""
    by = summary.set_index("strategy")
    lump, split = by.loc[LUMP_RANDOM], by.loc[strategy_label(n_tranches)]
    shift = split["mean_pct"] - lump["mean_pct"]
    eur_lump = amount_eur * lump["p5_pct"] / 100
    eur_split = amount_eur * split["p5_pct"] / 100
    return (
        f"Splitting €{amount_eur:,.0f} into {n_tranches} tranches moves the average outcome by "
        f"{shift:+.2f} pp, while the bad case (5th percentile) goes from {lump['p5_pct']:+.2f}% "
        f"(€{eur_lump:+,.0f}) with one conversion on an unknown day to {split['p5_pct']:+.2f}% "
        f"(€{eur_split:+,.0f})."
    )
