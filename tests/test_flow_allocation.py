"""Money is never spent twice, never before it arrives, and doubt is stated."""

import pandas as pd
import pytest

from config.settings import DEFAULT_CONFIG
from core.analytics.pipeline import analyze
from core.network.flow_allocation import MATCH, allocate_account
from tests import scenarios


def flow(ledger, account="HUB"):
    result = analyze(ledger.frame())
    return result, allocate_account(result.transactions, account, result.links, DEFAULT_CONFIG)


def by_pair(result, state):
    ids = result.transactions["transaction_id"]
    return {(ids[a.source], ids[a.target]): a for a in state.allocations}


def check_balances(result, state):
    amount, times = result.transactions["amount"], result.transactions["timestamp"]
    used, covered = {}, {}
    for item in state.allocations:
        assert times[item.source] < times[item.target]
        assert item.low - 1e-6 <= item.amount <= item.high + 1e-6
        used[item.source] = used.get(item.source, 0) + item.amount
        covered[item.target] = covered.get(item.target, 0) + item.amount
    assert all(value <= amount[row] + 1e-6 for row, value in used.items())
    assert all(value <= amount[row] + 1e-6 for row, value in covered.items())


def test_one_in_one_out(ledger):
    ledger.add("I1", "2030-01-10 12:00", "A", "HUB", 300_000).add("O1", "2030-01-10 12:40", "HUB", "B", 290_000)
    result, state = flow(ledger)
    pair = by_pair(result, state)["I1", "O1"]
    assert pair.amount == 290_000 and pair.basis == MATCH and not state.ambiguous
    assert list(state.unspent.values()) == [10_000] and not state.unexplained


def test_several_in_one_out(ledger):
    for n in range(3):
        ledger.add(f"I{n}", f"2030-01-10 12:{n}0", f"A{n}", "HUB", 100_000)
    ledger.add("O1", "2030-01-10 13:00", "HUB", "B", 285_000)
    result, state = flow(ledger)
    check_balances(result, state)
    assert state.explained == pytest.approx(285_000) and len(state.allocations) == 3
    assert [round(a.amount) for a in state.allocations] == [95_000] * 3


def test_one_in_several_out(ledger):
    ledger.add("I1", "2030-01-10 12:00", "A", "HUB", 300_000)
    for n in range(3):
        ledger.add(f"O{n}", f"2030-01-10 12:{n + 1}0", "HUB", f"B{n}", 97_000)
    result, state = flow(ledger)
    check_balances(result, state)
    assert {a.basis for a in state.allocations} == {MATCH} and state.explained == pytest.approx(291_000)


def test_several_in_several_out_keep_their_own_match(ledger):
    ledger.add("I1", "2030-01-10 12:00", "A", "HUB", 300_000).add("I2", "2030-01-10 12:05", "C", "HUB", 120_000)
    ledger.add("O1", "2030-01-10 12:30", "HUB", "B", 295_000).add("O2", "2030-01-10 12:40", "HUB", "D", 118_000)
    result, state = flow(ledger)
    check_balances(result, state)
    pairs = by_pair(result, state)
    assert pairs["I1", "O1"].amount == 295_000 and pairs["I2", "O2"].amount == 118_000


def test_partial_forwarding_is_accounted_but_is_not_transit(ledger):
    ledger.add("I1", "2030-01-10 12:00", "A", "HUB", 300_000).add("O1", "2030-01-10 12:40", "HUB", "B", 90_000)
    result, state = flow(ledger)
    assert by_pair(result, state)["I1", "O1"].amount == 90_000 and state.unspent[state.allocations[0].source] == 210_000
    assert "pass_through" not in result.transaction_risk["O1"].indicators


def test_outgoing_larger_than_received_is_partly_unexplained(ledger):
    ledger.add("I1", "2030-01-10 12:00", "A", "HUB", 100_000).add("O1", "2030-01-10 12:40", "HUB", "B", 250_000)
    _, state = flow(ledger)
    assert state.explained == 100_000 and list(state.unexplained.values()) == [150_000]


def test_money_cannot_leave_before_it_arrives_or_at_the_same_second(ledger):
    ledger.add("O1", "2030-01-10 11:00", "HUB", "B", 290_000).add("I1", "2030-01-10 12:00", "A", "HUB", 300_000)
    ledger.add("O2", "2030-01-10 12:00", "HUB", "C", 290_000)
    _, state = flow(ledger)
    assert not state.allocations and len(state.unexplained) == 2


def test_one_incoming_transfer_does_not_pay_twice(ledger):
    """Regression: both outgoing transfers used to be linked to the full incoming sum."""
    ledger.add("I1", "2030-01-10 12:00", "A", "HUB", 300_000)
    ledger.add("O1", "2030-01-10 12:30", "HUB", "B", 290_000).add("O2", "2030-01-10 20:00", "HUB", "C", 285_000)
    result, state = flow(ledger)
    check_balances(result, state)
    assert len([link for link in result.links if link.account == "HUB"]) == 1
    assert "pass_through" not in result.transaction_risk["O2"].indicators
    assert sum(state.unexplained.values()) == pytest.approx(275_000)


def test_ambiguous_source_is_reported(ledger):
    ledger.add("I1", "2030-01-10 12:00", "A", "HUB", 300_000).add("I2", "2030-01-10 12:10", "C", "HUB", 300_000)
    ledger.add("O1", "2030-01-10 12:40", "HUB", "B", 294_000)
    result, state = flow(ledger)
    link, = [link for link in result.links if link.account == "HUB"]
    assert link.alternatives == 1 and state.ambiguous
    assert state.allocations[0].low == 0 and state.allocations[0].high == 294_000
    assert "неоднозначна" in result.transactions.set_index("transaction_id").at["O1", "explanation"]


def test_circle_does_not_exceed_the_available_flow(ledger):
    result = analyze(scenarios.add_circle(ledger).frame())
    for account in ("RING_A", "RING_B", "RING_C"):
        check_balances(result, allocate_account(result.transactions, account, result.links, DEFAULT_CONFIG))


def test_links_never_exceed_balances_on_the_organizer_data(organizer_bytes):
    from core.ingestion.validator import ingest
    result = analyze(ingest(organizer_bytes).valid)
    amount = result.transactions["amount"]
    links = pd.DataFrame([(link.source, link.target, link.allocated) for link in result.links], columns=["s", "t", "v"])
    assert (links.groupby("s")["v"].sum() <= amount.reindex(links["s"].unique()).sort_index() + 1e-6).all()
    assert (links.groupby("t")["v"].sum() <= amount.reindex(sorted(links["t"].unique())) + 1e-6).all()
