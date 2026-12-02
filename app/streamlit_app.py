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
REFERENCE_QUOTE = "USD"
SPLIT_AMOUNT_EUR = 50_000
SPLIT_PARTS = 12
TABS = [
    "① What will it cost me?",
    "② Should I split a big payment?",
    "③ Does the weekend matter?",
    "④ Can I wait for a better rate?",
]
CSS = """
<style>
.fx-kicker {color:#0B5FFF; font-weight:600; font-size:0.78rem; letter-spacing:0.05em;
            text-transform:uppercase; margin-bottom:0.2rem;}
.fx-num {font-size:2.1rem; font-weight:700; line-height:1.1; color:#111111;}
.fx-label {color:#6B7280; font-size:0.88rem; line-height:1.35; margin-bottom:0.6rem;}
.fx-step {font-size:1.6rem; font-weight:700; color:#0B5FFF; line-height:1;}
</style>
"""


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


def answer(verdict: Verdict) -> None:
    """The plain answer, first thing under each question."""
    with st.container(border=True):
        text, number = st.columns([3, 1], vertical_alignment="center")
        text.markdown('<div class="fx-kicker">The short answer</div>', unsafe_allow_html=True)
        text.markdown(f"#### {verdict.headline}")
        text.markdown(verdict.detail)
        number.markdown(
            f'<div class="fx-num">{verdict.key_number}</div>'
            f'<div class="fx-label">{verdict.key_label}</div>',
            unsafe_allow_html=True,
        )


def card(kicker: str, number: str, label: str, text: str, where: str) -> None:
    """One finding on the overview strip."""
    with st.container(border=True, height="stretch"):
        st.markdown(
            f'<div class="fx-kicker">{kicker}</div><div class="fx-num">{number}</div>'
            f'<div class="fx-label">{label}</div>',
            unsafe_allow_html=True,
        )
        st.markdown(f"**{text}**")
        st.caption(where)


def year_of_conversions(
    persona: Persona, wide: pd.DataFrame, year: int | None = None
) -> tuple[list[Conversion], int]:
    """The persona's conversions in `year` (default: latest complete year in the data)."""
    fixing_dates = {ts.date() for ts in wide[persona.quote].dropna().index}
    years = full_years(fixing_dates) or sorted({d.year for d in fixing_dates})
    chosen = year if year in years else years[-1]
    return persona_conversions(persona, chosen, fixing_dates), chosen


def yearly_costs(
    persona: Persona, providers: dict[str, Provider], wide: pd.DataFrame
) -> tuple[dict[str, CostBreakdown], Decimal, int]:
    """Annual cost per provider for a persona in the latest complete year."""
    convs, year = year_of_conversions(persona, wide)
    return cost_by_provider(convs, providers), sum((c.amount_eur for c in convs), Decimal(0)), year


def weekend_surcharge(providers: dict[str, Provider]) -> tuple[float | None, str]:
    """The largest weekend surcharge among the providers, to compare with the actual risk."""
    charging = [p for p in providers.values() if p.fees.weekend_surcharge_pct > 0]
    if not charging:
        return None, ""
    top = max(charging, key=lambda p: p.fees.weekend_surcharge_pct)
    return float(top.fees.weekend_surcharge_pct), top.label


