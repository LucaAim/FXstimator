"""Compute every table and figure behind the README, memo and data card."""

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go

from fxcost.analytics import closures, forecastability, splitting
from fxcost.data.store import rates_wide
from fxcost.data.validate import ValidationReport
from fxcost.domain.costs import cost_by_provider
from fxcost.domain.fees import FieldChange
from fxcost.domain.models import Persona, Provider
from fxcost.domain.schedules import full_years, persona_conversions
from fxcost.domain.sensitivity import break_even, describe
from fxcost.settings import Settings
from fxcost.viz import charts

log = logging.getLogger(__name__)

BREAK_EVEN_PAIRS = (("bank_card", "fintech_standard", "markup_pct"),)
SME_AMOUNT_EUR = 50_000.0


@dataclass
class Report:
    """Tables (DataFrames), sentences and figures produced by one run."""

    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    sentences: dict[str, str] = field(default_factory=dict)
    figures: dict[str, go.Figure] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)


def annual_costs(
    personas: Mapping[str, Persona],
    providers: Mapping[str, Provider],
    year: int,
    fixing_dates: set[date],
    adjusted: set[str],
) -> pd.DataFrame:
    """Annual cost per persona per provider, with breakdown and an Adjusted flag."""
    rows = []
    for persona in personas.values():
        convs = persona_conversions(persona, year, fixing_dates)
        for key, cost in cost_by_provider(convs, providers).items():
            rows.append(
                {
                    "persona": persona.label,
                    "provider": providers[key].label,
                    "status": _status(providers[key], key in adjusted),
                    "conversions": len(convs),
                    "volume_eur": float(sum(c.amount_eur for c in convs)),
                    **{k: float(v) for k, v in cost.as_dict().items()},
                }
            )
    return pd.DataFrame(rows)


def _status(provider: Provider, is_adjusted: bool) -> str:
    if is_adjusted:
        return "Adjusted"
    return "Sourced" if provider.verified else "Unverified"


def break_even_sentences(
    personas: Mapping[str, Persona],
    providers: Mapping[str, Provider],
    year: int,
    fixing_dates: set[date],
) -> pd.DataFrame:
    """Break-even fee for each configured provider pair, per persona."""
    rows = []
    for a, b, fee in BREAK_EVEN_PAIRS:
        if a not in providers or b not in providers:
            continue
        for persona in personas.values():
            convs = persona_conversions(persona, year, fixing_dates)
            result = break_even(convs, providers[a].fees, providers[b].fees, fee)
            current = getattr(providers[a].fees, fee)
            rows.append(
                {
                    "persona": persona.label,
                    "provider_a": providers[a].label,
                    "provider_b": providers[b].label,
                    "fee": fee,
                    "current": float(current),
                    "break_even": None if result.value is None else float(result.value),
                    "sentence": describe(result, providers[a].label, providers[b].label, current),
                }
            )
    return pd.DataFrame(rows)


def build_report(
    panel: pd.DataFrame,
    providers: Mapping[str, Provider],
    personas: Mapping[str, Persona],
    changes: list[FieldChange],
    settings: Settings,
) -> Report:
    """Everything `make report` writes, computed in memory."""
    report = Report()
    wide = rates_wide(panel)
    fixing_dates = {ts.date() for ts in wide.index}
    years = full_years(fixing_dates)
    year = years[-1] if years else max(d.year for d in fixing_dates)
    adjusted = {c.provider for c in changes}

    costs = annual_costs(personas, providers, year, fixing_dates, adjusted)
    report.tables["annual_costs"] = costs
    report.tables["break_even"] = break_even_sentences(personas, providers, year, fixing_dates)
    _cost_figures(report, personas, providers, year, fixing_dates)

    thresholds = settings.large_move_thresholds
    report.tables["closures"] = closures.closure_table(wide, thresholds)
    _closure_figures(report, wide, thresholds)

    _splitting(report, wide, settings)
    _forecastability(report, wide, settings)

    report.meta = {
        "random_seed": settings.random_seed,
        "cost_year": year,
        "data_first": str(min(fixing_dates)),
        "data_last": str(max(fixing_dates)),
        "quotes": list(wide.columns),
        "adjusted_fields": [
            {
                "provider": c.provider,
                "field": c.field,
                "default": str(c.default),
                "current": str(c.current),
            }
            for c in changes
        ],
    }
    return report


def _cost_figures(
    report: Report,
    personas: Mapping[str, Persona],
    providers: Mapping[str, Provider],
    year: int,
    fixing_dates: set[date],
) -> None:
    labels = {k: p.label for k, p in providers.items()}
    for key, persona in personas.items():
        convs = persona_conversions(persona, year, fixing_dates)
        costs = cost_by_provider(convs, providers)
        cheapest = min(costs, key=lambda k: costs[k].total_eur)
        title = f"{persona.label}, {year}: {labels[cheapest]} is cheapest"
        report.figures[f"cost_{key}"] = charts.cost_breakdown_bar(costs, labels, title)


