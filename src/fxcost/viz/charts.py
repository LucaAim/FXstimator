"""Plotly figure builders. Titles state the takeaway; colours are consistent everywhere."""

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from fxcost.analytics.closures import CLOSURE, ORDINARY
from fxcost.analytics.splitting import LUMP_RANDOM, strategy_label
from fxcost.domain.costs import CostBreakdown
from fxcost.domain.sensitivity import SweepPoint

FONT = "Inter, Segoe UI, Helvetica, Arial, sans-serif"
TEXT = "#111111"
MUTED = "#6B7280"
GRID = "#EEF0F3"
KIND_COLORS = {ORDINARY: "#9ca3af", CLOSURE: "#d62728"}
STRATEGY_COLORS = {
    LUMP_RANDOM: "#d62728",
    strategy_label(2): "#ff7f0e",
    strategy_label(4): "#17becf",
    strategy_label(12): "#1f77b4",
}
COMPONENT_LABELS = {
    "markup_eur": "Markup",
    "over_allowance_eur": "Over allowance",
    "weekend_eur": "Weekend surcharge",
    "fixed_eur": "Fixed fees",
    "plan_eur": "Plan fee",
}
COMPONENT_COLORS = {
    "markup_eur": "#4c78a8",
    "over_allowance_eur": "#f58518",
    "weekend_eur": "#e45756",
    "fixed_eur": "#72b7b2",
    "plan_eur": "#b279a2",
}


def _style(fig: go.Figure, title: str, *, height: int = 380) -> go.Figure:
    """House style. An empty title leaves the heading to the page (it wraps on phones)."""
    if title:
        fig.update_layout(
            title={
                "text": title,
                "x": 0,
                "xanchor": "left",
                "font": {"size": 18, "color": TEXT, "weight": 600},
            }
        )
    fig.update_layout(
        font={"family": FONT, "size": 13, "color": TEXT},
        plot_bgcolor="white",
        paper_bgcolor="white",
        height=height,
        margin={"l": 10, "r": 50, "t": 70 if title else 10, "b": 40},
        legend={"orientation": "h", "y": -0.18, "x": 0},
    )
    axis = {
        "gridcolor": GRID,
        "zeroline": False,
        "automargin": True,
        "linecolor": GRID,
        "tickfont": {"color": MUTED},
        "title_font": {"color": MUTED},
    }
    fig.update_xaxes(**axis)
    fig.update_yaxes(**axis)
    return fig


def cost_breakdown_bar(
    costs: Mapping[str, CostBreakdown], labels: Mapping[str, str], title: str
) -> go.Figure:
    """Stacked horizontal bars: annual cost per provider split into components."""
    keys = sorted(costs, key=lambda k: costs[k].total_eur, reverse=True)
    names = [labels[k] for k in keys]
    fig = go.Figure()
    for comp, label in COMPONENT_LABELS.items():
        values = [float(getattr(costs[k], comp)) for k in keys]
        if not any(values):
            continue
        fig.add_bar(
            y=names,
            x=values,
            name=label,
            orientation="h",
            marker_color=COMPONENT_COLORS[comp],
            hovertemplate="%{y}: €%{x:,.2f}<extra>" + label + "</extra>",
        )
    for name, k in zip(names, keys, strict=True):
        fig.add_annotation(
            y=name,
            x=float(costs[k].total_eur),
            text=f"€{costs[k].total_eur:,.0f}",
            showarrow=False,
            xanchor="left",
            xshift=6,
        )
    fig.update_layout(barmode="stack")
    fig.update_xaxes(title="EUR per year", tickprefix="€")
    return _style(fig, title, height=120 + 60 * len(keys))


def closure_histogram(returns: pd.DataFrame, quote: str, title: str) -> go.Figure:
    """Overlaid density histograms of |log return| on ordinary days vs over closures."""
    fig = go.Figure()
    for kind in (ORDINARY, CLOSURE):
        values = returns.loc[returns["kind"] == kind, "log_ret"].abs() * 100
        fig.add_histogram(
            x=values,
            name=kind.capitalize(),
            histnorm="probability density",
            marker_color=KIND_COLORS[kind],
            opacity=0.6,
            nbinsx=60,
        )
    fig.update_layout(barmode="overlay")
    fig.update_xaxes(title=f"Absolute move in EUR/{quote}, %", ticksuffix="%")
    fig.update_yaxes(title="Density")
    return _style(fig, title)


