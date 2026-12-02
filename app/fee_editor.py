"""Sidebar fee editor: renders FeeSchedule fields and returns overrides. UI only."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

import streamlit as st

from fxcost.domain.fees import CUSTOM_KEY, FEE_FIELDS, FeeValue, Overrides
from fxcost.domain.models import FeeSchedule, Provider, zero_fees
from fxcost.domain.scenario import Scenario
from fxcost.settings import FEE_RANGES

LABELS = {
    "markup_pct": "Markup (%)",
    "weekend_surcharge_pct": "Weekend surcharge (%)",
    "over_allowance_markup_pct": "Markup above allowance (%)",
    "fixed_fee_eur": "Fixed fee per conversion (€)",
    "monthly_allowance_eur": "Monthly allowance (€)",
    "plan_fee_eur_month": "Plan fee per month (€)",
    "include_plan_fee": "Count the plan fee as an FX cost",
}
INIT_FLAG = "_fees_initialised"
ZEROS = "Start from zeros"


@dataclass(frozen=True)
class EditorResult:
    """What the user set: overrides of defaults plus an optional custom schedule."""

    overrides: Overrides
    custom_name: str | None
    custom_base: str | None
    custom_fees: dict[str, FeeValue]


def _key(provider: str, field: str) -> str:
    return f"fee.{provider}.{field}"


def _to_widget(value: FeeValue) -> float | bool:
    return value if isinstance(value, bool) else float(value)


def _from_widget(field: str, value: float | bool) -> FeeValue:
    if field == "include_plan_fee":
        return bool(value)
    step = FEE_RANGES[field].step
    return (
        Decimal(f"{value:.4f}").quantize(Decimal("0.0001")).normalize()
        if step < 1
        else Decimal(f"{value:.2f}").normalize()
    )


def _set_fees(provider: str, fees: FeeSchedule) -> None:
    for field in FEE_FIELDS:
        st.session_state[_key(provider, field)] = _to_widget(getattr(fees, field))


def initialise(defaults: Mapping[str, Provider], scenario: Scenario) -> None:
    """Seed widget state once: sourced defaults, then any scenario from the URL."""
    if st.session_state.get(INIT_FLAG):
        return
    for key, provider in defaults.items():
        _set_fees(key, provider.fees)
        for field, value in scenario.overrides.get(key, {}).items():
            st.session_state[_key(key, field)] = _to_widget(value)
    if scenario.custom_name is not None:
        st.session_state["custom.enabled"] = True
        st.session_state["custom.name"] = scenario.custom_name
        base = defaults[scenario.custom_base].fees if scenario.custom_base else zero_fees()
        _set_fees(CUSTOM_KEY, base)
        for field, value in scenario.overrides.get(CUSTOM_KEY, {}).items():
            st.session_state[_key(CUSTOM_KEY, field)] = _to_widget(value)
        st.session_state["custom.base"] = scenario.custom_base or ZEROS
    st.session_state[INIT_FLAG] = True


def _reset(provider: str, fees: FeeSchedule) -> None:
    _set_fees(provider, fees)


def _reset_all(defaults: Mapping[str, Provider]) -> None:
    for key, provider in defaults.items():
        _set_fees(key, provider.fees)
    st.session_state["custom.enabled"] = False


def _field_widget(provider: str, field: str, default: FeeValue | None) -> FeeValue:
    key = _key(provider, field)
    if field == "include_plan_fee":
        return _from_widget(field, st.checkbox(LABELS[field], key=key))
    rng = FEE_RANGES[field]
    value = st.number_input(
        LABELS[field],
        min_value=float(rng.min),
        max_value=float(rng.max),
        step=float(rng.step),
        key=key,
        help=rng.help,
        format="%.2f",
    )
    current = _from_widget(field, value)
    if default is not None and current != default:
        st.caption(f":orange[changed] · default {_fmt(field, default)}")
    return current


def _fmt(field: str, value: FeeValue) -> str:
    if isinstance(value, bool):
        return "on" if value else "off"
    return f"{value:.2f}%" if field.endswith("_pct") else f"€{value:,.2f}"


def _provider_panel(key: str, provider: Provider) -> dict[str, FeeValue]:
    changed = any(
        _from_widget(f, st.session_state[_key(key, f)]) != getattr(provider.fees, f)
        for f in FEE_FIELDS
    )
    badge = " :orange-badge[Adjusted]" if changed else ""
    status = "" if provider.verified else " :gray-badge[Unverified]"
    with st.expander(f"{provider.label}{badge}{status}"):
        if provider.source_url:
            st.caption(
                f"Source: [{provider.provider or 'fee page'}]({provider.source_url})"
                f" · accessed {provider.accessed_on}"
            )
        else:
            st.caption(provider.source_note)
        changes = {}
        for field in FEE_FIELDS:
            default = getattr(provider.fees, field)
            value = _field_widget(key, field, default)
            if value != default:
                changes[field] = value
        st.button(
            "Reset to sourced defaults",
            key=f"reset.{key}",
            on_click=_reset,
            args=(key, provider.fees),
        )
    return changes


def _custom_panel(
    defaults: Mapping[str, Provider],
) -> tuple[str | None, str | None, dict[str, FeeValue]]:
    enabled = st.toggle("Add my bank", key="custom.enabled", help="Model your own provider.")
    if not enabled:
        return None, None, {}
    name = st.text_input("Name", key="custom.name", value=None, placeholder="My bank") or "My bank"
    options = [ZEROS, *defaults]
    base = st.selectbox(
        "Start from",
        options,
        key="custom.base",
        format_func=lambda k: k if k == ZEROS else f"Copy of {defaults[k].label}",
    )
    if st.session_state.get("custom.last_base") != base:
        _set_fees(CUSTOM_KEY, zero_fees() if base == ZEROS else defaults[base].fees)
        st.session_state["custom.last_base"] = base
    with st.expander(f"{name} :violet-badge[Custom]", expanded=True):
        fees = {field: _field_widget(CUSTOM_KEY, field, None) for field in FEE_FIELDS}
    return name, None if base == ZEROS else base, fees


def render(defaults: Mapping[str, Provider]) -> EditorResult:
    """Draw the editor in the sidebar and return the user's overrides."""
    st.sidebar.header("Your fees (optional)")
    st.sidebar.caption(
        "Defaults come from each provider's public fee page. Change any number to match your "
        "own bank or plan: results then show an **Adjusted** label. Not listed? Switch on "
        "**Add my bank** at the bottom."
    )
    overrides: Overrides = {}
    with st.sidebar:
        for key, provider in defaults.items():
            changes = _provider_panel(key, provider)
            if changes:
                overrides[key] = changes
        name, base, custom_fees = _custom_panel(defaults)
        st.button("Reset all to sourced defaults", on_click=_reset_all, args=(defaults,))
    return EditorResult(overrides, name, base, custom_fees)
