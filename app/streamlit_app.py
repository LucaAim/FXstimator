"""FX Conversion-Cost Analyser: thin UI over fxcost. No business logic here."""

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "src"))

import fee_editor  # noqa: E402

from fxcost.analytics import closures, forecastability, splitting  # noqa: E402
from fxcost.config_loader import load_currencies, load_personas, load_providers  # noqa: E402
from fxcost.data.ingest import ingest_source  # noqa: E402
from fxcost.data.manifest import load_manifest  # noqa: E402
from fxcost.data.store import PRIMARY_SOURCE, rates_wide, read_panel  # noqa: E402
from fxcost.domain.costs import cost_by_provider  # noqa: E402
from fxcost.domain.fees import (  # noqa: E402
    CUSTOM_KEY,
    adjusted_providers,
    apply_overrides,
    custom_provider,
    diff,
    with_fees,
)
from fxcost.domain.models import MonthlyRule, Persona, Provider, zero_fees  # noqa: E402
from fxcost.domain.scenario import from_query, to_query  # noqa: E402
from fxcost.domain.schedules import full_years, persona_conversions  # noqa: E402
from fxcost.domain.sensitivity import break_even, describe, fee_sweep  # noqa: E402
from fxcost.settings import PRICE_FIELDS, Settings  # noqa: E402
from fxcost.viz import charts  # noqa: E402

PRODUCT = (
    "How much it really costs to convert euros into another currency, depending on "
    "**who you are**, **which provider you use**, **when you convert** and "
    "**whether you split the conversion**, built on 25+ years of official exchange rates."
)
REPO_URL = "https://github.com/YOUR-GITHUB-USERNAME/fx-conversion-cost"
SETTINGS = Settings(
    data_dir=ROOT / "data",
    config_dir=ROOT / "config",
    fixtures_dir=ROOT / "tests" / "fixtures" / "data",
    snapshot_path=ROOT / "app" / "data" / "fx_rates_snapshot.parquet",
)
CUSTOM_PERSONA = "custom"


@st.cache_data(show_spinner="Loading exchange rates…")
def load_rates() -> tuple[pd.DataFrame, str]:
    """Full processed data if built locally, else the shipped snapshot, else fixtures."""
    if SETTINGS.fx_rates_path.exists():
        return read_panel(SETTINGS.fx_rates_path, PRIMARY_SOURCE), "full dataset (data/processed)"
    if SETTINGS.snapshot_path.exists():
        return read_panel(SETTINGS.snapshot_path, PRIMARY_SOURCE), "snapshot shipped with the app"
    entries = load_manifest(SETTINGS.fixtures_dir / "manifest.json")
    return ingest_source(SETTINGS.fixtures_dir, entries, PRIMARY_SOURCE), "test fixture sample"


@st.cache_data
def cached_split(rates: pd.Series, tranches: tuple[int, ...], window: int) -> pd.DataFrame:
    """Splitting summary (cached: depends only on data and inputs)."""
    return splitting.summarise_outcomes(splitting.split_outcomes(rates, tranches, window))


@st.cache_data
def cached_forecast(rates: pd.Series) -> pd.DataFrame:
    """Forecast evaluation (cached)."""
    s = SETTINGS
    return forecastability.evaluate(
        rates, s.forecast_horizons, s.forecast_min_train, s.momentum_lookback_days
    )


def current_providers(
    defaults: dict[str, Provider],
) -> tuple[dict[str, Provider], set[str], list[str]]:
    """Apply sidebar edits, add the custom provider, sync the URL. Returns warnings too."""
    scenario = from_query(st.query_params.to_dict(), defaults)
    fee_editor.initialise(defaults, scenario)
    edited = fee_editor.render(defaults)
    providers = apply_overrides(defaults, edited.overrides)
    changes = diff(defaults, providers)
    custom = None
    if edited.custom_name is not None:
        custom = custom_provider(
            edited.custom_name, fees=with_fees(zero_fees(), edited.custom_fees)
        )
        providers[CUSTOM_KEY] = custom
    base_fees = defaults[edited.custom_base].fees if edited.custom_base else None
    st.query_params.from_dict(to_query(changes, custom, edited.custom_base, base_fees))
    return providers, adjusted_providers(changes), scenario.warnings


