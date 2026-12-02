"""Each validation check passes on the fixture and fails on a deliberately broken copy."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from fxcost.data.build import build
from fxcost.data.store import rates_wide, read_panel, series
from fxcost.data.validate import (
    check_coverage,
    check_plausibility,
    check_reconciliation,
    check_schema,
    check_unique,
    coverage_table,
    validate_panel,
)

QUOTES = ["USD", "GBP", "CHF", "JPY"]
OPTS = {"anomaly_threshold": 0.10, "rel_tol": 1e-4, "min_share": 0.999}


@pytest.fixture
def panel(fixture_data_dir: Path) -> pd.DataFrame:
    result = build(fixture_data_dir, fixture_data_dir / "manifest.json", QUOTES, 0.10)
    return read_panel(result.fx_rates_path)


def test_fixture_passes_everything(panel: pd.DataFrame) -> None:
    report = validate_panel(panel, QUOTES, **OPTS)
    assert report.passed, report.failures()
    assert report.reconciliation["share_within_tol"] >= 0.999
    assert set(report.coverage["quote"]) == set(QUOTES)


def test_schema_fails_on_bad_rate(panel: pd.DataFrame) -> None:
    broken = panel.copy()
    broken.loc[0, "rate"] = np.inf
    assert not check_schema(broken, QUOTES).passed
    broken.loc[1, "quote"] = "XXX"
    assert not check_schema(broken, QUOTES).passed


def test_uniqueness_fails_on_duplicate(panel: pd.DataFrame) -> None:
    assert not check_unique(pd.concat([panel, panel.head(1)])).passed


def test_plausibility_flags_but_keeps(panel: pd.DataFrame) -> None:
    broken = panel.copy()
    broken.loc[10, "rate"] = broken.loc[10, "rate"] * 1.5
    result, flagged = check_plausibility(broken, 0.10)
    assert result.passed and len(flagged) == 2  # the jump up and back down
    assert len(broken) == len(panel)


def test_reconciliation_fails_when_sources_disagree(panel: pd.DataFrame) -> None:
    broken = panel.copy()
    ecb = broken["source"] == "ecb"
    broken.loc[ecb, "rate"] = broken.loc[ecb, "rate"] * 1.01
    result, _ = check_reconciliation(broken, 1e-4, 0.999)
    assert not result.passed
    only_bdi, _ = check_reconciliation(panel[panel["source"] == "bdi"], 1e-4, 0.999)
    assert not only_bdi.passed and "no overlapping" in only_bdi.detail


def test_coverage_fails_on_missing_currency(panel: pd.DataFrame) -> None:
    coverage = coverage_table(panel[panel["quote"] != "JPY"])
    result = check_coverage(coverage, QUOTES)
    assert not result.passed and "JPY" in result.detail
    assert not validate_panel(panel[panel["quote"] != "JPY"], QUOTES, **OPTS).passed


def test_store_helpers(panel: pd.DataFrame, fixture_data_dir: Path) -> None:
    wide = rates_wide(panel)
    assert list(wide.columns) == sorted(QUOTES)
    assert series(panel, "USD").index.is_monotonic_increasing
    with pytest.raises(KeyError):
        series(panel, "XXX")
    with pytest.raises(FileNotFoundError, match="make build"):
        read_panel(fixture_data_dir / "nope.parquet")
