"""Fee defaults, user overrides and the diff that drives "Adjusted" labels."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import ValidationError

from fxcost.domain.models import FeeSchedule, Persona, Provider, zero_fees
from fxcost.errors import ConfigError

FeeValue = Decimal | bool
Overrides = dict[str, dict[str, FeeValue]]
FEE_FIELDS: tuple[str, ...] = tuple(FeeSchedule.model_fields)
CUSTOM_KEY = "custom"
TRUE_WORDS = frozenset({"true", "1", "yes"})
FALSE_WORDS = frozenset({"false", "0", "no"})


@dataclass(frozen=True)
class FieldChange:
    """One fee that differs from its sourced default."""

    provider: str
    field: str
    default: FeeValue
    current: FeeValue


def parse_providers(raw: Mapping[str, Any]) -> dict[str, Provider]:
    """Validate the providers.yaml mapping into Provider objects."""
    try:
        return {key: Provider.model_validate({"key": key, **spec}) for key, spec in raw.items()}
    except ValidationError as exc:
        raise ConfigError(f"providers config is invalid: {exc}") from exc


def parse_personas(raw: Mapping[str, Any]) -> dict[str, Persona]:
    """Validate the personas.yaml mapping into Persona objects."""
    try:
        return {key: Persona.model_validate({"key": key, **spec}) for key, spec in raw.items()}
    except ValidationError as exc:
        raise ConfigError(f"personas config is invalid: {exc}") from exc


def coerce_fee_value(field: str, value: object) -> FeeValue:
    """Turn a raw override value (str, number, bool) into the field's type."""
    if field == "include_plan_fee":
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in TRUE_WORDS:
            return True
        if text in FALSE_WORDS:
            return False
        raise ConfigError(f"include_plan_fee must be true or false, got {value!r}")
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise ConfigError(f"{field} must be a number, got {value!r}") from exc
    if not number.is_finite():
        raise ConfigError(f"{field} must be a finite number, got {value!r}")
    return number


def normalise_overrides(raw: Mapping[str, Mapping[str, object]]) -> Overrides:
    """Check field names and coerce values; provider existence is checked on apply."""
    out: Overrides = {}
    for provider, changes in raw.items():
        for field, value in changes.items():
            if field not in FEE_FIELDS:
                raise ConfigError(
                    f"unknown fee field {field!r} for {provider!r}; "
                    f"expected one of {', '.join(FEE_FIELDS)}"
                )
            out.setdefault(provider, {})[field] = coerce_fee_value(field, value)
    return out


def parse_set_expressions(expressions: Iterable[str]) -> Overrides:
    """Parse CLI `--set provider.field=value` expressions."""
    raw: dict[str, dict[str, object]] = {}
    for expr in expressions:
        target, sep, value = expr.partition("=")
        provider, dot, field = target.strip().partition(".")
        if not sep or not dot or not provider or not field:
            raise ConfigError(f"--set expects provider.field=value, got {expr!r}")
        raw.setdefault(provider, {})[field] = value.strip()
    return normalise_overrides(raw)


def merge_overrides(base: Overrides, top: Overrides) -> Overrides:
    """Combine two override sets; `top` wins on conflicts (--set beats --fees)."""
    out: Overrides = {p: dict(c) for p, c in base.items()}
    for provider, changes in top.items():
        out.setdefault(provider, {}).update(changes)
    return out


def with_fees(fees: FeeSchedule, changes: Mapping[str, FeeValue]) -> FeeSchedule:
    """A copy of `fees` with `changes` applied and re-validated."""
    return FeeSchedule.model_validate({**fees.model_dump(), **changes})


def apply_overrides(defaults: Mapping[str, Provider], overrides: Overrides) -> dict[str, Provider]:
    """Providers with user overrides applied; raises on unknown providers or bad values."""
    unknown = set(overrides) - set(defaults)
    if unknown:
        raise ConfigError(
            f"unknown provider(s) {sorted(unknown)}; expected one of {sorted(defaults)}"
        )
    out: dict[str, Provider] = {}
    for key, provider in defaults.items():
        changes = overrides.get(key)
        if changes:
            out[key] = provider.model_copy(update={"fees": with_fees(provider.fees, changes)})
        else:
            out[key] = provider
    return out


def diff(defaults: Mapping[str, Provider], current: Mapping[str, Provider]) -> list[FieldChange]:
    """Every fee in `current` that differs from its default (custom providers skipped)."""
    changes = []
    for key, provider in current.items():
        if key not in defaults:
            continue
        default_fees = defaults[key].fees
        for field in FEE_FIELDS:
            old, new = getattr(default_fees, field), getattr(provider.fees, field)
            if old != new:
                changes.append(FieldChange(key, field, old, new))
    return changes


def adjusted_providers(changes: Iterable[FieldChange]) -> set[str]:
    """Keys of providers that carry at least one change."""
    return {c.provider for c in changes}


def custom_provider(
    name: str,
    base: Provider | None = None,
    fees: FeeSchedule | None = None,
    color: str = "#9467bd",
) -> Provider:
    """A user-defined provider starting from zeros, a copy of a default, or given fees."""
    label = name.strip() or "My bank"
    if fees is None:
        fees = base.fees if base is not None else zero_fees()
    origin = f" copied from {base.label}" if base is not None else ""
    return Provider(
        key=CUSTOM_KEY,
        label=label,
        fees=fees,
        verified=False,
        source_note=f"Custom schedule{origin}.",
        color=color,
        custom=True,
    )