def status_badge(provider: Provider, adjusted: set[str]) -> str:
    """Markdown badge telling sourced, adjusted, unverified and custom fees apart."""
    if provider.custom:
        return ":violet-badge[Custom]"
    if provider.key in adjusted:
        return ":orange-badge[Adjusted]"
    return ":green-badge[Sourced]" if provider.verified else ":gray-badge[Unverified]"


def persona_picker(personas: dict[str, Persona], quotes: list[str]) -> Persona:
    """Persona select, or a custom monthly amount."""
    keys = [*personas, CUSTOM_PERSONA]
    choice = st.radio(
        "Who are you?",
        keys,
        horizontal=True,
        format_func=lambda k: "Custom" if k == CUSTOM_PERSONA else personas[k].label,
    )
    if choice != CUSTOM_PERSONA:
        persona = personas[choice]
        st.caption(f"{persona.description} *{persona.question}*")
        quote = st.selectbox(
            "Currency", quotes, index=quotes.index(persona.quote) if persona.quote in quotes else 0
        )
        return persona.model_copy(update={"quote": quote})
    col1, col2 = st.columns(2)
    amount = col1.number_input(
        "Amount per month (€)", min_value=10, max_value=1_000_000, value=1_000, step=100
    )
    quote = col2.selectbox("Currency", quotes)
    return Persona(
        key=CUSTOM_PERSONA,
        label="Custom",
        description=f"€{amount:,} per month",
        question="",
        quote=quote,
        schedule=MonthlyRule(amount_eur=Decimal(amount)),
    )


def cost_view(
    providers: dict[str, Provider],
    adjusted: set[str],
    personas: dict[str, Persona],
    wide: pd.DataFrame,
) -> None:
    """Main view: annual cost per provider, breakdown and break-even."""
    st.subheader("What does converting cost me?")
    quotes = list(wide.columns)
    persona = persona_picker(personas, quotes)
    fixing_dates = {ts.date() for ts in wide[persona.quote].dropna().index}
    years = full_years(fixing_dates) or sorted({d.year for d in fixing_dates})
    year = st.select_slider("Year", options=years, value=years[-1])
    chosen = st.multiselect(
        "Compare providers",
        list(providers),
        default=list(providers),
        format_func=lambda k: providers[k].label,
    )
    if len(chosen) < 1:
        st.info("Pick at least one provider.")
        return
    shown = {k: providers[k] for k in chosen}
    convs = persona_conversions(persona, year, fixing_dates)
    costs = cost_by_provider(convs, shown)
    ranked = sorted(shown, key=lambda k: costs[k].total_eur)
    cheapest, dearest = ranked[0], ranked[-1]
    st.markdown(
        f"### You'd pay **€{costs[dearest].total_eur:,.0f} a year** with {shown[dearest].label} "
        f"vs **€{costs[cheapest].total_eur:,.0f}** with {shown[cheapest].label}"
    )
    cols = st.columns(len(ranked))
    for col, key in zip(cols, ranked, strict=True):
        col.metric(shown[key].label, f"€{costs[key].total_eur:,.2f}")
        col.markdown(status_badge(shown[key], adjusted))
    volume = sum(c.amount_eur for c in convs)
    st.caption(
        f"{len(convs)} conversions, €{volume:,.0f} converted in {year}. "
        "Costs are versus the official reference rate."
    )
    labels = {k: p.label for k, p in shown.items()}
    title = f"{persona.label}, {year}: {shown[cheapest].label} is cheapest"
    st.plotly_chart(charts.cost_breakdown_bar(costs, labels, title), width="stretch", theme=None)
    if len(ranked) >= 2:
        break_even_panel(shown, ranked, convs, costs)


