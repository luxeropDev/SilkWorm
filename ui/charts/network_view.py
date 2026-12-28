"""Network drawings: the neighbourhood of an account and a single traced flow."""

from __future__ import annotations

import math

import networkx as nx
import pandas as pd
import plotly.graph_objects as go

from config.settings import LEVEL_LABELS, MEDIUM_THRESHOLD
from core.network.network_analysis import Neighborhood
from core.text import day_time, number, transfers
from ui.charts.figures import style
from ui.components.elements import channel_label
from ui.theme import CREAM, LEVEL_COLORS, LEVEL_SYMBOLS, MUTED, TEXT

ORDINARY, ELEVATED, PATTERN = "Обычная связь", "Повышенная оценка", "Часть обнаруженной схемы"
EDGE_STYLE = {ORDINARY: ("#c39a80", 1.0), ELEVATED: (LEVEL_COLORS["Medium"], 1.6), PATTERN: (LEVEL_COLORS["High"], 2.2)}


def _connections(graph: nx.MultiDiGraph, pattern_ids: set[str]) -> dict[tuple[str, str], dict]:
    """Merge parallel transfers into one drawn connection per direction."""
    merged: dict[tuple[str, str], dict] = {}
    for sender, receiver, key, data in graph.edges(keys=True, data=True):
        if sender == receiver:
            continue
        item = merged.setdefault((sender, receiver), {"count": 0, "amount": 0.0, "score": 0, "last": data["timestamp"], "pattern": False})
        item["count"] += 1
        item["amount"] += data["amount"]
        item["score"] = max(item["score"], data["risk_score"])
        item["last"] = max(item["last"], data["timestamp"])
        item["pattern"] |= key in pattern_ids
    for item in merged.values():
        item["kind"] = PATTERN if item["pattern"] else ELEVATED if item["score"] >= MEDIUM_THRESHOLD else ORDINARY
    return merged


