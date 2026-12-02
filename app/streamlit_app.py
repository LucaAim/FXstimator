"""FX Conversion-Cost Analyser: thin UI over fxcost. No business logic here."""

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "src"))

import fee_editor  # noqa: E402

from fxcost import insights  # noqa: E402
from fxcost.analytics import closures, forecastability, splitting  # noqa: E402
from fxcost.config_loader import load_currencies, load_personas, load_providers  # noqa: E402
from fxcost.data.ingest import ingest_source  # noqa: E402
from fxcost.data.manifest import load_manifest  # noqa: E402
from fxcost.data.store import PRIMARY_SOURCE, rates_wide, read_panel  # noqa: E402
from fxcost.domain.costs import CostBreakdown, cost_by_provider  # noqa: E402
from fxcost.domain.fees import (  # noqa: E402
    CUSTOM_KEY,
    adjusted_providers,
    apply_overrides,
    custom_provider,
    diff,
    with_fees,
)
from fxcost.domain.mix import MIX_KEY, Mix, mix_cost  # noqa: E402
from fxcost.domain.mix import describe as describe_mix  # noqa: E402
from fxcost.domain.models import (  # noqa: E402
    Conversion,
    MonthlyRule,
    Persona,
    Provider,
    zero_fees,
)
from fxcost.domain.scenario import from_query, to_query  # noqa: E402
from fxcost.domain.schedules import full_years, persona_conversions  # noqa: E402
from fxcost.domain.sensitivity import break_even, describe, fee_sweep  # noqa: E402
from fxcost.insights import Verdict  # noqa: E402
from fxcost.settings import PRICE_FIELDS, Settings  # noqa: E402
from fxcost.viz import charts  # noqa: E402

REPO_URL = "https://github.com/YOUR-GITHUB-USERNAME/fx-conversion-cost"
SETTINGS = Settings(
    data_dir=ROOT / "data",
    config_dir=ROOT / "config",
    fixtures_dir=ROOT / "tests" / "fixtures" / "data",
    snapshot_path=ROOT / "app" / "data" / "fx_rates_snapshot.parquet",
)
CUSTOM_PERSONA = "custom"
SPLIT_AMOUNT_EUR = 50_000
SPLIT_PARTS = 12
WAIT_DAYS = [1, 5, 10, 20, 40, 60]
LOOKBACK_DAYS = [5, 10, 20, 60, 120]
TABS = ["Cost", "Splitting", "Weekends", "Timing"]
CHART_CONFIG = {"displayModeBar": False, "responsive": True}
CSS = (ROOT / "app" / "style.css").read_text(encoding="utf-8")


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
def cached_forecast(rates: pd.Series, horizons: tuple[int, ...], lookback: int) -> pd.DataFrame:
    """Forecast evaluation (cached)."""
    return forecastability.evaluate(rates, horizons, SETTINGS.forecast_min_train, lookback)


def current_providers(
    defaults: dict[str, Provider],
) -> tuple[dict[str, Provider], set[str], Mix | None, list[str]]:
    """Apply fee edits, add the user's own option, sync the URL. Returns warnings too."""
    scenario = from_query(st.query_params.to_dict(), defaults)
    fee_editor.initialise(defaults, scenario)
    changed = bool(scenario.overrides) or scenario.custom_name is not None or scenario.mix
    with st.expander("Fees, and add your own bank or a mix", expanded=bool(changed)):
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
    st.query_params.from_dict(to_query(changes, custom, edited.custom_base, base_fees, edited.mix))
    return providers, adjusted_providers(changes), edited.mix, scenario.warnings


def status_badge(provider: Provider, adjusted: set[str]) -> str:
    """Markdown badge telling sourced, adjusted, unverified and custom fees apart."""
    if provider.custom:
        return ":violet-badge[Custom]"
    if provider.key in adjusted:
        return ":orange-badge[Adjusted]"
    return ":green-badge[Sourced]" if provider.verified else ":gray-badge[Unverified]"


def answer(verdict: Verdict, key: str) -> None:
    """The plain answer, first thing in each tab. One column, so it reads well on a phone."""
    with st.container(border=True, key=f"answer_{key}"):
        st.markdown(f"#### {verdict.headline}")
        st.markdown(
            f'<div class="fx-num">{verdict.key_number}</div>'
            f'<div class="fx-label">{verdict.key_label}</div>',
            unsafe_allow_html=True,
        )
        st.markdown(verdict.detail)