def break_even_panel(
    shown: dict[str, Provider], ranked: list[str], convs: list, costs: dict
) -> None:  # type: ignore[type-arg]
    """Break-even sentence under the comparison, plus a fee sweep."""
    default_a = (
        CUSTOM_KEY if CUSTOM_KEY in shown else ("bank_card" if "bank_card" in shown else ranked[-1])
    )
    others = [k for k in ranked if k != default_a]
    with st.container(border=True):
        c1, c2, c3 = st.columns(3)
        a = c1.selectbox(
            "If",
            list(shown),
            index=list(shown).index(default_a),
            format_func=lambda k: shown[k].label,
        )
        b_opts = [k for k in shown if k != a] or others
        b = c2.selectbox("is compared with", b_opts, format_func=lambda k: shown[k].label)
        fee = c3.selectbox("changing its", PRICE_FIELDS, format_func=lambda f: fee_editor.LABELS[f])
        result = break_even(convs, shown[a].fees, shown[b].fees, fee)
        st.markdown(
            f"**{describe(result, shown[a].label, shown[b].label, getattr(shown[a].fees, fee))}**"
        )
        points = fee_sweep(convs, shown[a].fees, fee, SETTINGS.sweep_steps)
        fig = charts.fee_sweep_line(
            points,
            fee_editor.LABELS[fee],
            shown[a].color,
            f"{shown[a].label}: annual cost as its {fee_editor.LABELS[fee].lower()} changes",
            reference_eur=float(costs[b].total_eur),
            reference_label=shown[b].label,
            current_value=float(getattr(shown[a].fees, fee)),
        )
        st.plotly_chart(fig, width="stretch", theme=None)


def split_view(wide: pd.DataFrame) -> None:
    """Should I split it? Range of outcomes, lump sum vs tranches."""
    st.subheader("Should I split it?")
    c1, c2, c3 = st.columns(3)
    quote = c1.selectbox("Currency", list(wide.columns), key="split.quote")
    amount = c2.number_input(
        "Amount (€)", min_value=1_000, max_value=10_000_000, value=50_000, step=1_000
    )
    window = c3.slider("Window (business days)", 5, 60, SETTINGS.splitting_window_days)
    options = [n for n in (2, 4, 12, 20) if n <= window]
    n = st.radio(
        "Tranches",
        options,
        index=len(options) - 1 if 12 not in options else options.index(12),
        horizontal=True,
    )
    summary = cached_split(wide[quote].dropna(), tuple(options), window)
    narrowing = splitting.tail_narrowing(summary, n)
    st.markdown(f"**{splitting.interpret(summary, n, float(amount))}**")
    st.plotly_chart(
        charts.splitting_fan(
            summary, f"EUR/{quote}: splitting narrows bad outcomes by {narrowing:.2f} pp"
        ),
        width="stretch",
        theme=None,
    )
    st.caption(
        "Outcome = foreign currency received relative to converting everything at the first day's "
        "fixing. Bars: 25–75% of start dates; whiskers: 5–95%. Fees are excluded: a percentage "
        "markup costs the same either way, but fixed fees are paid once per tranche."
    )


