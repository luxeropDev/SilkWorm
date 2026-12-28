"""Statistical charts."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from config.settings import HIGH_THRESHOLD, LEVEL_LABELS, MEDIUM_THRESHOLD
from core.text import day_time, number, transactions
from ui.theme import ACCENT, CREAM, FONT, LEVEL_COLORS, LEVEL_SYMBOLS, LINE, MUTED, TEXT

CONFIG = {"displayModeBar": False, "scrollZoom": False}
_MAX_LOW_POINTS = 5000
_AMOUNT_TICKS = {10 ** 2: "100", 10 ** 3: "1 тыс.", 10 ** 4: "10 тыс.", 10 ** 5: "100 тыс.", 10 ** 6: "1 млн",
                 10 ** 7: "10 млн", 10 ** 8: "100 млн", 10 ** 9: "1 млрд"}


def style(figure: go.Figure, height: int, **layout) -> go.Figure:
    figure.update_layout(
        height=height, margin=dict(l=8, r=8, t=8, b=8), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT, size=13, color=MUTED), dragmode=False,
        hoverlabel=dict(bgcolor=TEXT, bordercolor=TEXT, font=dict(family=FONT, color=CREAM, size=13), align="left"),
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
        details = part[["transaction_id", "sender_account", "receiver_account", "risk_score"]].astype(str)
        details = details.assign(amount=part["amount"].map(number), time=part["timestamp"].map(day_time)).to_numpy()
        symbol = LEVEL_SYMBOLS[level]
        if direction_of is not None:
            symbol = [LEVEL_SYMBOLS[level] + ("" if sender == direction_of else "-open") for sender in part["sender_account"]]
        figure.add_scatter(
            x=part["timestamp"], y=part["amount"], mode="markers", name=f"{LEVEL_LABELS[level]} риск", customdata=details,
            marker=dict(color=LEVEL_COLORS[level], symbol=symbol, size=5 if level == "Low" else 9,
                        opacity=0.55 if level == "Low" else 1,
                        line=dict(width=1 if direction_of is None else 1.5,
                                  color=CREAM if direction_of is None else LEVEL_COLORS[level])),
            hovertemplate="<b>%{customdata[0]}</b>, оценка %{customdata[3]}<br>%{customdata[1]} → %{customdata[2]}"
                          "<br>%{customdata[4]} ₸<br>%{customdata[5]}<extra></extra>")
    style(figure, height)
    figure.update_yaxes(type="log", title=dict(text="Сумма, ₸", font=dict(size=12)),
                        tickvals=list(_AMOUNT_TICKS), ticktext=list(_AMOUNT_TICKS.values()))
    return figure.update_xaxes(showgrid=False, tickformat="%d.%m")


def score_histogram(scores: pd.Series, height: int = 230) -> go.Figure:
    """Transactions per ten-point score band, on a log axis because most score near zero."""
    band = (scores // 10).clip(upper=9)
    counts = band.value_counts().reindex(range(10), fill_value=0)
    labels = [f"{10 * n}–{10 * n + 9}" if n < 9 else "90–100" for n in range(10)]
    level = ["Low" if 10 * n < MEDIUM_THRESHOLD else "Medium" if 10 * n < HIGH_THRESHOLD else "High" for n in range(10)]
    figure = go.Figure(go.Bar(
        x=labels, y=counts, width=0.62, marker=dict(color=[LEVEL_COLORS[name] for name in level], cornerradius=3),
        customdata=[f"{transactions(n)}, {LEVEL_LABELS[name].lower()} риск" for n, name in zip(counts, level, strict=True)],
        text=[number(n) if n else "" for n in counts], textposition="outside", cliponaxis=False,
        textfont=dict(color=TEXT), hovertemplate="Оценка %{x}: %{customdata}<extra></extra>"))
    style(figure, height, showlegend=False, margin=dict(l=8, r=8, t=22, b=8))
    figure.update_yaxes(type="log", visible=False)
    return figure.update_xaxes(showgrid=False, tickangle=0, tickfont=dict(size=11), title=dict(text="Оценка риска", font=dict(size=12)))


def indicator_bars(counts: pd.Series, height: int = 250) -> go.Figure:
    counts = counts.sort_values()
    figure = go.Figure(go.Bar(
        x=counts.values, y=counts.index, orientation="h", width=0.55, marker=dict(color=ACCENT, cornerradius=3),
        text=[number(n) for n in counts], customdata=[transactions(n) for n in counts], textposition="outside", cliponaxis=False, textfont=dict(color=TEXT),
        hovertemplate="%{y}: %{customdata}<extra></extra>"))
    style(figure, height, showlegend=False, margin=dict(l=8, r=40, t=4, b=4))
    figure.update_xaxes(visible=False)
    return figure.update_yaxes(tickfont=dict(color=TEXT), showgrid=False)
