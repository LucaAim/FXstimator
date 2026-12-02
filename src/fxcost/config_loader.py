"""Read YAML config files into validated domain objects (the only config IO)."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from fxcost.domain.fees import Overrides, normalise_overrides, parse_personas, parse_providers
from fxcost.domain.models import Persona, Provider
from fxcost.errors import ConfigError


@dataclass(frozen=True)
class CurrencyConfig:
    """Base currency, quotes in scope and the start of history."""

    base: str
    quotes: list[str]
    names: dict[str, str]
    start_date: date


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(f"config file {path} not found")
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ConfigError(f"{path} must contain a mapping at the top level")
    return loaded


def load_currencies(config_dir: Path) -> CurrencyConfig:
    """config/currencies.yaml."""
    raw = _read_yaml(config_dir / "currencies.yaml")
    quotes = [q["code"] for q in raw["quotes"]]
    return CurrencyConfig(
        base=raw["base"],
        quotes=quotes,
        names={q["code"]: q["name"] for q in raw["quotes"]},
        start_date=raw["start_date"],
    )


def load_providers(config_dir: Path) -> dict[str, Provider]:
    """config/providers.yaml: sourced default fees."""
    return parse_providers(_read_yaml(config_dir / "providers.yaml"))


def load_personas(config_dir: Path) -> dict[str, Persona]:
    """config/personas.yaml."""
    return parse_personas(_read_yaml(config_dir / "personas.yaml"))


def load_fee_overrides(path: Path) -> Overrides:
    """A YAML file of provider -> field -> value overrides (`--fees`)."""
    return normalise_overrides(_read_yaml(path))
