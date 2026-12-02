"""Can anyone time the rate? Rolling-origin evaluation against a random walk (handoff §9.4).

At every origin t each model sees only fixings up to t (no look-ahead) and forecasts the
cumulative log return over the next h fixings. Forecast errors are compared with the
random walk ("tomorrow equals today") using RMSE, MAE and a Diebold-Mariano test with a
Newey-West variance (h - 1 lags, because h-step targets overlap).
"""

import math
from collections.abc import Callable, Sequence

import numpy as np
import pandas as pd

RANDOM_WALK = "Random walk"
AR1 = "AR(1)"
MOMENTUM = "Momentum"
PCT = 100.0

Forecaster = Callable[[np.ndarray, int, np.ndarray], np.ndarray]


def daily_log_returns(rates: pd.Series) -> np.ndarray:
    """r[i] = log(rate[i]) - log(rate[i-1]); r[0] is NaN so indices align with fixings."""
    log_rate = np.log(rates.sort_index().to_numpy(dtype=float))
    out: np.ndarray = np.concatenate([[np.nan], np.diff(log_rate)])
    return out


def targets(log_ret: np.ndarray, origins: np.ndarray, horizon: int) -> np.ndarray:
    """Realised cumulative log return from each origin over the next `horizon` fixings."""
    csum = np.nancumsum(log_ret)
    out: np.ndarray = csum[origins + horizon] - csum[origins]
    return out


def forecast_random_walk(log_ret: np.ndarray, horizon: int, origins: np.ndarray) -> np.ndarray:
    """No change expected."""
    return np.zeros(origins.size)


def forecast_ar1(log_ret: np.ndarray, horizon: int, origins: np.ndarray) -> np.ndarray:
    """AR(1) on daily returns, fitted by OLS on an expanding window ending at each origin."""
    x, y = np.nan_to_num(log_ret[1:-1]), np.nan_to_num(log_ret[2:])  # pair i: (r[i-1], r[i])
    sums = [np.concatenate([[0.0, 0.0], np.cumsum(v)]) for v in (x, y, x * x, x * y)]
    sx, sy, sxx, sxy = (s[origins] for s in sums)  # pairs with i <= origin
    n = (origins - 1).astype(float)
    var = sxx - sx * sx / n
    phi = np.where(var > 0, (sxy - sx * sy / n) / np.where(var > 0, var, 1.0), 0.0)
    const = (sy - phi * sx) / n
    step = log_ret[origins]
    total = np.zeros(origins.size)
    for _ in range(horizon):
        step = const + phi * step
        total += step
    return total


def make_momentum(lookback_days: int) -> Forecaster:
    """Momentum rule: the average daily return of the last `lookback_days` continues."""

    def forecast(log_ret: np.ndarray, horizon: int, origins: np.ndarray) -> np.ndarray:
        csum = np.nancumsum(log_ret)
        start = np.maximum(origins - lookback_days, 0)
        out: np.ndarray = (csum[origins] - csum[start]) / (origins - start) * horizon
        return out

    return forecast


def newey_west_variance(d: np.ndarray, lags: int) -> float:
    """Long-run variance of a series with Bartlett weights."""
    centred = d - d.mean()
    n = centred.size
    var = float(centred @ centred) / n
    for lag in range(1, lags + 1):
        cov = float(centred[lag:] @ centred[:-lag]) / n
        var += 2 * (1 - lag / (lags + 1)) * cov
    return var


def diebold_mariano(
    err_model: np.ndarray, err_bench: np.ndarray, horizon: int
) -> tuple[float, float]:
    """DM statistic (negative = model better) and two-sided normal p-value, squared-error loss."""
    d = err_model**2 - err_bench**2
    var = newey_west_variance(d, max(horizon - 1, 0))
    if var <= 0 or d.size < 2:
        return 0.0, 1.0
    stat = float(d.mean() / math.sqrt(var / d.size))
    return stat, math.erfc(abs(stat) / math.sqrt(2))


def evaluate(
    rates: pd.Series,
    horizons: Sequence[int] = (1, 20),
    min_train: int = 250,
    momentum_lookback: int = 20,
) -> pd.DataFrame:
    """RMSE/MAE (in % log return), ratios to the random walk and DM test per model and horizon."""
    log_ret = daily_log_returns(rates)
    models: dict[str, Forecaster] = {
        RANDOM_WALK: forecast_random_walk,
        AR1: forecast_ar1,
        MOMENTUM: make_momentum(momentum_lookback),
    }
    rows = []
    for h in horizons:
        origins = np.arange(min_train, log_ret.size - h)
        if origins.size < 2:
            continue
        actual = targets(log_ret, origins, h)
        bench_err = actual - forecast_random_walk(log_ret, h, origins)
        bench_rmse = float(np.sqrt(np.mean(bench_err**2)))
        bench_mae = float(np.mean(np.abs(bench_err)))
        for name, model in models.items():
            err = actual - model(log_ret, h, origins)
            rmse, mae = float(np.sqrt(np.mean(err**2))), float(np.mean(np.abs(err)))
            stat, p = (0.0, 1.0) if name == RANDOM_WALK else diebold_mariano(err, bench_err, h)
            rows.append(
                {
                    "horizon_days": h,
                    "model": name,
                    "n_forecasts": int(origins.size),
                    "rmse_pct": rmse * PCT,
                    "mae_pct": mae * PCT,
                    "rmse_vs_rw": rmse / bench_rmse if bench_rmse > 0 else 1.0,
                    "mae_vs_rw": mae / bench_mae if bench_mae > 0 else 1.0,
                    "dm_stat": stat,
                    "dm_pvalue": p,
                }
            )
    return pd.DataFrame(rows)


def beats_random_walk(results: pd.DataFrame, alpha: float = 0.05) -> pd.DataFrame:
    """Rows where a model has lower RMSE than the random walk and DM is significant."""
    challengers = results[results["model"] != RANDOM_WALK]
    return challengers[(challengers["rmse_vs_rw"] < 1) & (challengers["dm_pvalue"] < alpha)]


def conclusion(results: pd.DataFrame, alpha: float = 0.05) -> str:
    """The honest one-line answer."""
    winners = beats_random_walk(results, alpha)
    if winners.empty:
        return (
            "No model beats 'tomorrow's rate equals today's' with statistical significance. "
            "Nobody here can time the rate, so spreading the conversion is the safer lever."
        )
    names = ", ".join(sorted(set(winners["model"])))
    return (
        f"{names} beat the random walk at the {alpha:.0%} level in {len(winners)} case(s), "
        "but the gain is small; treat it as fragile, not as a trading signal."
    )