def chart(title: str, fig: go.Figure) -> None:
    """Heading as text (it wraps on small screens), chart without the toolbar."""
    st.markdown(f"**{title}**")
    st.plotly_chart(fig, width="stretch", theme=None, config=CHART_CONFIG)


def year_of_conversions(persona: Persona, wide: pd.DataFrame) -> tuple[list[Conversion], int]:
    """The persona's conversions in the latest complete year in the data."""
    fixing_dates = {ts.date() for ts in wide[persona.quote].dropna().index}
    years = full_years(fixing_dates) or sorted({d.year for d in fixing_dates})
    return persona_conversions(persona, years[-1], fixing_dates), years[-1]


def weekend_surcharge(providers: dict[str, Provider]) -> tuple[float | None, str]:
    """The largest weekend surcharge among the providers, to compare with the actual risk."""
    charging = [p for p in providers.values() if p.fees.weekend_surcharge_pct > 0]
    if not charging:
        return None, ""
    top = max(charging, key=lambda p: p.fees.weekend_surcharge_pct)
    return float(top.fees.weekend_surcharge_pct), top.label


def persona_picker(personas: dict[str, Persona], quotes: list[str]) -> Persona:
    """Your own monthly amount (default), or a ready-made example."""
    choice = st.radio(
        "Your situation",
        [CUSTOM_PERSONA, *personas],
        horizontal=True,
        format_func=lambda k: "Custom" if k == CUSTOM_PERSONA else personas[k].label,
    )
    left, right = st.columns(2)
    if choice != CUSTOM_PERSONA:
        persona = personas[choice]
        default = quotes.index(persona.quote) if persona.quote in quotes else 0
        quote = left.selectbox("Currency", quotes, index=default)
        right.caption(persona.description)
        return persona.model_copy(update={"quote": quote})
    quote = left.selectbox("Currency", quotes)
    amount = right.number_input(
        "Amount per month (€)",
        min_value=10,
        max_value=1_000_000,
        value=1_000,
        step=100,
        help="One conversion a month, on the first business day.",
    )
    return Persona(
        key=CUSTOM_PERSONA,
        label="You",
        description=f"€{amount:,} per month",
        question="",
        quote=quote,
        schedule=MonthlyRule(amount_eur=Decimal(amount)),
    )


def cost_view(
    providers: dict[str, Provider],
    adjusted: set[str],
    mix: Mix | None,
    personas: dict[str, Persona],
    wide: pd.DataFrame,
) -> None:
    """Annual cost per provider (and the mix), breakdown and break-even."""
    st.markdown("### What will converting cost me in a year?")
    persona = persona_picker(personas, list(wide.columns))
    convs, year = year_of_conversions(persona, wide)
    costs = cost_by_provider(convs, providers)
    labels = {k: p.label for k, p in providers.items()}
    badges = [f"{p.label} {status_badge(p, adjusted)}" for p in providers.values()]
    if mix is not None:
        costs[MIX_KEY] = mix_cost(convs, providers, mix.shares_pct)
        labels[MIX_KEY] = mix.name
        badges.append(f"{mix.name} :violet-badge[{describe_mix(mix, labels)}]")
    volume = sum((c.amount_eur for c in convs), Decimal(0))
    answer(insights.cost_verdict(costs, labels, volume), "cost")
    st.markdown(" · ".join(badges))
    chart(f"Where the money goes ({year})", charts.cost_breakdown_bar(costs, labels, ""))
    ranked = sorted(providers, key=lambda k: costs[k].total_eur)
    if len(ranked) >= 2:
        with st.expander("What fee would change the answer?"):
            break_even_panel(providers, ranked, convs, costs)
    with st.expander("How it's calculated"):
        st.markdown(
            f"{len(convs)} conversions, {insights.eur(volume)} in total, in {year}. Cost = the "
            "provider's markup on the official daily rate, plus any weekend surcharge, fixed fee, "
            "markup above a monthly allowance and (if ticked) the plan fee. A mix sends each "
            "share of every conversion through that provider, with its own fees."
        )


