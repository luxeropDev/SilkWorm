"""Statistical charts."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from config.settings import HIGH_THRESHOLD, MEDIUM_THRESHOLD
from ui.theme import ACCENT, BACKGROUND, FONT, LEVEL_COLORS, LEVEL_SYMBOLS, LINE, MUTED, SURFACE, TEXT

CONFIG = {"displayModeBar": False, "scrollZoom": False}
_MAX_LOW_POINTS = 5000


def style(figure: go.Figure, height: int, **layout) -> go.Figure:
    figure.update_layout(
        height=height, margin=dict(l=8, r=8, t=8, b=8), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT, size=13, color=MUTED), dragmode=False,
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=LINE, font=dict(family=FONT, color=TEXT, size=13), align="left"),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, title=None, itemsizing="constant"))
    figure.update_xaxes(gridcolor=LINE, linecolor=LINE, zeroline=False, automargin=True)
    figure.update_yaxes(gridcolor=LINE, linecolor=LINE, zeroline=False, automargin=True)
    return figure.update_layout(**layout)


def transaction_map(table: pd.DataFrame, direction_of: str | None = None, height: int = 380) -> go.Figure:
    """Every transaction by time and amount (log scale); riskier ones are drawn on top."""
    figure = go.Figure()
    for level in ("Low", "Medium", "High"):
        part = table[table["risk_level"] == level]
        if level == "Low" and len(part) > _MAX_LOW_POINTS:
            part = part.sample(_MAX_LOW_POINTS, random_state=0)
        if part.empty:
            continue
        details = part[["transaction_id", "sender_account", "receiver_account", "risk_score"]].astype(str).to_numpy()
        symbol = LEVEL_SYMBOLS[level]
        if direction_of is not None:
            symbol = [LEVEL_SYMBOLS[level] + ("" if sender == direction_of else "-open") for sender in part["sender_account"]]
        figure.add_scatter(
            x=part["timestamp"], y=part["amount"], mode="markers", name=f"{level} risk", customdata=details,
            marker=dict(color=LEVEL_COLORS[level], symbol=symbol, size=5 if level == "Low" else 9,
                        opacity=0.55 if level == "Low" else 1,
                        line=dict(width=1 if direction_of is None else 1.5,
                                  color=BACKGROUND if direction_of is None else LEVEL_COLORS[level])),
            hovertemplate="<b>%{customdata[0]}</b>, score %{customdata[3]}<br>%{customdata[1]} → %{customdata[2]}"
                          "<br>%{y:,.0f} KZT<br>%{x|%d %b %H:%M}<extra></extra>")
    style(figure, height)
    figure.update_yaxes(type="log", title=dict(text="Amount, KZT", font=dict(size=12)), dtick=1, tickformat="~s")
    return figure.update_xaxes(showgrid=False, tickformat="%d %b")


def score_histogram(scores: pd.Series, height: int = 230) -> go.Figure:
    """Transactions per ten-point score band, on a log axis because most score near zero."""
    band = (scores // 10).clip(upper=9)
    counts = band.value_counts().reindex(range(10), fill_value=0)
    labels = [f"{10 * n}-{10 * n + 9}" if n < 9 else "90-100" for n in range(10)]
    level = ["Low" if 10 * n < MEDIUM_THRESHOLD else "Medium" if 10 * n < HIGH_THRESHOLD else "High" for n in range(10)]
    figure = go.Figure(go.Bar(
        x=labels, y=counts, width=0.62, marker=dict(color=[LEVEL_COLORS[name] for name in level], cornerradius=3),
        customdata=level, text=[f"{n:,}" if n else "" for n in counts], textposition="outside", cliponaxis=False,
        textfont=dict(color=TEXT), hovertemplate="Score %{x}: %{y:,} transactions (%{customdata})<extra></extra>"))
    style(figure, height, showlegend=False, margin=dict(l=8, r=8, t=22, b=8))
    figure.update_yaxes(type="log", visible=False)
    return figure.update_xaxes(showgrid=False, tickangle=0, tickfont=dict(size=11), title=dict(text="Risk score", font=dict(size=12)))


def indicator_bars(counts: pd.Series, height: int = 250) -> go.Figure:
    counts = counts.sort_values()
    figure = go.Figure(go.Bar(
        x=counts.values, y=counts.index, orientation="h", width=0.55, marker=dict(color=ACCENT, cornerradius=3),
        text=[f"{n:,}" for n in counts], textposition="outside", cliponaxis=False, textfont=dict(color=TEXT),
        hovertemplate="%{y}: %{x:,} transactions<extra></extra>"))
    style(figure, height, showlegend=False, margin=dict(l=8, r=40, t=4, b=4))
    figure.update_xaxes(visible=False)
    return figure.update_yaxes(tickfont=dict(color=TEXT), showgrid=False)
