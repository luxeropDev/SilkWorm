"""Network drawings: the neighbourhood of an account and a single traced flow."""

from __future__ import annotations

import math
from html import escape

import networkx as nx
import pandas as pd
import plotly.graph_objects as go

from config.settings import LEVEL_LABELS, MEDIUM_THRESHOLD
from core.crypto.bridge import CRYPTO, CrossPath
from core.crypto.transfers import CryptoData
from core.network.network_analysis import Neighborhood
from core.text import day_time, number, transfers
from ui.charts.figures import style
from ui.components.elements import channel_label
from ui.theme import ACCENT, CREAM, LEVEL_COLORS, LEVEL_SYMBOLS, MUTED, TEXT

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
                        f"<b>{escape(sender)} → {escape(receiver)}</b><br>{transfers(item['count'])}, "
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
            text=["" if n == center else escape(n) for n in names],
            textposition=["bottom center" if positions[n][1] <= 0 else "top center" for n in names],
            textfont=dict(size=11, color=TEXT if level != "Low" else MUTED),
            marker=dict(color=LEVEL_COLORS[level], symbol=LEVEL_SYMBOLS[level], opacity=1,
                        size=[24 if n == center else 15 if area.distance[n] == 1 else 11 for n in names],
                        line=dict(width=[3 if n == center else 2 for n in names],
                                  color=[TEXT if n == center else CREAM for n in names])),
            hovertext=[f"<b>{escape(n)}</b><br>{LEVEL_LABELS[level]} риск, оценка {accounts.at[n, 'risk_score']}<br>"
                       f"Входящих: {accounts.at[n, 'incoming_count']}, исходящих: {accounts.at[n, 'outgoing_count']}" for n in names],
            hoverinfo="text", showlegend=False, selected=dict(marker=dict(opacity=1)), unselected=dict(marker=dict(opacity=1)))
    # Drawn last, on a background, so that arrows do not cross the name of the account in focus.
    figure.add_annotation(x=0, y=0, yshift=-25, text=f"<b>{escape(center)}</b>", showarrow=False, bgcolor=CREAM,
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
                              text=f"<b>{number(row.amount)} ₸</b><br><span style='color:{MUTED}'>{day_time(row.timestamp)}, {escape(channel_label(row.channel).lower())}</span>")
    levels = [accounts.at[n, "risk_level"] for n in nodes]
    figure.add_scatter(
        x=[p[0] for p in places], y=[p[1] for p in places], mode="markers+text", customdata=[escape(n) for n in nodes],
        text=[f"<b>{escape(n)}</b><br>{accounts.at[n, 'risk_score']}, {LEVEL_LABELS[level].lower()} риск" for n, level in zip(nodes, levels, strict=True)],
        textposition=[_loop_label(p) if circular else "bottom center" for p in places], textfont=dict(size=12, color=TEXT),
        marker=dict(size=22, color=[LEVEL_COLORS[level] for level in levels], symbol=[LEVEL_SYMBOLS[level] for level in levels]),
        hovertemplate="%{customdata}<extra></extra>", cliponaxis=False, showlegend=False)
    style(figure, height)
    if circular:
        figure.update_xaxes(visible=False, range=[-3, 3])
        return figure.update_yaxes(visible=False, range=[-1.6, 1.6], scaleanchor="x", scaleratio=1)
    figure.update_xaxes(visible=False, range=[-0.45, count - 0.55])
    return figure.update_yaxes(visible=False, range=[-0.7, 0.75])


def _layout(graph: nx.Graph) -> dict[str, tuple[float, float]]:
    """Reproducible positions. Separate parts of the graph get their own place side by side."""
    ordered = nx.Graph()
    ordered.add_nodes_from(sorted(graph))
    ordered.add_edges_from(sorted(sorted(edge) for edge in graph.edges() if edge[0] != edge[1]))
    parts = sorted(nx.connected_components(ordered), key=lambda part: (-len(part), min(part)))
    places, x, y, row_height = {}, 0.0, 0.0, 0.0
    width = 2.4 * math.sqrt(sum(len(part) for part in parts))
    for part in parts:
        size = math.sqrt(len(part))
        piece = ordered.subgraph(sorted(part))
        # Kamada-Kawai spaces nodes evenly but is slow for large graphs.
        spots = (nx.kamada_kawai_layout(piece) if 1 < len(part) <= 80 else nx.spring_layout(piece, seed=7, k=3 / size))
        if x and x + 2 * size > width:
            x, y, row_height = 0.0, y - row_height - 1.2, 0.0
        for node, (a, b) in spots.items():
            places[node] = (x + size * (1 + float(a)), y - size * (1 - float(b)))
        x, row_height = x + 2 * size + 1.2, max(row_height, 2 * size)
    return places


