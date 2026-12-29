"""Neighbourhood exploration and community structure."""

from __future__ import annotations

from dataclasses import dataclass

import networkx as nx
import pandas as pd


@dataclass(frozen=True)
class Neighborhood:
    center: str
    distance: dict[str, int]  # account -> 0, 1 or 2 steps
    parent: dict[str, str]  # account -> the neighbour it was reached through
    graph: nx.MultiDiGraph  # induced subgraph of the shown accounts
    hidden: int  # accounts within reach that were left out


def explore(graph: nx.MultiDiGraph, center: str, steps: int = 2, max_nodes: int = 40,
            min_score: int = 0) -> Neighborhood:
    """Accounts within `steps` of `center`, ignoring direction for reachability only.

    When there are too many, direct neighbours and riskier accounts are kept
    first. `min_score` keeps only edges with at least that transaction score.
    """
    if center not in graph:
        raise KeyError(center)
    view = graph
    if min_score:
        view = nx.MultiDiGraph()
        view.add_nodes_from(graph.nodes(data=True))
        view.add_edges_from((u, v, k, d) for u, v, k, d in graph.edges(keys=True, data=True) if d["risk_score"] >= min_score)

    def rank(node: str) -> tuple:
        return -graph.nodes[node].get("risk_score", 0), node

    distance, parent, layer, hidden = {center: 0}, {}, [center], 0
    for step in range(1, steps + 1):
        reached: dict[str, str] = {}
        for node in layer:
            for other in sorted({*view.successors(node), *view.predecessors(node)}):
                if other not in distance:
                    reached.setdefault(other, node)
        chosen = sorted(reached, key=rank)[:max(0, max_nodes - len(distance))]
        hidden += len(reached) - len(chosen)
        for node in chosen:
            distance[node], parent[node] = step, reached[node]
        layer = chosen
    return Neighborhood(center, distance, parent, view.subgraph(distance).copy(), hidden)


def detect_communities(scored: pd.DataFrame) -> dict[str, int]:
    """Louvain communities on the undirected graph, weighted by transfer count.

    Labels are ordered by size, then by first member, so they are reproducible.
    """
    graph = nx.Graph()
    pairs = scored[scored["sender_account"] != scored["receiver_account"]]
    for sender, receiver in pairs[["sender_account", "receiver_account"]].itertuples(index=False):
        weight = graph.get_edge_data(sender, receiver, {"weight": 0})["weight"]
        graph.add_edge(sender, receiver, weight=weight + 1)
    if graph.number_of_edges() == 0:
        return {}
    groups = nx.community.louvain_communities(graph, weight="weight", seed=7)
    groups = sorted(groups, key=lambda group: (-len(group), min(group)))
    return {account: number for number, group in enumerate(groups, start=1) for account in group}


@dataclass(frozen=True)
class Community:
    number: int
    accounts: tuple[str, ...]  # highest risk first
    high: int  # accounts with a high score
    average: float
    share: float  # high-risk share of the money moved inside
    internal: int  # transfers between members
    external: int  # transfers that cross the border
    volume: float  # money moved inside


def describe_communities(scored: pd.DataFrame, accounts: pd.DataFrame) -> list[Community]:
    """Facts about every community, the most risky first. Membership itself proves nothing."""
    label = accounts["community"].dropna().astype(int).to_dict()
    sender, receiver = scored["sender_account"].map(label), scored["receiver_account"].map(label)
    inside = sender == receiver
    result = []
    for number, members in accounts.dropna(subset=["community"]).groupby("community", sort=True):
        own = scored[inside & (sender == number)]
        volume = float(own["amount"].sum())
        risky = float(own.loc[own["risk_level"] == "High", "amount"].sum())
        result.append(Community(
            number=int(number), accounts=tuple(members.index), high=int((members["risk_level"] == "High").sum()),
            average=float(members["risk_score"].mean()), share=risky / volume if volume else 0.0, internal=len(own),
            external=int((~inside & ((sender == number) | (receiver == number))).sum()), volume=volume))
    return sorted(result, key=lambda item: (-item.high, -item.average, item.number))


def network_facts(graph: nx.MultiDiGraph) -> dict[str, int]:
    return {
        "accounts": graph.number_of_nodes(),
        "transfers": graph.number_of_edges(),
        "components": nx.number_weakly_connected_components(graph),
    }
