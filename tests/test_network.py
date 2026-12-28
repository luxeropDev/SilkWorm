import pytest

from core.analytics.pipeline import analyze
from core.network.network_analysis import explore, network_facts
from tests import scenarios


def findings(result, kind):
    return [finding for finding in result.findings if finding.kind == kind]


def test_graph_keeps_direction_parallel_edges_and_attributes(ledger):
    ledger.add("X1", "2030-01-08 12:00", "SHOPPER1", "SHOP1", 5_000).add("X2", "2030-01-08 13:00", "SHOPPER1", "SHOP1", 6_000)
    frame = ledger.frame()
    graph = analyze(frame).graph
    assert graph.number_of_edges() == len(frame)
    edge = graph["SHOPPER1"]["SHOP1"]["X2"]
    assert edge["amount"] == 6_000 and edge["timestamp"].hour == 13
    assert not graph.has_edge("SHOP1", "SHOPPER1")
    assert network_facts(graph)["transfers"] == len(frame)


def test_one_and_two_step_exploration(ledger):
    graph = analyze(scenarios.add_chain(ledger).frame()).graph
    assert set(explore(graph, "MULE1", steps=1).distance) == {"MULE1", "PAYER", "MULE2"}
    two = explore(graph, "MULE1", steps=2)
    assert two.distance == {"MULE1": 0, "PAYER": 1, "MULE2": 1, "MULE3": 2}
    assert two.parent["MULE3"] == "MULE2"
    assert set(two.graph.nodes) == set(two.distance)


def test_exploration_limit_reports_hidden_accounts_and_score_filter(ledger):
    graph = analyze(scenarios.add_chain(ledger).frame()).graph
    limited = explore(graph, "SHOP1", steps=2, max_nodes=4)
    assert len(limited.distance) == 4 and limited.hidden > 0
    assert explore(graph, "SHOP1", min_score=70).distance == {"SHOP1": 0}
    with pytest.raises(KeyError):
        explore(graph, "NOBODY")


def test_intermediary_chain(ledger):
    result = analyze(scenarios.add_chain(ledger).frame())
    chain, = findings(result, "chain")
    assert chain.accounts == ("PAYER", "MULE1", "MULE2", "MULE3", "ENDPOINT")
    assert chain.transaction_ids == ("M1", "M2", "M3", "M4")
    assert all(result.transaction_risk[tx].level == "High" for tx in chain.transaction_ids)
    # The possible victim at the start is rated below the accounts that relayed the money.
    assert result.account_risk["PAYER"].score < result.account_risk["MULE2"].score


def test_chain_needs_chronological_order(ledger):
    ledger.add("M1", "2030-01-11 14:00", "PAYER", "MULE1", 500_000)
    ledger.add("M2", "2030-01-11 13:00", "MULE1", "MULE2", 480_000)
    ledger.add("M3", "2030-01-11 12:00", "MULE2", "ENDPOINT", 465_000)
    assert findings(analyze(ledger.frame()), "chain") == []


def test_circular_flow(ledger):
    result = analyze(scenarios.add_circle(ledger).frame())
    circle, = findings(result, "circular")
    assert circle.transaction_ids == ("C1", "C2", "C3")
    assert circle.accounts == ("RING_A", "RING_B", "RING_C")
    assert "97\u00a0%" in circle.summary
    found = result.transaction_risk["C2"]
    assert found.level == "High" and found.indicators[0] == "circular"
    assert findings(result, "chain") == []  # the loop is not reported twice


@pytest.mark.parametrize("last_hop", [
    ("2030-01-10 15:00", 120_000),  # most of the money did not come back
    ("2030-01-10 11:00", 291_000),  # the 'return' happened before the money left
    ("2030-01-13 15:00", 291_000),  # days later
])
def test_graph_loop_without_money_coming_back_is_not_circular_flow(ledger, last_hop):
    ledger.add("C1", "2030-01-10 12:00", "RING_A", "RING_B", 300_000)
    ledger.add("C2", "2030-01-10 13:10", "RING_B", "RING_C", 296_000)
    ledger.add("C3", last_hop[0], "RING_C", "RING_A", last_hop[1])
    assert findings(analyze(ledger.frame()), "circular") == []


def test_refund_and_self_transfer_are_not_circles(ledger):
    ledger.add("R1", "2030-01-10 12:00", "BUYER", "SELLER", 300_000).add("R2", "2030-01-10 13:00", "SELLER", "BUYER", 300_000)
    ledger.add("OWN", "2030-01-10 14:00", "BUYER", "BUYER", 300_000)
    assert findings(analyze(ledger.frame()), "circular") == []


def test_loop_reached_through_an_entry_transfer(ledger):
    ledger.add("ENTRY", "2030-01-10 11:00", "SOURCE", "RING_A", 305_000)
    circle, = findings(analyze(scenarios.add_circle(ledger).frame()), "circular")
    assert circle.transaction_ids == ("C1", "C2", "C3")


def test_communities_cover_every_connected_account_reproducibly(ledger):
    frame = scenarios.add_circle(ledger).frame()
    first, second = analyze(frame).accounts["community"], analyze(frame).accounts["community"]
    assert first.notna().all() and first.equals(second)
    assert first[["RING_A", "RING_B", "RING_C"]].nunique() == 1
    assert first["RING_A"] != first["SHOP1"]


def test_empty_and_disconnected_graphs(ledger):
    import networkx as nx
    from core.network.graph_builder import build_graph
    from core.network.network_analysis import detect_communities
    empty = ledger.frame().head(0)
    assert build_graph(empty).number_of_nodes() == 0 and detect_communities(empty) == {}
    ledger.add("FAR", "2030-01-08 12:00", "ISLAND_A", "ISLAND_B", 5_000)
    graph = analyze(ledger.frame()).graph
    assert nx.number_weakly_connected_components(graph) >= 2
    assert set(explore(graph, "ISLAND_A", steps=2).distance) == {"ISLAND_A", "ISLAND_B"}


def test_finding_ids_are_unique_and_dates_follow_the_transactions(ledger):
    result = analyze(scenarios.add_chain(scenarios.add_circle(ledger)).frame())
    times = result.transactions.set_index("transaction_id")["timestamp"]
    assert len({finding.finding_id for finding in result.findings}) == len(result.findings)
    for finding in result.findings:
        assert (finding.start, finding.end) == (times[list(finding.transaction_ids)].min(), times[list(finding.transaction_ids)].max())


def test_repeated_transaction_reaches_the_graph_once():
    from core.ingestion.validator import ingest
    from tests.conftest import make_csv
    row = "T1,2030-01-01 10:00:00,A,B,1000,card,X,1"
    data = ingest(make_csv(row, row, "T2,2030-01-01 10:00:00,A,B,1000,card,X,1"))
    assert analyze(data.valid).graph.number_of_edges() == 2  # T1 once, plus the separate parallel T2
    assert len(data.invalid) == 1