def overview(
    providers: dict[str, Provider],
    adjusted: set[str],
    personas: dict[str, Persona],
    wide: pd.DataFrame,
) -> None:
    """Four findings in plain words, computed from the data with default inputs."""
    quote = REFERENCE_QUOTE if REFERENCE_QUOTE in wide.columns else wide.columns[0]
    rates = wide[quote].dropna()
    cols = st.columns(4)
    with cols[0]:
        savings = {}
        for key in ("sme", "student"):
            if key in personas:
                costs, _, year = yearly_costs(personas[key], providers, wide)
                totals = [c.total_eur for c in costs.values()]
                savings[key] = max(totals) - min(totals)
        sme, student = savings.get("sme", Decimal(0)), savings.get("student", Decimal(0))
        unverified = [
            p.label for k, p in providers.items() if not (p.verified or p.custom or k in adjusted)
        ]
        placeholder = (
            f" · {', '.join(unverified)} fee is a placeholder until you set yours"
            if unverified
            else ""
        )
        card(
            "1 · Who you convert with",
            insights.eur(sme),
            f"a year between the cheapest and dearest provider for a business paying "
            f"€50,000 a month ({insights.eur(student)} for a student sending €500)",
            "The provider is the biggest lever you control.",
            f"Your own numbers: tab ① · fees as set in the sidebar, {year}{placeholder}",
        )
    with cols[1]:
        window = SETTINGS.splitting_window_days
        parts = min(SPLIT_PARTS, window)
        v = insights.split_verdict(
            cached_split(rates, (parts,), window), parts, float(SPLIT_AMOUNT_EUR)
        )
        card(
            "2 · How you convert",
            v.key_number,
            f"less lost in a bad month by converting €50,000 in {parts} parts over "
            f"{window} business days instead of all at once",
            "Splitting won't beat the market, but it protects you from bad timing.",
            f"EUR/{quote} · tab ②",
        )
    with cols[2]:
        surcharge, who = weekend_surcharge(providers)
        v = insights.weekend_verdict(rates, SETTINGS.large_move_thresholds[0], surcharge, who)
        card(
            "3 · When you convert",
            v.key_number,
            "how much more the rate moves over a weekend than between two weekdays",
            v.headline + (" A weekend fee usually costs more than the risk." if surcharge else ""),
            f"EUR/{quote} · tab ③",
        )
    with cols[3]:
        v = insights.forecast_verdict(cached_forecast(rates))
        card(
            "4 · Waiting for a better rate",
            v.key_number,
            "prediction rules that beat assuming tomorrow's rate equals today's",
            v.headline,
            f"EUR/{quote} · tab ④",
        )


def how_to_use() -> None:
    """Three steps, so a first-time visitor knows where to click."""
    st.markdown("### How to use this page")
    steps = [
        (
            "Pick your situation",
            "In tab ①, choose student, traveller or business, or type your own monthly "
            "amount and currency.",
        ),
        (
            "Check the fees",
            "Defaults come from public fee pages. Open **Your fees** in the sidebar to type in "
            "your bank's fees, or switch on **Add my bank**.",
        ),
        (
            "Read the answer",
            "Each tab opens with a plain answer in euros; the chart and the method are below "
            "it. The page address saves your settings, so you can share it.",
        ),
    ]
    for i, (col, (title, text)) in enumerate(zip(st.columns(3), steps, strict=True), start=1):
        with col:
            st.markdown(f'<div class="fx-step">{i}</div>', unsafe_allow_html=True)
            st.markdown(f"**{title}**  \n{text}")


def persona_picker(personas: dict[str, Persona], quotes: list[str]) -> Persona:
    """Persona select, or a custom monthly amount."""
    keys = [*personas, CUSTOM_PERSONA]
    choice = st.radio(
        "Your situation",
        keys,
        horizontal=True,
        format_func=lambda k: "My own amount" if k == CUSTOM_PERSONA else personas[k].label,
    )
    if choice != CUSTOM_PERSONA:
        persona = personas[choice]
        col1, col2 = st.columns([1, 3])
        quote = col1.selectbox(
            "Currency", quotes, index=quotes.index(persona.quote) if persona.quote in quotes else 0
        )
        col2.markdown(f"<br>{persona.description}", unsafe_allow_html=True)
        return persona.model_copy(update={"quote": quote})
    col1, col2 = st.columns([1, 3])
    quote = col1.selectbox("Currency", quotes)
    amount = col2.number_input(
        "Amount per month (€)", min_value=10, max_value=1_000_000, value=1_000, step=100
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
    personas: dict[str, Persona],
    wide: pd.DataFrame,
) -> None:
    """Annual cost per provider, breakdown and break-even."""
    st.subheader("What will converting cost me in a year?")
    st.caption(
        "Costs are measured against the official daily exchange rate, i.e. what you would get "
        "with no fees at all. The difference is what the provider keeps."
    )
    persona = persona_picker(personas, list(wide.columns))
    fixing_dates = {ts.date() for ts in wide[persona.quote].dropna().index}
    years = full_years(fixing_dates) or sorted({d.year for d in fixing_dates})
    c1, c2 = st.columns([1, 3])
    year = c1.selectbox("Year", years[::-1])
    chosen = c2.multiselect(
        "Providers to compare",
        list(providers),
        default=list(providers),
        format_func=lambda k: providers[k].label,
    )
    if len(chosen) < 1:
        st.info("Pick at least one provider.")
        return
    shown = {k: providers[k] for k in chosen}
    convs, _ = year_of_conversions(persona, wide, year)
    costs = cost_by_provider(convs, shown)
    volume = sum((c.amount_eur for c in convs), Decimal(0))
    labels = {k: p.label for k, p in shown.items()}
    answer(insights.cost_verdict(costs, labels, volume))

    ranked = sorted(shown, key=lambda k: costs[k].total_eur)
    for col, key in zip(st.columns(len(ranked)), ranked, strict=True):
        col.metric(shown[key].label, f"€{costs[key].total_eur:,.2f}", border=True)
        col.markdown(status_badge(shown[key], adjusted))
    unverified = [p.label for k, p in shown.items() if not p.verified and k not in adjusted]
    if unverified:
        st.caption(
            f"⚠️ {', '.join(unverified)}: the default fee is a placeholder, not a sourced figure. "
            "Type your bank's real fees in the sidebar under **Your fees**."
        )
    title = f"Where the money goes: {persona.label}, {year}"
    st.plotly_chart(charts.cost_breakdown_bar(costs, labels, title), width="stretch", theme=None)
    if len(ranked) >= 2:
        break_even_panel(shown, ranked, convs, costs)
    with st.expander("How this is calculated"):
        st.markdown(
            f"{len(convs)} conversions, {insights.eur(volume)} converted in {year}, on the "
            "business days in the data. Each provider's cost is its markup on the official "
            "rate, plus any weekend surcharge, fixed fee, markup above a monthly allowance and, "
            "if ticked, the plan subscription. Change any of them in the sidebar."
        )