def _account_marks(figure: go.Figure, names: list[str], places: dict, accounts: pd.DataFrame, size: int = 15) -> None:
    for level in ("Low", "Medium", "High"):
        part = [name for name in names if accounts.at[name, "risk_level"] == level]
        if part:
            figure.add_scatter(
                x=[places[n][0] for n in part], y=[places[n][1] for n in part], mode="markers+text", text=[escape(n) for n in part], textposition="top center",
                textfont=dict(size=11, color=TEXT), customdata=part, showlegend=False, hoverinfo="text",
                hovertext=[f"<b>{escape(n)}</b><br>{LEVEL_LABELS[level]} риск, оценка {accounts.at[n, 'risk_score']}" for n in part],
                marker=dict(size=size, color=LEVEL_COLORS[level], symbol=LEVEL_SYMBOLS[level], line=dict(width=2, color=CREAM)))


def _wallet_marks(figure: go.Figure, names: list[str], places: dict, size: int = 17, position="bottom center") -> None:
    figure.add_scatter(
        x=[places[n][0] for n in names], y=[places[n][1] for n in names], mode="markers+text", text=[escape(n) for n in names], textposition=position,
        textfont=dict(size=11, color=TEXT), hovertext=[f"<b>{escape(n)}</b><br>Кошелёк" for n in names], hoverinfo="text", showlegend=False,
        marker=dict(size=size, color=ACCENT, symbol="hexagon", line=dict(width=2, color=CREAM)))


def community_figure(graph: nx.MultiDiGraph, members: list[str], accounts: pd.DataFrame, pattern_ids: set[str], height: int = 460) -> go.Figure:
    """Transfers between the shown members of one community."""
    part = graph.subgraph(members)
    places = _layout(nx.Graph(part))
    figure = go.Figure()
    for (sender, receiver), item in _connections(part, pattern_ids).items():
        color, width = EDGE_STYLE[item["kind"]]
        _arrow(figure, places[sender], places[receiver], color, width, 9, 10)
    _account_marks(figure, list(members), places, accounts)
    style(figure, height)
    figure.update_xaxes(visible=False, range=_span(places, 0))
    return figure.update_yaxes(visible=False, range=_span(places, 1))


def _span(places: dict, axis: int) -> list[float]:
    values = [place[axis] for place in places.values()] or [0.0]
    margin = 0.14 * (max(values) - min(values)) or 1.0
    return [min(values) - margin, max(values) + margin]


_MAX_BRIDGE_EDGES = 150


def bridge_figure(data: CryptoData, paths: list[CrossPath], accounts: pd.DataFrame, height: int = 560) -> tuple[go.Figure, int]:
    """Bank accounts and wallets together. Returns the figure and the number of hidden transfers."""
    crypto = data.valid.head(_MAX_BRIDGE_EDGES)
    transfers_: dict[tuple[str, str], list[str]] = {}
    for row in crypto.itertuples():
        transfers_.setdefault((f"w:{row.sender_wallet}", f"w:{row.receiver_wallet}"), []).append(f"{row.transaction_id}: {number(row.amount, 4).rstrip('0').rstrip(',')} {row.asset}")
    bank: dict[tuple[str, str], list[str]] = {}
    for step in {step for path in paths for step in path.steps if step.domain != CRYPTO}:
        bank.setdefault((f"a:{step.sender}", f"a:{step.receiver}"), []).append(f"{step.transaction_id}: {number(step.amount)} ₸")
    shown = {node for pair in transfers_ for node in pair}
    owners = [(f"a:{row.account}", f"w:{row.wallet}", row.stated_in) for row in data.owners.itertuples() if f"w:{row.wallet}" in shown]
    graph = nx.Graph([*transfers_, *bank, *((a, w) for a, w, _ in owners)])
    places = _layout(graph)
    figure, middles = go.Figure(), []

    def middle(a: str, b: str, text: str) -> None:
        middles.append(((places[a][0] + places[b][0]) / 2, (places[a][1] + places[b][1]) / 2, text))

    for account, wallet, source in owners:
        figure.add_scatter(x=[places[account][0], places[wallet][0]], y=[places[account][1], places[wallet][1]], mode="lines", hoverinfo="skip",
                           showlegend=False, line=dict(color=MUTED, width=1.6, dash="dash"))
        middle(account, wallet, f"Владелец кошелька указан в файле, строки {escape(source)}")
    for edges, color in ((transfers_, ACCENT), (bank, LEVEL_COLORS["High"])):
        for (a, b), lines in sorted(edges.items()):
            _arrow(figure, places[a], places[b], color, 1.8, 10, 11)
            middle(a, b, "<br>".join(escape(line) for line in sorted(lines)[:6]))
    if middles:
        x, y, text = zip(*middles, strict=True)
        figure.add_scatter(x=x, y=y, mode="markers", hovertext=text, hoverinfo="text", showlegend=False, marker=dict(size=14, color="rgba(0,0,0,0)"))
    names = {node[2:]: place for node, place in places.items()}
    _account_marks(figure, sorted(node[2:] for node in graph if node.startswith("a:")), names, accounts)
    _wallet_marks(figure, sorted(node[2:] for node in graph if node.startswith("w:")), names)
    style(figure, height)
    figure.update_xaxes(visible=False, range=_span(places, 0))
    return figure.update_yaxes(visible=False, range=_span(places, 1)), len(data.valid) - len(crypto)