def break_even_panel(
    shown: dict[str, Provider],
    ranked: list[str],
    convs: list[Conversion],
    costs: dict[str, CostBreakdown],
) -> None:
    """At what fee would one provider match another?"""
    default_a = (
        CUSTOM_KEY if CUSTOM_KEY in shown else ("bank_card" if "bank_card" in shown else ranked[-1])
    )
    others = [k for k in ranked if k != default_a]
    a = st.selectbox(
        "If",
        list(shown),
        index=list(shown).index(default_a),
        format_func=lambda k: shown[k].label,
    )
    left, right = st.columns(2)
    b_opts = [k for k in shown if k != a] or others
    b = left.selectbox("is compared with", b_opts, format_func=lambda k: shown[k].label)
    fee = right.selectbox("changing its", PRICE_FIELDS, format_func=lambda f: fee_editor.LABELS[f])
    result = break_even(convs, shown[a].fees, shown[b].fees, fee)
    st.markdown(
        f"**{describe(result, shown[a].label, shown[b].label, getattr(shown[a].fees, fee))}**"
    )
    points = fee_sweep(convs, shown[a].fees, fee, SETTINGS.sweep_steps)
    fig = charts.fee_sweep_line(
        points,
        fee_editor.LABELS[fee],
        shown[a].color,
        "",
        reference_eur=float(costs[b].total_eur),
        reference_label=shown[b].label,
        current_value=float(getattr(shown[a].fees, fee)),
    )
    chart(f"{shown[a].label}: annual cost as its {fee_editor.LABELS[fee].lower()} changes", fig)


def split_view(wide: pd.DataFrame) -> None:
    """Lump sum vs tranches."""
    st.markdown("### Should I convert a big payment in one go or in parts?")
    row1 = st.columns(2)
    quote = row1[0].selectbox("Currency", list(wide.columns), key="split.quote")
    amount = row1[1].number_input(
        "Amount (€)", min_value=1_000, max_value=10_000_000, value=SPLIT_AMOUNT_EUR, step=1_000
    )
    row2 = st.columns(2)
    window = row2[0].slider(
        "Spread over (business days)",
        5,
        60,
        SETTINGS.splitting_window_days,
        help="About 20 business days is one month.",
    )
    options = [n for n in (2, 4, 12, 20) if n <= window]
    n = row2[1].selectbox(
        "Number of parts",
        options,
        index=options.index(SPLIT_PARTS) if SPLIT_PARTS in options else len(options) - 1,
    )
    summary = cached_split(wide[quote].dropna(), tuple(options), window)
    answer(insights.split_verdict(summary, n, float(amount)), "split")
    chart(f"EUR/{quote}: more parts, narrower range of results", charts.splitting_fan(summary, ""))
    with st.expander("How to read this"):
        st.markdown(
            "Each row is the range of results over every start date in the data, compared with "
            "converting everything at the first day's rate. Box: middle half of cases; whiskers: "
            "90%. *Lump sum, random day* = all on one day you can't pick in advance. Fees are "
            "left out (a fixed fee is paid once per part)."
        )


def weekend_view(wide: pd.DataFrame, providers: dict[str, Provider]) -> None:
    """Closure (weekend) risk."""
    st.markdown("### Does it matter if I convert at the weekend?")
    quote = st.columns(2)[0].selectbox("Currency", list(wide.columns), key="wk.quote")
    rates = wide[quote].dropna()
    surcharge, who = weekend_surcharge(providers)
    answer(
        insights.weekend_verdict(rates, SETTINGS.large_move_thresholds[0], surcharge, who),
        "weekend",
    )
    stats = closures.closure_stats(rates, SETTINGS.large_move_thresholds)
    chart(
        f"EUR/{quote}: share of moves larger than x",
        charts.closure_ecdf(closures.gap_returns(rates), quote, ""),
    )
    with st.expander("How to read this"):
        st.markdown(
            "There is no weekend data: a weekend move is the last official rate before a weekend "
            "or holiday to the first one after it. Moves in % (log returns × 100)."
        )
        table = stats.copy()
        for col in table.columns:
            if col.startswith(("mean", "std", "p9")):
                table[col] = table[col] * 100
        st.dataframe(table.round(3), hide_index=True)