def break_even_panel(
    shown: dict[str, Provider],
    ranked: list[str],
    convs: list[Conversion],
    costs: dict[str, CostBreakdown],
) -> None:
    """At what fee would one provider match another?"""
    st.markdown("#### What fee would change the answer?")
    st.caption("Pick a provider and one of its fees: we find the level at which it draws level.")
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
    """Lump sum vs tranches."""
    st.subheader("Should I convert a big payment in one go or in parts?")
    st.caption(
        "Say you must convert a large amount within the next few weeks. You can do it all on one "
        "day or in equal parts spread over the period. Here's what each choice would have "
        "given on every possible start date in the data."
    )
    c1, c2, c3, c4 = st.columns(4)
    quote = c1.selectbox("Currency", list(wide.columns), key="split.quote")
    amount = c2.number_input(
        "Amount (€)", min_value=1_000, max_value=10_000_000, value=SPLIT_AMOUNT_EUR, step=1_000
    )
    window = c3.slider(
        "Spread over (business days)",
        5,
        60,
        SETTINGS.splitting_window_days,
        help="About 20 business days is one month.",
    )
    options = [n for n in (2, 4, 12, 20) if n <= window]
    n = c4.selectbox(
        "Number of parts",
        options,
        index=options.index(SPLIT_PARTS) if SPLIT_PARTS in options else len(options) - 1,
    )
    summary = cached_split(wide[quote].dropna(), tuple(options), window)
    answer(insights.split_verdict(summary, n, float(amount)))
    st.plotly_chart(
        charts.splitting_fan(
            summary,
            f"EUR/{quote}: more parts, narrower range of results",
        ),
        width="stretch",
        theme=None,
    )
    with st.expander("How to read this chart"):
        st.markdown(
            "Each bar is the range of results across start dates: the box holds the middle half "
            "(25–75%), the whiskers 90% of cases (5–95%). Results are the foreign currency you "
            "get compared with converting everything at the first day's rate; below zero means "
            "you got less. **Lump sum, random day** is converting everything on one day you "
            "can't pick in advance.\n\n"
            f"{splitting.interpret(summary, n, float(amount))}\n\n"
            "Fees are left out: a percentage markup costs the same either way, but a fixed fee "
            "is paid once per part."
        )


