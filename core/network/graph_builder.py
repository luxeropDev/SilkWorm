"""Directed transaction multigraph: accounts are nodes, every transaction is an edge."""

from __future__ import annotations

import networkx as nx
import pandas as pd


def build_graph(scored: pd.DataFrame, accounts: pd.DataFrame | None = None) -> nx.MultiDiGraph:
    graph = nx.MultiDiGraph()
    if accounts is not None:
        for name, row in accounts.iterrows():
            graph.add_node(name, risk_score=int(row["risk_score"]), risk_level=row["risk_level"])
    for row in scored.itertuples(index=False):
        graph.add_edge(
            row.sender_account, row.receiver_account, key=row.transaction_id,
            amount=float(row.amount), timestamp=row.timestamp,
            risk_score=int(row.risk_score), risk_level=row.risk_level)
    return graph
