"""Encode/decode fee scenarios to short URL query parameters (only changed fields)."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from pydantic import ValidationError

from fxcost.domain.fees import (
    CUSTOM_KEY,
    FEE_FIELDS,
    FeeValue,
    FieldChange,
    Overrides,
    with_fees,
)
from fxcost.domain.mix import DEFAULT_MIX_NAME, Mix, check_shares
from fxcost.domain.models import FeeSchedule, Provider, zero_fees
from fxcost.errors import ConfigError

FEE_PREFIX = "f"
CUSTOM_NAME_PARAM = "custom_name"
CUSTOM_BASE_PARAM = "custom_base"
MIX_PREFIX = "mix"
MIX_NAME_PARAM = "mix_name"


@dataclass(frozen=True)
class Scenario:
    """Overrides plus an optional custom provider, as decoded from a URL."""

    overrides: Overrides
    custom_name: str | None = None
    custom_base: str | None = None
    mix: Mix | None = None
    warnings: list[str] = field(default_factory=list)


def format_value(value: FeeValue) -> str:
    """Shortest exact text for a fee value."""
    if isinstance(value, bool):
        return "1" if value else "0"
    text = format(value.normalize(), "f")
    return "0" if text in {"-0", ""} else text


def to_query(
    changes: list[FieldChange],
    custom: Provider | None = None,
    custom_base: str | None = None,
    custom_base_fees: FeeSchedule | None = None,
    mix: Mix | None = None,
) -> dict[str, str]:
    """Query params for changed default fields, custom fields that differ from their start
    and the shares of a mix."""
    params = {f"{FEE_PREFIX}.{c.provider}.{c.field}": format_value(c.current) for c in changes}
    if custom is not None:
        params[CUSTOM_NAME_PARAM] = custom.label
        if custom_base:
            params[CUSTOM_BASE_PARAM] = custom_base
        start = custom_base_fees or zero_fees()
        for name in FEE_FIELDS:
            value = getattr(custom.fees, name)
            if value != getattr(start, name):
                params[f"{FEE_PREFIX}.{CUSTOM_KEY}.{name}"] = format_value(value)
    if mix is not None:
        params[MIX_NAME_PARAM] = mix.name
        for key, share in mix.used().items():
            params[f"{MIX_PREFIX}.{key}"] = format_value(share)
    return params


def _parse(name: str, raw: str) -> FeeValue:
    if name == "include_plan_fee":
        if raw not in {"0", "1"}:
            raise ConfigError(f"include_plan_fee must be 0 or 1, got {raw!r}")
        return raw == "1"
    value = Decimal(raw)
    if not value.is_finite():
        raise ConfigError(f"{name} must be finite")
    return value


def from_query(params: Mapping[str, str], defaults: Mapping[str, Provider]) -> Scenario:
    """Decode params; invalid entries are dropped with a warning instead of failing."""
    overrides: Overrides = {}
    warnings: list[str] = []
    known = {*defaults, CUSTOM_KEY}
    shares: dict[str, Decimal] = {}
    for key, raw in params.items():
        prefix, _, rest = key.partition(".")
        if prefix == MIX_PREFIX:
            try:
                share = Decimal(raw)
                if not share.is_finite():
                    raise ArithmeticError(raw)
                shares[rest] = share
            except ArithmeticError:
                warnings.append(f"Ignored invalid value {raw!r} for {key!r}.")
            continue
        if prefix != FEE_PREFIX:
            continue
        provider, _, name = rest.partition(".")
        if provider not in known or name not in FEE_FIELDS:
            warnings.append(f"Ignored unknown setting {key!r}.")
            continue
        try:
            value = _parse(name, raw)
            base = defaults[provider].fees if provider in defaults else zero_fees()
            with_fees(base, {**overrides.get(provider, {}), name: value})
        except (ConfigError, ArithmeticError, ValidationError):
            warnings.append(f"Ignored invalid value {raw!r} for {key!r}.")
            continue
        overrides.setdefault(provider, {})[name] = value
    base_key = params.get(CUSTOM_BASE_PARAM)
    custom_name = params.get(CUSTOM_NAME_PARAM)
    if custom_name is None and CUSTOM_KEY in overrides:
        custom_name = "My bank"
    mix = None
    if shares or MIX_NAME_PARAM in params:
        full = {k: shares.get(k, Decimal(0)) for k in defaults} | shares
        problems = check_shares(full, defaults)
        if problems:
            warnings.append("Ignored the mix in the link: " + " ".join(problems))
        else:
            mix = Mix(params.get(MIX_NAME_PARAM) or DEFAULT_MIX_NAME, full)
    return Scenario(
        overrides=overrides,
        custom_name=custom_name,
        custom_base=base_key if base_key in defaults else None,
        mix=mix,
        warnings=warnings,
    )
