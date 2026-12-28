"""Theme-aware Plotly chart builders for AsliRate (§14.1, §14.2 items 6–7)."""

from __future__ import annotations

from decimal import Decimal

import plotly.graph_objects as go

from asli_rate.domain.schemas import Analysis, Offer
from ui.helpers import cost_breakdown_components, fmt_money


def build_cost_breakdown_figure(offer: Offer, analysis: Analysis) -> go.Figure:
    """Horizontal stacked bar reconciling exactly to all_in_cost_rs without double-counting tax."""
    parts = cost_breakdown_components(offer, analysis)
    segments: list[tuple[str, Decimal, str]] = [
        ("Interest", parts["interest_rs"], "#6D28D9"),
        ("Upfront fees (ex-tax)", parts["upfront_ex_tax_rs"], "#0F766E"),
        ("Financed charges (ex-tax)", parts["financed_ex_tax_rs"], "#D97706"),
        ("Disclosed tax (GST)", parts["gst_rs"], "#2563EB"),
    ]
    fig = go.Figure()
    for label, amount, color in segments:
        if amount <= Decimal("0.00") and label != "Interest":
            continue
        fig.add_trace(
            go.Bar(
                name=label,
                y=["All-in cost"],
                x=[float(amount)],
                orientation="h",
                marker_color=color,
                hovertemplate=f"{label}: {fmt_money(amount)}<extra></extra>",
                text=[fmt_money(amount, show_paise=False) if amount > Decimal("0.00") else ""],
                textposition="inside",
            )
        )
    fig.update_layout(
        barmode="stack",
        height=175,
        margin={"l": 12, "r": 16, "t": 18, "b": 38},
        legend={"orientation": "h", "yanchor": "bottom", "y": -0.55, "x": 0},
        xaxis={"title": "Rupees (INR)", "tickformat": ",.0f", "zeroline": True},
        yaxis={"title": "", "showticklabels": False},
        showlegend=True,
    )
    return fig


def build_cost_curve_figure(analysis: Analysis) -> go.Figure:
    """Three-line cumulative cost curve: advertised vs structure vs credit paths (§10.10)."""
    months = [pt.month for pt in analysis.cost_curve]
    adv_vals = [float(pt.cum_advertised_rs) for pt in analysis.cost_curve]
    str_vals = [float(pt.cum_structure_rs) for pt in analysis.cost_curve]
    crd_vals = [float(pt.cum_credit_rs) for pt in analysis.cost_curve]
    adv_text = [fmt_money(pt.cum_advertised_rs, signed=True) for pt in analysis.cost_curve]
    str_text = [fmt_money(pt.cum_structure_rs, signed=True) for pt in analysis.cost_curve]
    crd_text = [fmt_money(pt.cum_credit_rs, signed=True) for pt in analysis.cost_curve]

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            name="Advertised schedule",
            x=months,
            y=adv_vals,
            mode="lines",
            line={"color": "#0F766E", "width": 2, "dash": "dash"},
            customdata=adv_text,
            hovertemplate="Month %{x}<br>Advertised: %{customdata}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            name="Structure path",
            x=months,
            y=str_vals,
            mode="lines",
            line={"color": "#D97706", "width": 2, "dash": "dot"},
            customdata=str_text,
            hovertemplate="Month %{x}<br>Structure: %{customdata}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            name="Credit path (all-in)",
            x=months,
            y=crd_vals,
            mode="lines",
            line={"color": "#6D28D9", "width": 3},
            customdata=crd_text,
            hovertemplate="Month %{x}<br>Credit path: %{customdata}<extra></extra>",
        )
    )
    fig.update_layout(
        height=320,
        margin={"l": 12, "r": 16, "t": 18, "b": 44},
        hovermode="x unified",
        legend={"orientation": "h", "yanchor": "bottom", "y": -0.32, "x": 0},
        xaxis={"title": "Month", "dtick": max(1, (max(months) // 12) or 1)},
        yaxis={"title": "Cumulative cash flow (INR)", "tickformat": ",.0f", "zeroline": True},
    )
    return fig