def _closure_figures(report: Report, wide: pd.DataFrame, thresholds: tuple[float, ...]) -> None:
    for quote in wide.columns:
        rates = wide[quote].dropna()
        stats = closures.closure_stats(rates, thresholds)
        ratio = closures.closure_ratio(stats)
        returns = closures.gap_returns(rates)
        title = f"EUR/{quote}: moves over closures are {ratio:.1f}x ordinary-day moves"
        report.figures[f"closures_{quote}"] = charts.closure_ecdf(returns, quote, title)
        share = closures.closure_share_above(stats, thresholds[0])
        report.sentences[f"closures_{quote}"] = (
            f"EUR/{quote}: {share:.1%} of closures (weekends and holidays) saw a move above "
            f"{thresholds[0]:.0%}; average closure move is {ratio:.1f}x an ordinary day's."
        )


def _splitting(report: Report, wide: pd.DataFrame, settings: Settings) -> None:
    frames = []
    for quote in wide.columns:
        outcomes = splitting.split_outcomes(
            wide[quote].dropna(), settings.splitting_tranches, settings.splitting_window_days
        )
        summary = splitting.summarise_outcomes(outcomes)
        summary.insert(0, "quote", quote)
        frames.append(summary)
        if quote == "USD" or (quote == wide.columns[0] and "USD" not in wide.columns):
            n = max(settings.splitting_tranches)
            narrowing = splitting.tail_narrowing(summary, n)
            title = f"EUR/{quote}: {n} tranches narrow the bad tail by {narrowing:.2f} pp"
            report.figures[f"splitting_{quote}"] = charts.splitting_fan(summary, title)
            report.sentences["splitting"] = splitting.interpret(summary, n, SME_AMOUNT_EUR)
    report.tables["splitting"] = pd.concat(frames, ignore_index=True)


def _forecastability(report: Report, wide: pd.DataFrame, settings: Settings) -> None:
    frames = []
    for quote in wide.columns:
        res = forecastability.evaluate(
            wide[quote].dropna(),
            settings.forecast_horizons,
            settings.forecast_min_train,
            settings.momentum_lookback_days,
        )
        res.insert(0, "quote", quote)
        frames.append(res)
    results = pd.concat(frames, ignore_index=True)
    report.tables["forecastability"] = results
    report.sentences["forecastability"] = forecastability.conclusion(results)
    first = wide.columns[0] if "USD" not in wide.columns else "USD"
    report.figures["forecastability"] = charts.forecast_ratio_bar(
        results[results["quote"] == first],
        f"EUR/{first}: no model forecasts better than 'no change'",
    )


def to_markdown(frame: pd.DataFrame, digits: int = 4) -> str:
    """Minimal GitHub-flavoured Markdown table (no extra dependency)."""

    def cell(value: object) -> str:
        if isinstance(value, float | Decimal):
            return f"{value:,.{digits}f}"
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return ""
        return str(value).replace("|", "\\|")

    header = "| " + " | ".join(map(str, frame.columns)) + " |"
    sep = "|" + "|".join("---" for _ in frame.columns) + "|"
    body = ["| " + " | ".join(cell(v) for v in row) + " |" for row in frame.itertuples(index=False)]
    return "\n".join([header, sep, *body]) + "\n"


def write_report(report: Report, out_dir: Path) -> list[Path]:
    """Write Markdown tables, sentences, HTML figures and summary.json."""
    figures_dir = out_dir / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, table in report.tables.items():
        path = out_dir / f"{name}.md"
        path.write_text(
            f"# {name.replace('_', ' ').title()}\n\n{to_markdown(table)}", encoding="utf-8"
        )
        written.append(path)
    for name, fig in report.figures.items():
        path = figures_dir / f"{name}.html"
        fig.write_html(path, include_plotlyjs="cdn", full_html=True)
        written.append(path)
    summary = {**report.meta, "sentences": report.sentences}
    summary_path = out_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, default=str) + "\n", encoding="utf-8")
    written.append(summary_path)
    return written


def validation_markdown(result: ValidationReport) -> str:
    """Validation results for the data card."""
    lines = ["# Validation report", "", "| check | passed | detail |", "|---|---|---|"]
    lines += [f"| {c.name} | {'yes' if c.passed else 'NO'} | {c.detail} |" for c in result.checks]
    lines += ["", "## Coverage", "", to_markdown(result.coverage)]
    lines += ["## Anomalies (|log return| above threshold, kept)", ""]
    lines.append(to_markdown(result.anomalies) if not result.anomalies.empty else "None.\n")
    return "\n".join(lines)
