"""Fee editor: one tab per provider plus "Your option" (own fees or a mix). UI only."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal

import streamlit as st

from fxcost.domain.fees import CUSTOM_KEY, FEE_FIELDS, FeeValue, Overrides
from fxcost.domain.mix import DEFAULT_MIX_NAME, Mix, check_shares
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
LEFT = ("markup_pct", "weekend_surcharge_pct", "fixed_fee_eur")
RIGHT = ("monthly_allowance_eur", "over_allowance_markup_pct", "plan_fee_eur_month")
INIT_FLAG = "_fees_initialised"
ZEROS = "Start from zeros"
NONE, OWN, MIX = "Not used", "My own fees", "A mix of providers"
KIND = "option.kind"
DEFAULT_SPLIT = (Decimal(50), Decimal(50))


@dataclass(frozen=True)
class EditorResult:
    """What the user set: overrides of defaults, plus an own schedule or a mix."""

    overrides: Overrides
    custom_name: str | None = None
    custom_base: str | None = None
    custom_fees: dict[str, FeeValue] = field(default_factory=dict)
    mix: Mix | None = None


def _key(provider: str, name: str) -> str:
    return f"fee.{provider}.{name}"


def _share_key(provider: str) -> str:
    return f"mix.{provider}"


def _to_widget(value: FeeValue) -> float | bool:
    return value if isinstance(value, bool) else float(value)


def _from_widget(name: str, value: float | bool) -> FeeValue:
    if name == "include_plan_fee":
        return bool(value)
    step = FEE_RANGES[name].step
    return (
        Decimal(f"{value:.4f}").quantize(Decimal("0.0001")).normalize()
        if step < 1
        else Decimal(f"{value:.2f}").normalize()
    )


def _set_fees(provider: str, fees: FeeSchedule) -> None:
    for name in FEE_FIELDS:
        st.session_state[_key(provider, name)] = _to_widget(getattr(fees, name))


def _set_shares(defaults: Mapping[str, Provider], shares: Mapping[str, Decimal]) -> None:
    for key in defaults:
        st.session_state[_share_key(key)] = int(shares.get(key, 0))


def initialise(defaults: Mapping[str, Provider], scenario: Scenario) -> None:
    """Seed widget state once: sourced defaults, then any scenario from the URL."""
    if st.session_state.get(INIT_FLAG):
        return
    for key, provider in defaults.items():
        _set_fees(key, provider.fees)
        for name, value in scenario.overrides.get(key, {}).items():
            st.session_state[_key(key, name)] = _to_widget(value)
    st.session_state[KIND] = NONE
    st.session_state["custom.base"] = ZEROS
    st.session_state["custom.last_base"] = ZEROS
    _set_fees(CUSTOM_KEY, zero_fees())
    _set_shares(defaults, dict(zip(defaults, DEFAULT_SPLIT, strict=False)))
    if scenario.custom_name is not None:
        st.session_state[KIND] = OWN
        st.session_state["custom.name"] = scenario.custom_name
        base = defaults[scenario.custom_base].fees if scenario.custom_base else zero_fees()
        _set_fees(CUSTOM_KEY, base)
        for name, value in scenario.overrides.get(CUSTOM_KEY, {}).items():
            st.session_state[_key(CUSTOM_KEY, name)] = _to_widget(value)
        st.session_state["custom.base"] = scenario.custom_base or ZEROS
        st.session_state["custom.last_base"] = st.session_state["custom.base"]
    elif scenario.mix is not None:
        st.session_state[KIND] = MIX
        st.session_state["mix.name"] = scenario.mix.name
        _set_shares(defaults, scenario.mix.shares_pct)
    st.session_state[INIT_FLAG] = True


def _reset_all(defaults: Mapping[str, Provider]) -> None:
    for key, provider in defaults.items():
        _set_fees(key, provider.fees)
    st.session_state[KIND] = NONE


def _field_widget(provider: str, name: str, default: FeeValue | None) -> FeeValue:
    key = _key(provider, name)
    if name == "include_plan_fee":
        return _from_widget(name, st.checkbox(LABELS[name], key=key))
    rng = FEE_RANGES[name]
    value = st.number_input(
        LABELS[name],
        min_value=float(rng.min),
        max_value=float(rng.max),
        step=float(rng.step),
        key=key,
        help=rng.help,
        format="%.2f",
    )
    current = _from_widget(name, value)
    if default is not None and current != default:
        st.caption(f":orange[Changed] · default {_fmt(name, default)}")
    return current


def _fmt(name: str, value: FeeValue) -> str:
    if isinstance(value, bool):
        return "on" if value else "off"
    return f"{value:.2f}%" if name.endswith("_pct") else f"€{value:,.2f}"


def _fields(provider: str, base: FeeSchedule | None) -> dict[str, FeeValue]:
    """All fee fields in two columns (they stack on a phone)."""
    left, right = st.columns(2)
    values: dict[str, FeeValue] = {}
    for column, names in ((left, LEFT), (right, RIGHT)):
        with column:
            for name in names:
                values[name] = _field_widget(provider, name, getattr(base, name) if base else None)
    values["include_plan_fee"] = _field_widget(
        provider, "include_plan_fee", base.include_plan_fee if base else None
    )
    return values


def _provider_tab(key: str, provider: Provider) -> dict[str, FeeValue]:
    if provider.source_url:
        st.caption(
            f"Source: [{provider.provider or 'fee page'}]({provider.source_url}),"
            f" accessed {provider.accessed_on}"
        )
    else:
        st.caption(f":gray-badge[Unverified] {provider.source_note}")
    values = _fields(key, provider.fees)
    changes = {n: v for n, v in values.items() if v != getattr(provider.fees, n)}
    if changes:
        st.button(
            f"Reset {provider.label} to sourced fees",
            key=f"reset.{key}",
            on_click=_set_fees,
            args=(key, provider.fees),
        )
    return changes


def _own_fees(defaults: Mapping[str, Provider]) -> EditorResult:
    name = st.text_input("Name", key="custom.name", placeholder="My bank") or "My bank"
    base = st.selectbox(
        "Start from",
        [ZEROS, *defaults],
        key="custom.base",
        format_func=lambda k: k if k == ZEROS else f"A copy of {defaults[k].label}",
    )
    if st.session_state.get("custom.last_base") != base:
        _set_fees(CUSTOM_KEY, zero_fees() if base == ZEROS else defaults[base].fees)
        st.session_state["custom.last_base"] = base
    fees = _fields(CUSTOM_KEY, None)
    return EditorResult({}, name, None if base == ZEROS else base, fees)


def _mix(defaults: Mapping[str, Provider]) -> EditorResult:
    name = st.text_input("Name", key="mix.name", placeholder=DEFAULT_MIX_NAME) or DEFAULT_MIX_NAME
    st.caption("Share of every conversion sent through each provider, using its fees above.")
    shares: dict[str, Decimal] = {}
    for column, (key, provider) in zip(st.columns(len(defaults)), defaults.items(), strict=True):
        shares[key] = Decimal(
            column.number_input(
                f"{provider.label} (%)", min_value=0, max_value=100, step=5, key=_share_key(key)
            )
        )
    problems = check_shares(shares, defaults)
    if problems:
        st.error(" ".join(problems) + " The mix is left out until they add up to 100%.")
        return EditorResult({})
    return EditorResult({}, mix=Mix(name, shares))


def render(defaults: Mapping[str, Provider]) -> EditorResult:
    """Draw the editor where it is called and return what the user set."""
    st.caption(
        "Defaults come from public fee pages. Change any value to match your bank: results "
        "then show **Adjusted**."
    )
    tabs = st.tabs([p.label for p in defaults.values()] + ["Your option"])
    overrides: Overrides = {}
    for tab, (key, provider) in zip(tabs, defaults.items(), strict=False):
        with tab:
            changes = _provider_tab(key, provider)
        if changes:
            overrides[key] = changes
    with tabs[-1]:
        kind = st.radio(
            "Add a fourth option to compare", [NONE, OWN, MIX], key=KIND, horizontal=True
        )
        option = EditorResult({})
        if kind == OWN:
            option = _own_fees(defaults)
        elif kind == MIX:
            option = _mix(defaults)
    st.button("Reset everything", on_click=_reset_all, args=(defaults,))
    return EditorResult(
        overrides, option.custom_name, option.custom_base, option.custom_fees, option.mix
    )