def cross_path_figure(path: CrossPath, accounts: pd.DataFrame, height: int = 260) -> go.Figure:
    """One path from left to right: bank accounts on the lower line, wallets on the upper one."""
    nodes: list[tuple[str, str]] = []  # (kind, name)
    arrows, owners = [], []
    for step in path.steps:
        kind = "w" if step.domain == CRYPTO else "a"
        start = (kind, step.sender)
        if not nodes:
            nodes.append(start)
        elif nodes[-1] != start:  # the owner of the wallet continues on the other side
            nodes.append(start)
            owners.append((len(nodes) - 2, len(nodes) - 1))
        nodes.append((kind, step.receiver))
        arrows.append((len(nodes) - 2, len(nodes) - 1, step))
    if path.exit_account and nodes[-1] != ("a", path.exit_account) and not any(node == ("a", path.exit_account) for node in nodes):
        nodes.append(("a", path.exit_account))
        owners.append((len(nodes) - 2, len(nodes) - 1))
    places = [(float(index), 1.0 if kind == "w" else 0.0) for index, (kind, _) in enumerate(nodes)]
    figure = go.Figure()
    for a, b in owners:
        figure.add_scatter(x=[places[a][0], places[b][0]], y=[places[a][1], places[b][1]], mode="lines", hoverinfo="skip", showlegend=False,
                           line=dict(color=MUTED, width=1.6, dash="dash"))
    for a, b, step in arrows:
        crypto = step.domain == CRYPTO
        _arrow(figure, places[a], places[b], ACCENT if crypto else LEVEL_COLORS["High"], 2.2, 14, 15)
        amount = f"{number(step.amount, 2)} {escape(step.unit)}" if crypto else f"{number(step.amount)} ₸"
        figure.add_annotation(x=(places[a][0] + places[b][0]) / 2, y=places[a][1] + .13, yanchor="bottom", showarrow=False, font=dict(size=12, color=TEXT),
                              text=f"<b>{amount}</b><br><span style='color:{MUTED}'>{day_time(step.timestamp)}</span>")
    for index, (kind, name) in enumerate(nodes):
        level = "Low" if kind == "w" else accounts.at[name, "risk_level"]
        figure.add_scatter(x=[places[index][0]], y=[places[index][1]], mode="markers", hoverinfo="skip", showlegend=False, cliponaxis=False,
                           marker=dict(size=21, color=ACCENT if kind == "w" else LEVEL_COLORS[level], symbol="hexagon" if kind == "w" else LEVEL_SYMBOLS[level]))
        # On a background, so that the dashed owner line does not cross the name.
        figure.add_annotation(x=places[index][0], y=places[index][1], yshift=-22, text=f"<b>{escape(name)}</b>", showarrow=False, bgcolor=CREAM,
                              borderpad=1, font=dict(size=12, color=TEXT))
    style(figure, height)
    figure.update_xaxes(visible=False, range=[-.5, len(nodes) - .5])
    return figure.update_yaxes(visible=False, range=[-.45, 1.75])
