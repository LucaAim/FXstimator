"""Closure ("weekend") risk: last fixing before a closure -> first fixing after it.

No weekend data exists; a closure is any gap of more than one calendar day between
consecutive fixings (weekends and holidays).
"""

from collections.abc import Sequence

import numpy as np
import pandas as pd

ORDINARY = "ordinary day"
CLOSURE = "closure"
PERCENTILES = (95, 99)


def gap_returns(rates: pd.Series) -> pd.DataFrame:
    """Log return and calendar gap (days) for each fixing vs the previous one."""
    ordered = rates.sort_index()
    dates = pd.DatetimeIndex(ordered.index)
    log_rate = np.log(ordered.to_numpy(dtype=float))
    frame = pd.DataFrame(
        {
            "date": dates[1:],
            "gap_days": (dates[1:] - dates[:-1]).days,
            "log_ret": np.diff(log_rate),
        }
    )
    frame["kind"] = np.where(frame["gap_days"] > 1, CLOSURE, ORDINARY)
    return frame


def summarise(log_ret: np.ndarray, thresholds: Sequence[float]) -> dict[str, float]:
    """Mean |r|, std, tail percentiles of |r| and share of large moves."""
    abs_ret = np.abs(log_ret)
    if abs_ret.size == 0:
        nan = float("nan")
        out = {"n": 0.0, "mean_abs": nan, "std": nan}
        out.update({f"p{p}_abs": nan for p in PERCENTILES})
        out.update({f"share_gt_{t:.0%}": nan for t in thresholds})
        return out
    out = {
        "n": float(abs_ret.size),
        "mean_abs": float(abs_ret.mean()),
        "std": float(log_ret.std(ddof=1)) if abs_ret.size > 1 else 0.0,
    }
    for p in PERCENTILES:
        out[f"p{p}_abs"] = float(np.percentile(abs_ret, p))
    for t in thresholds:
        out[f"share_gt_{t:.0%}"] = float((abs_ret > t).mean())
    return out


def closure_stats(rates: pd.Series, thresholds: Sequence[float] = (0.01, 0.02)) -> pd.DataFrame:
    """One row per kind (ordinary day vs closure) with the distribution summary."""
    returns = gap_returns(rates)
    rows = []
    for kind in (ORDINARY, CLOSURE):
        values = returns.loc[returns["kind"] == kind, "log_ret"].to_numpy()
        rows.append({"kind": kind, **summarise(values, thresholds)})
    return pd.DataFrame(rows)


def closure_table(
    wide_rates: pd.DataFrame, thresholds: Sequence[float] = (0.01, 0.02)
) -> pd.DataFrame:
    """Tidy table of closure stats for every currency column."""
    frames = []
    for quote in wide_rates.columns:
        stats = closure_stats(wide_rates[quote].dropna(), thresholds)
        stats.insert(0, "quote", quote)
        frames.append(stats)
    return pd.concat(frames, ignore_index=True)


def closure_ratio(stats: pd.DataFrame) -> float:
    """How many times larger the mean |move| is over closures than on ordinary days."""
    by_kind = stats.set_index("kind")["mean_abs"]
    return float(by_kind[CLOSURE] / by_kind[ORDINARY])


def closure_share_above(stats: pd.DataFrame, threshold: float) -> float:
    """Share of closures with a move larger than `threshold`."""
    column = stats.loc[stats["kind"] == CLOSURE, f"share_gt_{threshold:.0%}"]
    return float(column.to_numpy(dtype=float)[0])
