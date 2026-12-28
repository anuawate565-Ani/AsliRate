"""Theme-aware Plotly chart builders for AsliRate."""

from __future__ import annotations

from decimal import Decimal

import plotly.graph_objects as go

from asli_rate.domain.schemas import Analysis, Offer
from ui.helpers import cost_breakdown_components, fmt_money


def _palette(theme: str) -> dict[str, str]:
    if theme == "dark":
        return {
            "bg": "#15161B",
            "fg": "#F5F5FA",
            "muted": "#B4B5C4",
            "grid": "#2A2B36",
            "violet": "#9278FF",
            "cyan": "#56D5FA",
            "amber": "#FFD07A",
            "green": "#5FE0B0",
            "rose": "#FF99AA",
        }
    return {
        "bg": "#FFFFFF",
        "fg": "#171629",
        "muted": "#545268",
        "grid": "#DFDBEB",
        "violet": "#6638D6",
        "cyan": "#036B89",
        "amber": "#B4690E",
        "green": "#0F6E4A",
        "rose": "#AD2039",
    }


def build_cost_breakdown_figure(offer: Offer, analysis: Analysis, *, theme: str = "light") -> go.Figure:
    """Horizontal stacked bar reconciling exactly to all_in_cost_rs without double-counting tax."""
    p = _palette(theme)
    parts = cost_breakdown_components(offer, analysis)
    segments: list[tuple[str, Decimal, str]] = [
        ("Interest", parts["interest_rs"], p["violet"]),
        ("Upfront fees (ex-tax)", parts["upfront_ex_tax_rs"], p["cyan"]),
        ("Financed charges (ex-tax)", parts["financed_ex_tax_rs"], p["amber"]),
        ("Disclosed tax (GST)", parts["gst_rs"], p["green"]),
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
        height=180,
        paper_bgcolor=p["bg"],
        plot_bgcolor=p["bg"],
        font={"color": p["fg"], "family": "Inter, Segoe UI, system-ui, sans-serif", "size": 12},
        margin={"l": 12, "r": 16, "t": 16, "b": 42},
        legend={"orientation": "h", "yanchor": "bottom", "y": -0.52, "x": 0, "font": {"color": p["muted"]}},
        xaxis={"title": "Rupees (INR)", "tickformat": ",.0f", "zeroline": True, "gridcolor": p["grid"], "color": p["muted"]},
        yaxis={"title": "", "showticklabels": False},
        showlegend=True,
    )
    return fig


def build_cost_curve_figure(analysis: Analysis, *, theme: str = "light") -> go.Figure:
    """Three-line cumulative cost curve: advertised vs structure vs credit paths."""
    p = _palette(theme)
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
            line={"color": p["green"], "width": 2, "dash": "dash"},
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
            line={"color": p["amber"], "width": 2, "dash": "dot"},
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
            line={"color": p["violet"], "width": 3},
            customdata=crd_text,
            hovertemplate="Month %{x}<br>Credit path: %{customdata}<extra></extra>",
        )
    )
    fig.update_layout(
        height=310,
        paper_bgcolor=p["bg"],
        plot_bgcolor=p["bg"],
        font={"color": p["fg"], "family": "Inter, Segoe UI, system-ui, sans-serif", "size": 12},
        margin={"l": 12, "r": 16, "t": 16, "b": 46},
        hovermode="x unified",
        legend={"orientation": "h", "yanchor": "bottom", "y": -0.34, "x": 0, "font": {"color": p["muted"]}},
        xaxis={"title": "Month", "dtick": max(1, (max(months) // 12) or 1), "gridcolor": p["grid"], "color": p["muted"]},
        yaxis={"title": "Cumulative cash flow (INR)", "tickformat": ",.0f", "zeroline": True, "gridcolor": p["grid"], "color": p["muted"]},
    )
    return fig
