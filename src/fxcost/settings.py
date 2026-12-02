"""Runtime settings and constants: paths, API URLs, thresholds and fee ranges."""

from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from pydantic_settings import BaseSettings, SettingsConfigDict


class FeeRange(NamedTuple):
    """Allowed range and UI step for one fee field."""

    min: Decimal
    max: Decimal
    step: Decimal
    help: str


# One source of truth for fee validation and app sliders (handoff §9.0).
FEE_RANGES: dict[str, FeeRange] = {
    "markup_pct": FeeRange(
        Decimal("0"),
        Decimal("10"),
        Decimal("0.05"),
        "% added over the reference rate on weekdays, within any allowance.",
    ),
    "weekend_surcharge_pct": FeeRange(
        Decimal("0"),
        Decimal("10"),
        Decimal("0.05"),
        "Extra % charged on conversions made while markets are closed.",
    ),
    "over_allowance_markup_pct": FeeRange(
        Decimal("0"),
        Decimal("10"),
        Decimal("0.05"),
        "% charged instead of the markup on monthly volume above the allowance.",
    ),
    "fixed_fee_eur": FeeRange(
        Decimal("0"),
        Decimal("50"),
        Decimal("0.10"),
        "Flat fee in EUR taken from every conversion.",
    ),
    "monthly_allowance_eur": FeeRange(
        Decimal("0"),
        Decimal("1000000"),
        Decimal("100"),
        "Monthly volume charged at the markup; 0 means no cap.",
    ),
    "plan_fee_eur_month": FeeRange(
        Decimal("0"),
        Decimal("100"),
        Decimal("0.50"),
        "Subscription price per month (only counted if you include it).",
    ),
}

# Fields whose increase can only raise cost (used by sensitivity and tests).
PRICE_FIELDS: tuple[str, ...] = (
    "markup_pct",
    "weekend_surcharge_pct",
    "over_allowance_markup_pct",
    "fixed_fee_eur",
    "plan_fee_eur_month",
)


class Settings(BaseSettings):
    """Paths, source URLs and analysis parameters, overridable via FXCOST_* env vars."""

    model_config = SettingsConfigDict(env_prefix="FXCOST_")

    data_dir: Path = Path("data")
    config_dir: Path = Path("config")
    reports_dir: Path = Path("reports")
    fixtures_dir: Path = Path("tests/fixtures/data")
    snapshot_path: Path = Path("app/data/fx_rates_snapshot.parquet")
    demo_dir: Path = Path(".demo")

    bdi_base_url: str = "https://tassidicambio.bancaditalia.it/terzevalute-wf-web/rest/v1.0"
    ecb_base_url: str = "https://data-api.ecb.europa.eu/service/data/EXR"
    http_timeout_s: float = 60.0
    http_max_attempts: int = 5
    http_pause_s: float = 0.2

    random_seed: int = 20261202
    anomaly_abs_log_ret: float = 0.10
    reconciliation_rel_tol: float = 1e-4
    reconciliation_min_share: float = 0.999
    large_move_thresholds: tuple[float, ...] = (0.01, 0.02)

    splitting_window_days: int = 20
    splitting_tranches: tuple[int, ...] = (2, 4, 12)

    forecast_horizons: tuple[int, ...] = (1, 20)
    forecast_min_train: int = 250
    momentum_lookback_days: int = 20

    sweep_steps: int = 41

    @property
    def raw_dir(self) -> Path:
        """Immutable API responses."""
        return self.data_dir / "raw"

    @property
    def interim_dir(self) -> Path:
        """Parsed, typed, direction-normalised data per source."""
        return self.data_dir / "interim"

    @property
    def processed_dir(self) -> Path:
        """Validated tidy panel."""
        return self.data_dir / "processed"

    @property
    def manifest_path(self) -> Path:
        """Provenance of every raw file."""
        return self.data_dir / "manifest.json"

    @property
    def fx_rates_path(self) -> Path:
        """The processed `fx_rates` table."""
        return self.processed_dir / "fx_rates.parquet"


def get_settings() -> Settings:
    """Build settings from the environment."""
    return Settings()