def closure_ecdf(returns: pd.DataFrame, quote: str, title: str) -> go.Figure:
    """Share of moves larger than x, ordinary days vs closures (log y)."""
    fig = go.Figure()
    for kind in (ORDINARY, CLOSURE):
        values = np.sort(returns.loc[returns["kind"] == kind, "log_ret"].abs().to_numpy() * 100)
        if values.size == 0:
            continue
        exceed = 1 - np.arange(values.size) / values.size
        fig.add_scatter(
            x=values,
            y=exceed,
            mode="lines",
            name=kind.capitalize(),
            line={"color": KIND_COLORS[kind], "width": 2.5},
        )
    fig.update_xaxes(title=f"Move in EUR/{quote} larger than, %", ticksuffix="%")
    fig.update_yaxes(title="Share of moves", type="log", tickformat=".1%")
    return _style(fig, title)


def splitting_fan(summary: pd.DataFrame, title: str) -> go.Figure:
    """Range of outcomes per strategy: 5-95% whisker, 25-75% box, median tick."""
    order = [LUMP_RANDOM, *[s for s in summary["strategy"] if s != LUMP_RANDOM]]
    by = summary.set_index("strategy").loc[order]
    fig = go.Figure()
    for strategy, row in by.iterrows():
        color = STRATEGY_COLORS.get(str(strategy), "#7f7f7f")
        name = str(strategy)
        fig.add_scatter(
            x=[row["p5_pct"], row["p95_pct"]],
            y=[name, name],
            mode="lines",
            line={"color": color, "width": 2},
            showlegend=False,
            hoverinfo="skip",
        )
        fig.add_scatter(
            x=[row["p25_pct"], row["p75_pct"]],
            y=[name, name],
            mode="lines",
            line={"color": color, "width": 14},
            showlegend=False,
            hovertemplate=f"{name}<br>25–75%: %{{x:.2f}}%<extra></extra>",
        )
        fig.add_scatter(
            x=[row["p50_pct"]],
            y=[name],
            mode="markers",
            marker={"color": "white", "size": 9, "line": {"color": color, "width": 2}},
            showlegend=False,
            hovertemplate=(
                f"{name}<br>median %{{x:.2f}}%<br>5th pct {row['p5_pct']:.2f}%"
                f"<br>worst {row['worst_pct']:.2f}%<extra></extra>"
            ),
        )
    fig.add_vline(x=0, line={"color": "#6b7280", "dash": "dot"})
    fig.update_xaxes(title="Currency received vs converting everything today, %", ticksuffix="%")
    fig.update_yaxes(autorange="reversed")
    return _style(fig, title, height=140 + 55 * len(order))


def forecast_ratio_bar(results: pd.DataFrame, title: str) -> go.Figure:
    """RMSE relative to the random walk per model and horizon (1.0 = no better)."""
    fig = go.Figure()
    challengers = results[results["model"] != "Random walk"]
    for h, grp in challengers.groupby("horizon_days"):
        fig.add_bar(
            x=grp["model"],
            y=grp["rmse_vs_rw"],
            name=f"{h}-day horizon",
            hovertemplate="%{x}: %{y:.3f}× RW RMSE<extra></extra>",
        )
    fig.add_hline(
        y=1.0,
        line={"color": "#111827", "dash": "dash"},
        annotation_text="Tomorrow = today (random walk)",
        annotation_position="top left",
    )
    low = float(min(0.98, challengers["rmse_vs_rw"].min() - 0.005)) if len(challengers) else 0.98
    fig.update_yaxes(title="Error vs 'no change'", range=[low, None])
    fig.update_layout(barmode="group")
    return _style(fig, title)


def fee_sweep_line(
    points: Sequence[SweepPoint],
    field_label: str,
    color: str,
    title: str,
    reference_eur: float | None = None,
    reference_label: str = "",
    current_value: float | None = None,
) -> go.Figure:
    """Annual cost as one fee varies; optional horizontal line for a competitor."""
    fig = go.Figure()
    fig.add_scatter(
        x=[float(p.value) for p in points],
        y=[float(p.total_eur) for p in points],
        mode="lines",
        line={"color": color, "width": 3},
        name="Annual cost",
        hovertemplate=f"{field_label} %{{x:.2f}} → €%{{y:,.0f}}<extra></extra>",
    )
    if reference_eur is not None:
        fig.add_hline(
            y=reference_eur,
            line={"color": "#6b7280", "dash": "dash"},
            annotation_text=reference_label,
            annotation_position="top left",
        )
    if current_value is not None:
        fig.add_vline(x=current_value, line={"color": color, "dash": "dot"})
    fig.update_xaxes(title=field_label)
    fig.update_yaxes(title="EUR per year", tickprefix="€")
    return _style(fig, title)