def weekend_view(wide: pd.DataFrame) -> None:
    """Closure (weekend) risk."""
    st.subheader("Weekend risk")
    quote = st.selectbox("Currency", list(wide.columns), key="wk.quote")
    rates = wide[quote].dropna()
    stats = closures.closure_stats(rates, SETTINGS.large_move_thresholds)
    ratio = closures.closure_ratio(stats)
    share = closures.closure_share_above(stats, SETTINGS.large_move_thresholds[0])
    c1, c2 = st.columns(2)
    c1.metric("Closures with a move above 1%", f"{share:.1%}")
    c2.metric("Average closure move vs ordinary day", f"{ratio:.1f}×")
    fig = charts.closure_ecdf(
        closures.gap_returns(rates),
        quote,
        f"EUR/{quote}: moves over closures are {ratio:.1f}x ordinary-day moves",
    )
    st.plotly_chart(fig, width="stretch", theme=None)
    table = stats.copy()
    for col in table.columns:
        if col.startswith(("mean", "std", "p9")):
            table[col] = table[col] * 100
    st.dataframe(table.round(3), hide_index=True)
    st.caption(
        "There is no weekend data: a closure move is the last fixing before a weekend or "
        "holiday to the first one after it. This is the exposure a provider carries if it "
        "lets customers convert while it can't trade, which is consistent with weekend "
        "surcharges (a hypothesis, not a claim about any company's reasons). "
        "Moves are in % (log returns × 100)."
    )


def forecast_view(wide: pd.DataFrame) -> None:
    """Can you time the market?"""
    st.subheader("Can you time the market? Probably not.")
    quote = st.selectbox("Currency", list(wide.columns), key="fc.quote")
    results = cached_forecast(wide[quote].dropna())
    st.markdown(f"**{forecastability.conclusion(results)}**")
    cols = ["horizon_days", "model", "rmse_pct", "rmse_vs_rw", "dm_stat", "dm_pvalue"]
    st.dataframe(results[cols].round(4), hide_index=True)
    st.caption(
        "Rolling origin: each forecast uses only data available that day. RMSE in % log return; "
        "ratio < 1 would beat the random walk. Diebold–Mariano p-value tests whether the "
        "difference is real (Meese & Rogoff, 1983, found the same for exchange rates)."
    )


def footer(providers: dict[str, Provider], source_label: str) -> None:
    """Sources, licences, fee access dates, disclaimers."""
    st.divider()
    st.markdown(
        "**Reference rates aren't transaction rates.** Banca d'Italia and ECB daily reference "
        "rates are the fair benchmark; each provider's markup is modelled on top. "
        "Not financial advice."
    )
    lines = []
    for p in providers.values():
        if p.custom:
            continue
        src = (
            f"[{p.provider}]({p.source_url}), accessed {p.accessed_on}"
            if p.source_url
            else "unverified placeholder"
        )
        lines.append(f"- **{p.label}**: {src}")
    st.markdown("Fee defaults:\n" + "\n".join(lines))
    st.caption(
        f"Data: Banca d'Italia exchange-rate portal (primary) and ECB Data Portal (cross-check), "
        f"loaded from the {source_label}. · [Code and memo]({REPO_URL})"
    )


def main() -> None:
    """Page layout."""
    st.set_page_config(page_title="FX Conversion-Cost Analyser", page_icon="💶", layout="wide")
    panel, source_label = load_rates()
    wide = rates_wide(panel)
    defaults = load_providers(SETTINGS.config_dir)
    personas = load_personas(SETTINGS.config_dir)
    names = load_currencies(SETTINGS.config_dir).names
    wide = wide[[q for q in names if q in wide.columns]]

    st.title("FX Conversion-Cost Analyser")
    latest: date = wide.index.max().date()
    st.markdown(PRODUCT)
    st.caption(f"Latest fixing: {latest:%d %b %Y} · {', '.join(f'EUR/{q}' for q in wide.columns)}")

    providers, adjusted, warnings = current_providers(defaults)
    for w in warnings:
        st.warning(w, icon="⚠️")
    if adjusted or CUSTOM_KEY in providers:
        st.info(
            "Results use **Adjusted** fees. "
            "The link in your address bar reopens this exact scenario."
        )

    tabs = st.tabs(
        ["What does it cost me?", "Should I split it?", "Weekend risk", "Can you time the market?"]
    )
    with tabs[0]:
        cost_view(providers, adjusted, personas, wide)
    with tabs[1]:
        split_view(wide)
    with tabs[2]:
        weekend_view(wide)
    with tabs[3]:
        forecast_view(wide)
    footer(providers, source_label)


main()
