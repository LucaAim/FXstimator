"""Shared fixtures: config objects, synthetic series and the committed data sample."""

import shutil
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from fxcost.config_loader import load_personas, load_providers
from fxcost.domain.models import Conversion, FeeSchedule, Persona, Provider
from fxcost.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


@pytest.fixture
def config_dir() -> Path:
    return ROOT / "config"


@pytest.fixture
def providers(config_dir: Path) -> dict[str, Provider]:
    return load_providers(config_dir)


@pytest.fixture
def personas(config_dir: Path) -> dict[str, Persona]:
    return load_personas(config_dir)


def fees(**changes: str) -> FeeSchedule:
    base = {
        "markup_pct": "0",
        "weekend_surcharge_pct": "0",
        "fixed_fee_eur": "0",
        "monthly_allowance_eur": "0",
        "over_allowance_markup_pct": "0",
        "plan_fee_eur_month": "0",
    }
    base.update(changes)
    return FeeSchedule.model_validate(base)


def conv(day: date, amount: str, *, closure: bool = False) -> Conversion:
    return Conversion(on=day, amount_eur=Decimal(amount), quote="USD", in_closure=closure)


def business_days(start: str, n: int) -> pd.DatetimeIndex:
    return pd.bdate_range(start, periods=n)


@pytest.fixture
def constant_rates() -> pd.Series:
    return pd.Series(1.1, index=business_days("2020-01-01", 400))


@pytest.fixture
def random_walk_rates() -> pd.Series:
    rng = np.random.default_rng(7)
    log_ret = rng.normal(0, 0.005, 1500)
    return pd.Series(1.1 * np.exp(np.cumsum(log_ret)), index=business_days("2010-01-01", 1500))


@pytest.fixture
def fixture_data_dir(tmp_path: Path) -> Path:
    """A writable copy of the committed raw sample + manifest."""
    target = tmp_path / "data"
    shutil.copytree(FIXTURES / "data", target)
    return target


@pytest.fixture
def fixture_settings(fixture_data_dir: Path, tmp_path: Path) -> Settings:
    return Settings(
        data_dir=fixture_data_dir,
        config_dir=ROOT / "config",
        reports_dir=tmp_path / "reports",
        fixtures_dir=FIXTURES / "data",
        demo_dir=tmp_path / ".demo",
        snapshot_path=tmp_path / "snapshot.parquet",
    )


def daterange(start: date, days: int) -> list[date]:
    return [start + timedelta(days=i) for i in range(days)]