def forecast_view(wide: pd.DataFrame) -> None:
    """Can you time the market? Inputs: how long you'd wait and how the trend rule looks back."""
    st.markdown("### Can I wait for a better rate?")
    row1 = st.columns(2)
    quote = row1[0].selectbox("Currency", list(wide.columns), key="fc.quote")
    amount = row1[1].number_input(
        "Amount (€)", min_value=100, max_value=10_000_000, value=10_000, step=1_000, key="fc.amt"
    )
    row2 = st.columns(2)
    horizon = row2[0].select_slider(
        "Wait (business days)",
        options=WAIT_DAYS,
        value=20,
        help="About 20 business days is one month.",
    )
    lookback = row2[1].select_slider(
        "Trend rule looks back (days)",
        options=LOOKBACK_DAYS,
        value=SETTINGS.momentum_lookback_days,
        help="The momentum rule bets the rate keeps moving the way it moved over this period.",
    )
    results = cached_forecast(wide[quote].dropna(), (horizon,), lookback)
    answer(insights.forecast_verdict(results, amount_eur=float(amount)), "timing")
    chart(
        f"EUR/{quote}: prediction error (above the line = worse than 'no change')",
        charts.forecast_ratio_bar(results, ""),
    )
    with st.expander("How it's tested"):
        st.markdown(
            f"On every business day in the data, each rule predicts the rate {horizon} days "
            "ahead using only what was known that day. **AR(1)** extrapolates yesterday's move; "
            f"**Momentum** follows the last {lookback} days' trend; both are compared with "
            "'no change'. The typical swing is how far the rate usually ended up from the day's "
            "rate (root-mean-square). A Diebold–Mariano test checks whether a difference is real."
        )
        cols = ["horizon_days", "model", "rmse_pct", "rmse_vs_rw", "dm_stat", "dm_pvalue"]
        st.dataframe(results[cols].round(4), hide_index=True)


def footer(providers: dict[str, Provider], source_label: str) -> None:
    """Sources, fee access dates, disclaimer."""
    st.divider()
    with st.expander("Sources"):
        lines = [
            f"- **{p.label}**: "
            + (
                f"[{p.provider}]({p.source_url}), accessed {p.accessed_on}"
                if p.source_url
                else "unverified placeholder"
            )
            for p in providers.values()
            if not p.custom
        ]
        st.markdown(
            "Rates: Banca d'Italia (primary) and ECB (cross-check) daily reference rates, "
            f"loaded from the {source_label}. They are a fair benchmark, not transaction "
            "rates.\n\nFee defaults:\n" + "\n".join(lines)
        )
    st.caption(f"[Code and method]({REPO_URL})")


def main() -> None:
    """Page layout: a one-line why, fees, then one tab per question."""
    st.set_page_config(page_title="FX Conversion-Cost Analyser", page_icon="💶")
    st.html(f"<style>{CSS}</style>")
    panel, source_label = load_rates()
    wide = rates_wide(panel)
    defaults = load_providers(SETTINGS.config_dir)
    personas = load_personas(SETTINGS.config_dir)
    names = load_currencies(SETTINGS.config_dir).names
    wide = wide[[q for q in names if q in wide.columns]]
    first: date = wide.index.min().date()
    latest: date = wide.index.max().date()
    span = round((latest - first).days / 365.25)

    st.markdown(
        '<div class="fx-notice" role="note"><strong>Not financial advice.</strong> '
        "Estimates from official reference rates and public fee pages. Check your "
        "provider's actual rates and fees before you convert.</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<span class="fx-pill">FX cost analyser · {span} years of data</span>',
        unsafe_allow_html=True,
    )
    st.title("What does converting euros really cost?")
    st.markdown(
        '<p class="fx-lead">The fee is hidden in the exchange rate, and the rate moves every '
        f"day. This page measures both in euros, on official daily rates from {first:%Y} to "
        f"{latest:%Y}.</p>",
        unsafe_allow_html=True,
    )

    providers, adjusted, mix, warnings = current_providers(defaults)
    for w in warnings:
        st.warning(w, icon="⚠️")
    if adjusted or CUSTOM_KEY in providers or mix is not None:
        st.info(
            "Results use **Adjusted** fees or your own option. "
            "The link in your address bar reopens this exact scenario."
        )

    tabs = st.tabs(TABS)
    with tabs[0]:
        cost_view(providers, adjusted, mix, personas, wide)
    with tabs[1]:
        split_view(wide)
    with tabs[2]:
        weekend_view(wide, providers)
    with tabs[3]:
        forecast_view(wide)
    footer(providers, source_label)


main()
