"""The five data checks of handoff §4.5, returned as a report."""

from dataclasses import dataclass, field

import pandas as pd
import pandera.errors as pa_errors

from fxcost.data.build import find_anomalies
from fxcost.data.schemas import PRIMARY_KEY, fx_rates_schema

PRIMARY_SOURCE = "bdi"
CHECK_SOURCE = "ecb"


@dataclass(frozen=True)
class CheckResult:
    """Outcome of one check."""

    name: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class ValidationReport:
    """All check results plus the tables behind them."""

    checks: list[CheckResult]
    coverage: pd.DataFrame
    anomalies: pd.DataFrame
    reconciliation: dict[str, float] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        """True only if every check passed."""
        return all(c.passed for c in self.checks)

    def failures(self) -> list[CheckResult]:
        """Checks that failed."""
        return [c for c in self.checks if not c.passed]


def check_schema(panel: pd.DataFrame, quotes: list[str]) -> CheckResult:
    """Types, non-null, rate > 0 and finite, allowed currencies."""
    try:
        fx_rates_schema(quotes).validate(panel, lazy=True)
    except pa_errors.SchemaErrors as exc:
        n = len(exc.failure_cases)
        return CheckResult(
            "schema",
            False,
            f"{n} schema violations, e.g. {exc.failure_cases.head(3).to_dict('records')}",
        )
    return CheckResult("schema", True, f"{len(panel)} rows match the fx_rates schema")


def check_unique(panel: pd.DataFrame) -> CheckResult:
    """No duplicate (date, quote, source)."""
    dupes = int(panel.duplicated(PRIMARY_KEY).sum())
    return CheckResult("uniqueness", dupes == 0, f"{dupes} duplicate (date, quote, source) keys")


def check_plausibility(panel: pd.DataFrame, threshold: float) -> tuple[CheckResult, pd.DataFrame]:
    """Flag (never drop) daily |log return| above the threshold."""
    flagged = find_anomalies(panel, threshold)
    detail = (
        f"{len(flagged)} fixings flagged with |log return| > {threshold:.0%} "
        "(kept, listed in the data card)"
    )
    return CheckResult("plausibility", True, detail), flagged


def check_reconciliation(
    panel: pd.DataFrame, rel_tol: float, min_share: float
) -> tuple[CheckResult, dict[str, float]]:
    """On overlapping dates |bdi - ecb| / ecb < rel_tol for at least min_share of rows."""
    bdi = panel[panel["source"] == PRIMARY_SOURCE][["date", "quote", "rate"]]
    ecb = panel[panel["source"] == CHECK_SOURCE][["date", "quote", "rate"]]
    both = bdi.merge(ecb, on=["date", "quote"], suffixes=("_bdi", "_ecb"))
    if both.empty:
        return CheckResult("reconciliation", False, "no overlapping BdI/ECB rows to compare"), {}
    rel = (both["rate_bdi"] - both["rate_ecb"]).abs() / both["rate_ecb"]
    share = float((rel < rel_tol).mean())
    stats = {
        "overlap_rows": float(len(both)),
        "share_within_tol": share,
        "max_rel_diff": float(rel.max()),
    }
    passed = share >= min_share
    detail = (
        f"{share:.4%} of {len(both)} overlapping rows within {rel_tol:.2%} "
        f"(need >= {min_share:.1%}); max relative difference {rel.max():.2e}"
    )
    return CheckResult("reconciliation", passed, detail), stats


def coverage_table(panel: pd.DataFrame) -> pd.DataFrame:
    """First/last date, number of fixings and largest calendar gap per (source, quote)."""
    rows = []
    for (source, quote), grp in panel.groupby(["source", "quote"], sort=True):
        dates = grp["date"].sort_values()
        gap = dates.diff().dt.days.max()
        rows.append(
            {
                "source": source,
                "quote": quote,
                "first": dates.iloc[0].date(),
                "last": dates.iloc[-1].date(),
                "fixings": len(dates),
                "largest_gap_days": int(gap) if pd.notna(gap) else 0,
            }
        )
    return pd.DataFrame(rows)


def check_coverage(coverage: pd.DataFrame, quotes: list[str]) -> CheckResult:
    """Every configured currency is present in the primary source."""
    present = set(coverage.loc[coverage["source"] == PRIMARY_SOURCE, "quote"])
    missing = sorted(set(quotes) - present)
    if missing:
        return CheckResult("coverage", False, f"no {PRIMARY_SOURCE} data for {missing}")
    return CheckResult("coverage", True, f"all of {sorted(quotes)} present in {PRIMARY_SOURCE}")


def validate_panel(
    panel: pd.DataFrame,
    quotes: list[str],
    *,
    anomaly_threshold: float,
    rel_tol: float,
    min_share: float,
) -> ValidationReport:
    """Run all five checks."""
    plaus, anomalies = check_plausibility(panel, anomaly_threshold)
    recon, recon_stats = check_reconciliation(panel, rel_tol, min_share)
    coverage = coverage_table(panel)
    checks = [
        check_schema(panel, quotes),
        check_unique(panel),
        plaus,
        recon,
        check_coverage(coverage, quotes),
    ]
    return ValidationReport(checks, coverage, anomalies, recon_stats)