def _radial_layout(area: Neighborhood) -> dict[str, tuple[float, float]]:
    """Centre, inner ring, outer ring; second-step accounts sit next to the account they came through."""
    inner = [node for node, step in area.distance.items() if step == 1]
    children = {node: [other for other, parent in area.parent.items() if parent == node and area.distance[other] == 2] for node in inner}
    # Alternate busy and quiet neighbours so that large fans do not pile up on one side.
    ordered = sorted(inner, key=lambda node: (-len(children[node]), node))
    ordered = [node for pair in zip(ordered[: (len(ordered) + 1) // 2], [*reversed(ordered[(len(ordered) + 1) // 2:]), None]) for node in pair if node]
    slots = {node: max(1.0, len(children[node])) for node in ordered}
    total = sum(slots.values()) or 1
    positions, angle = {area.center: (0.0, 0.0)}, math.pi / 2
    for node in ordered:
        width = 2 * math.pi * slots[node] / total
        middle = angle - width / 2
        near = 0.86 if len(ordered) > 10 and len(positions) % 2 else 1.14 if len(ordered) > 10 else 1.0
        positions[node] = (near * math.cos(middle), near * math.sin(middle))
        for index, child in enumerate(children[node]):
            place = angle - width * (index + 0.5) / len(children[node])
            radius = 2.0 + 0.24 * (index % 2 if len(children[node]) > 4 else 0)
            positions[child] = (radius * math.cos(place), radius * math.sin(place))
        angle -= width
    return positions


def _arrow(figure: go.Figure, start, end, color: str, width: float, gap_start: float, gap_end: float) -> None:
    figure.add_annotation(
        x=end[0], y=end[1], ax=start[0], ay=start[1], xref="x", yref="y", axref="x", ayref="y", text="",
        showarrow=True, arrowhead=2, arrowsize=1.1, arrowwidth=width, arrowcolor=color, standoff=gap_end, startstandoff=gap_start)


def neighborhood_figure(area: Neighborhood, accounts: pd.DataFrame, pattern_ids: set[str], height: int = 620) -> go.Figure:
    positions, center = _radial_layout(area), area.center
    connections = _connections(area.graph, pattern_ids)
    figure = go.Figure()
    order = {ORDINARY: 0, ELEVATED: 1, PATTERN: 2}
    middles = []
    for (sender, receiver), item in sorted(connections.items(), key=lambda pair: order[pair[1]["kind"]]):
        # Ordinary links that do not lead towards the centre only hide the structure.
        if item["kind"] == ORDINARY and center not in (sender, receiver) and area.parent.get(sender) != receiver \
                and area.parent.get(receiver) != sender:
            continue
        color, width = EDGE_STYLE[item["kind"]]
        a, b = positions[sender], positions[receiver]
        _arrow(figure, a, b, color, width, 17 if sender == center else 9, 18 if receiver == center else 10)
        # Offset towards the receiver so that opposite directions have separate hover points.
        middles.append((a[0] + 0.6 * (b[0] - a[0]), a[1] + 0.6 * (b[1] - a[1]),
                        f"<b>{sender} → {receiver}</b><br>{transfers(item['count'])}, "
                        f"{number(item['amount'])} ₸<br>Наибольшая оценка {item['score']}, последний {day_time(item['last'])}<br>{item['kind']}"))
    if middles:
        x, y, text = zip(*middles, strict=True)
        figure.add_scatter(x=x, y=y, mode="markers", hovertext=text, hoverinfo="text", showlegend=False,
                           marker=dict(size=12, color="rgba(0,0,0,0)"))
    for level in ("Low", "Medium", "High"):
        names = [node for node in positions if accounts.at[node, "risk_level"] == level]
        if not names:
            continue
        figure.add_scatter(
            x=[positions[n][0] for n in names], y=[positions[n][1] for n in names], mode="markers+text", customdata=names,
            text=["" if n == center else n for n in names],
            textposition=["bottom center" if positions[n][1] <= 0 else "top center" for n in names],
            textfont=dict(size=11, color=TEXT if level != "Low" else MUTED),
            marker=dict(color=LEVEL_COLORS[level], symbol=LEVEL_SYMBOLS[level], opacity=1,
                        size=[24 if n == center else 15 if area.distance[n] == 1 else 11 for n in names],
                        line=dict(width=[3 if n == center else 2 for n in names],
                                  color=[TEXT if n == center else CREAM for n in names])),
            hovertext=[f"<b>{n}</b><br>{LEVEL_LABELS[level]} риск, оценка {accounts.at[n, 'risk_score']}<br>"
                       f"Входящих: {accounts.at[n, 'incoming_count']}, исходящих: {accounts.at[n, 'outgoing_count']}" for n in names],
            hoverinfo="text", showlegend=False, selected=dict(marker=dict(opacity=1)), unselected=dict(marker=dict(opacity=1)))
    # Drawn last, on a background, so that arrows do not cross the name of the account in focus.
    figure.add_annotation(x=0, y=0, yshift=-25, text=f"<b>{center}</b>", showarrow=False, bgcolor=CREAM,
                          borderpad=1, font=dict(size=13, color=TEXT))
    style(figure, height)
    # The axes are independent on purpose: rings become ellipses that use the full width for labels.
    reach = 1.3 if max(area.distance.values()) < 2 else 2.4
    figure.update_xaxes(visible=False, range=[-1.05 * reach, 1.05 * reach])
    return figure.update_yaxes(visible=False, range=[-reach, reach])


def _loop_label(place: tuple[float, float]) -> str:
    """Put labels outside the loop, where no arrow passes."""
    if abs(place[1]) > 0.8:
        return "top center" if place[1] > 0 else "bottom center"
    return "middle right" if place[0] > 0 else "middle left"


def flow_figure(steps: pd.DataFrame, accounts: pd.DataFrame, height: int = 210) -> go.Figure:
    """A traced path in chronological order; a circular one is drawn as a loop."""
    route = [steps["sender_account"].iloc[0], *steps["receiver_account"]]
    circular = route[0] == route[-1]
    nodes = route[:-1] if circular else route
    count = len(nodes)
    if circular:
        height = 420
        places = [(math.cos(math.pi / 2 - 2 * math.pi * n / count), math.sin(math.pi / 2 - 2 * math.pi * n / count)) for n in range(count)]
    else:
        places = [(float(n), 0.0) for n in range(count)]
    figure = go.Figure()
    for index, row in enumerate(steps.itertuples()):
        a, b = places[index], places[(index + 1) % count]
        _arrow(figure, a, b, LEVEL_COLORS[row.risk_level], 2.2, 15, 17)
        middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        if circular:
            label = dict(x=middle[0] * 1.28, y=middle[1] * 1.28, xanchor="left" if middle[0] > 0.05 else "right" if middle[0] < -0.05 else "center")
        else:
            label = dict(x=middle[0], y=0.16, xanchor="center", yanchor="bottom")
        figure.add_annotation(**label, showarrow=False, align="center", font=dict(size=12, color=TEXT),
                              text=f"<b>{number(row.amount)} ₸</b><br><span style='color:{MUTED}'>{day_time(row.timestamp)}, {channel_label(row.channel).lower()}</span>")
    levels = [accounts.at[n, "risk_level"] for n in nodes]
    figure.add_scatter(
        x=[p[0] for p in places], y=[p[1] for p in places], mode="markers+text", customdata=nodes,
        text=[f"<b>{n}</b><br>{accounts.at[n, 'risk_score']}, {LEVEL_LABELS[level].lower()} риск" for n, level in zip(nodes, levels, strict=True)],
        textposition=[_loop_label(p) if circular else "bottom center" for p in places], textfont=dict(size=12, color=TEXT),
        marker=dict(size=22, color=[LEVEL_COLORS[level] for level in levels], symbol=[LEVEL_SYMBOLS[level] for level in levels]),
        hovertemplate="%{customdata}<extra></extra>", cliponaxis=False, showlegend=False)
    style(figure, height)
    if circular:
        figure.update_xaxes(visible=False, range=[-3, 3])
        return figure.update_yaxes(visible=False, range=[-1.6, 1.6], scaleanchor="x", scaleratio=1)
    figure.update_xaxes(visible=False, range=[-0.45, count - 0.55])
    return figure.update_yaxes(visible=False, range=[-0.7, 0.75])