def weekend_view(wide: pd.DataFrame, providers: dict[str, Provider]) -> None:
    """Closure (weekend) risk."""
    st.subheader("Does it matter if I pay at the weekend?")
    st.caption(
        "Currency markets close at the weekend, so some providers add a weekend fee to cover the "
        "risk of the rate jumping before Monday. Is that risk real?"
    )
    quote = st.selectbox("Currency", list(wide.columns), key="wk.quote")
    rates = wide[quote].dropna()
    threshold = SETTINGS.large_move_thresholds[0]
    surcharge, who = weekend_surcharge(providers)
    answer(insights.weekend_verdict(rates, threshold, surcharge, who))
    stats = closures.closure_stats(rates, SETTINGS.large_move_thresholds)
    ratio = closures.closure_ratio(stats)
    fig = charts.closure_ecdf(
        closures.gap_returns(rates),
        quote,
        f"EUR/{quote}: weekend moves are {ratio:.1f}× weekday moves",
    )
    st.plotly_chart(fig, width="stretch", theme=None)
    with st.expander("How to read this chart, and the full table"):
        st.markdown(
            "The chart shows, for each size of move (x), the share of weekends or weekdays with a "
            "move at least that large. The closer a line hugs the left, the calmer the period.\n\n"
            "There is no weekend data: a weekend move is the last official rate before a weekend "
            "or holiday to the first one after it. This is the exposure a provider carries if it "
            "lets customers convert while it can't trade, which is consistent with weekend "
            "surcharges (a hypothesis, not a claim about any company's reasons). "
            "Moves are in % (log returns × 100)."
        )
        table = stats.copy()
        for col in table.columns:
            if col.startswith(("mean", "std", "p9")):
                table[col] = table[col] * 100
        st.dataframe(table.round(3), hide_index=True)


def forecast_view(wide: pd.DataFrame) -> None:
    """Can you time the market?"""
    st.subheader("Can I wait for a better rate?")
    st.caption(
        "Many people hold off converting until the rate looks good. We checked whether past "
        "rates help predict future ones, using only what was known on each day."
    )
    quote = st.selectbox("Currency", list(wide.columns), key="fc.quote")
    results = cached_forecast(wide[quote].dropna())
    answer(insights.forecast_verdict(results))
    st.plotly_chart(
        charts.forecast_ratio_bar(
            results, f"EUR/{quote}: bars above the line predict worse than 'no change'"
        ),
        width="stretch",
        theme=None,
    )
    with st.expander("Method and full results"):
        st.markdown(
            "Two rules are tested against assuming tomorrow's rate equals today's (the *random "
            "walk*): **AR(1)**, which uses yesterday's move, and **Momentum**, which follows the "
            "last 20 days' trend. Each forecast uses only data available that day (rolling "
            "origin). A ratio below 1 would beat the random walk; the Diebold–Mariano p-value "
            "says whether a difference is real. Meese & Rogoff (1983) found the same for "
            "exchange rates.\n\n" + forecastability.conclusion(results)
        )
        cols = ["horizon_days", "model", "rmse_pct", "rmse_vs_rw", "dm_stat", "dm_pvalue"]
        st.dataframe(results[cols].round(4), hide_index=True)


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
    """Page layout: why, what the data says, how to use, then one tab per question."""
    st.set_page_config(page_title="FX Conversion-Cost Analyser", page_icon="💶", layout="wide")
    st.html(CSS)
    panel, source_label = load_rates()
    wide = rates_wide(panel)
    defaults = load_providers(SETTINGS.config_dir)
    personas = load_personas(SETTINGS.config_dir)
    names = load_currencies(SETTINGS.config_dir).names
    wide = wide[[q for q in names if q in wide.columns]]
    first: date = wide.index.min().date()
    latest: date = wide.index.max().date()
    span = round((latest - first).days / 365.25)

    st.title("What does converting euros really cost you?")
    st.markdown(
        "When you pay, send or spend in another currency, most of the cost is **hidden in the "
        "exchange rate**, and the rate itself **moves every day**. This page puts both in "
        f"euros: what you lose to fees, how much timing can swing the result, and what you can "
        f"do about it, tested on every official daily exchange rate of the last {span} years."
    )
    st.caption(
        f"FX Conversion-Cost Analyser · Banca d'Italia reference rates for "
        f"{', '.join(f'EUR/{q}' for q in wide.columns)}, {first:%b %Y} to {latest:%d %b %Y} · "
        "Not financial advice"
    )

    providers, adjusted, warnings = current_providers(defaults)
    for w in warnings:
        st.warning(w, icon="⚠️")
    if adjusted or CUSTOM_KEY in providers:
        st.info(
            "Results use **Adjusted** fees. "
            "The link in your address bar reopens this exact scenario."
        )

    st.markdown(f"### What {span} years of data say")
    overview(providers, adjusted, personas, wide)
    how_to_use()

    st.markdown("### Find your own answer")
    tabs = st.tabs(TABS)
    with tabs[0]:
        cost_view(providers, adjusted, personas, wide)
    with tabs[1]:
        split_view(wide)
    with tabs[2]:
        weekend_view(wide, providers)
    with tabs[3]:
        forecast_view(wide)
    footer(providers, source_label)


main()
