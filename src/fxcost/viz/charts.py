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
TEXT = "#191C1F"
MUTED = "#6B7280"
GRID = "#F0F2F5"
BLUE, VIOLET, PINK, TEAL, AMBER, SLATE = (
    "#2E5BFF",
    "#7B5CFF",
    "#FF4D8D",
    "#00B8A9",
    "#FFB020",
    "#8A94A6",
)
PALETTE = (BLUE, VIOLET, PINK, TEAL, AMBER, SLATE)
KIND_COLORS = {ORDINARY: SLATE, CLOSURE: PINK}
STRATEGY_COLORS = {
    LUMP_RANDOM: PINK,
    strategy_label(2): "#A9B9FF",
    strategy_label(4): "#7A93FF",
    strategy_label(12): BLUE,
    strategy_label(20): "#1C3BB8",
}
COMPONENT_LABELS = {
    "markup_eur": "Markup",
    "over_allowance_eur": "Over allowance",
    "weekend_eur": "Weekend surcharge",
    "fixed_eur": "Fixed fees",
    "plan_eur": "Plan fee",
}
COMPONENT_COLORS = {
    "markup_eur": BLUE,
    "over_allowance_eur": VIOLET,
    "weekend_eur": PINK,
    "fixed_eur": AMBER,
    "plan_eur": TEAL,
}


def _tint(hex_color: str, alpha: float) -> str:
    """'#2E5BFF' -> 'rgba(46,91,255,alpha)' for soft fills."""
    r, g, b = (int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r},{g},{b},{alpha})"


def _style(fig: go.Figure, title: str, *, height: int = 380) -> go.Figure:
    """House style: no chrome, soft grid, rounded bars, white hover cards and smooth
    transitions when the data change. An empty title leaves the heading to the page."""
    if title:
        fig.update_layout(
            title={
                "text": title,
                "x": 0,
                "xanchor": "left",
                "font": {"size": 18, "color": TEXT, "weight": 700},
            }
        )
    fig.update_layout(
        font={"family": FONT, "size": 13, "color": TEXT},
        plot_bgcolor="white",
        paper_bgcolor="white",
        height=height,
        margin={"l": 10, "r": 50, "t": 90 if title else 36, "b": 40},
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.0,
            "x": 0,
            "font": {"color": MUTED},
        },
        barcornerradius=8,
        bargap=0.35,
        hoverlabel={
            "bgcolor": "white",
            "bordercolor": "#E6E8EC",
            "font": {"family": FONT, "color": TEXT, "size": 13},
        },
        transition={"duration": 450, "easing": "cubic-in-out"},
    )
    axis = {
        "gridcolor": GRID,
        "zeroline": False,
        "automargin": True,
        "showline": False,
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
            line={"color": KIND_COLORS[kind], "width": 3},
        )
    fig.update_xaxes(title=f"Move in EUR/{quote} larger than, %", ticksuffix="%")
    fig.update_yaxes(title="Share of moves", type="log", tickformat=".2~%")
    return _style(fig, title)


def splitting_fan(summary: pd.DataFrame, title: str) -> go.Figure:
    """Range of outcomes per strategy: 5-95% whisker, 25-75% box, median tick."""
    order = [LUMP_RANDOM, *[s for s in summary["strategy"] if s != LUMP_RANDOM]]
    by = summary.set_index("strategy").loc[order]
    fig = go.Figure()
    for strategy, row in by.iterrows():
        color = STRATEGY_COLORS.get(str(strategy), SLATE)
        name = str(strategy)
        fig.add_scatter(
            x=[row["p5_pct"], row["p95_pct"]],
            y=[name, name],
            mode="lines",
            line={"color": _tint(color, 0.55), "width": 3},
            showlegend=False,
            hoverinfo="skip",
        )
        fig.add_scatter(
            x=[row["p25_pct"], row["p75_pct"]],
            y=[name, name],
            mode="lines",
            line={"color": color, "width": 18},
            showlegend=False,
            hovertemplate=f"{name}<br>25–75%: %{{x:.2f}}%<extra></extra>",
        )
        fig.add_scatter(
            x=[row["p50_pct"]],
            y=[name],
            mode="markers",
            marker={"color": "white", "size": 11, "line": {"color": color, "width": 3}},
            showlegend=False,
            hovertemplate=(
                f"{name}<br>median %{{x:.2f}}%<br>5th pct {row['p5_pct']:.2f}%"
                f"<br>worst {row['worst_pct']:.2f}%<extra></extra>"
            ),
        )
    fig.add_vline(x=0, line={"color": MUTED, "dash": "dot"})
    fig.update_xaxes(title="Currency received vs converting everything today, %", ticksuffix="%")
    fig.update_yaxes(autorange="reversed")
    return _style(fig, title, height=140 + 55 * len(order))


def forecast_ratio_bar(results: pd.DataFrame, title: str) -> go.Figure:
    """RMSE relative to the random walk per model and horizon (1.0 = no better)."""
    fig = go.Figure()
    challengers = results[results["model"] != "Random walk"]
    for i, (h, grp) in enumerate(challengers.groupby("horizon_days")):
        fig.add_bar(
            x=grp["model"],
            y=grp["rmse_vs_rw"],
            name=f"{h}-day horizon",
            marker_color=PALETTE[i % len(PALETTE)],
            hovertemplate="%{x}: %{y:.3f}× RW RMSE<extra></extra>",
        )
    fig.add_hline(
        y=1.0,
        line={"color": TEXT, "dash": "dot", "width": 1.5},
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
        fill="tozeroy",
        fillcolor=_tint(color, 0.12),
        name="Annual cost",
        hovertemplate=f"{field_label} %{{x:.2f}} → €%{{y:,.0f}}<extra></extra>",
    )
    if reference_eur is not None:
        fig.add_hline(
            y=reference_eur,
            line={"color": MUTED, "dash": "dot", "width": 1.5},
            annotation_text=reference_label,
            annotation_position="top left",
        )
    if current_value is not None:
        fig.add_vline(x=current_value, line={"color": color, "dash": "dot"})
    fig.update_xaxes(title=field_label)
    fig.update_yaxes(title="EUR per year", tickprefix="€")
    return _style(fig, title)
