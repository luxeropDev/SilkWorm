"""Detectors: what must fire, and just as important, what must stay quiet."""

import pytest

from core.analytics.pipeline import analyze
from tests import scenarios


def risk(ledger, tx_id):
    return analyze(ledger.frame()).transaction_risk[tx_id]


def test_ordinary_transactions_stay_low(ledger):
    result = analyze(ledger.frame())
    assert (result.transactions["risk_level"] == "Low").all()
    assert result.findings == []


def test_unusual_amount_is_explained_but_never_high_alone(ledger):
    ledger.add("BIG", "2030-01-08 14:00", "SHOPPER1", "SHOP1", 5_000_000)
    found = risk(ledger, "BIG")
    assert found.indicators == ["amount"]
    assert found.level == "Medium"
    assert "5\u00a0000\u00a0000" in found.explanations[0]


def test_amount_is_judged_against_the_senders_own_history(ledger):
    for day in range(10):
        ledger.add(f"W{day}", f"2030-01-{day + 1:02d} 12:30", "WHOLESALER", "SHOP1", 900_000 + 10_000 * day)
    assert "amount" not in risk(ledger, "W5").indicators


def test_single_night_transaction_is_only_a_weak_signal(ledger):
    ledger.add("LATE", "2030-01-08 03:30", "SHOPPER1", "SHOP1", 6_000)
    found = risk(ledger, "LATE")
    assert found.indicators == ["night"] and found.level == "Low"


@pytest.mark.parametrize("clock, expected", [("00:00", True), ("05:59", True), ("06:00", False), ("23:59", False)])
def test_night_window_boundaries(ledger, clock, expected):
    ledger.add("EDGE", f"2030-01-08 {clock}", "SHOPPER1", "SHOP1", 6_000)
    assert ("night" in risk(ledger, "EDGE").indicators) is expected


def test_night_series_is_high_and_the_same_series_by_day_is_not(ledger):
    night = analyze(scenarios.add_night_series(ledger).frame())
    assert night.transaction_risk["N0"].level == "High"
    assert [finding.kind for finding in night.findings] == ["burst"]

    from tests.conftest import Ledger
    day = analyze(scenarios.add_night_series(Ledger().background(), hour="13").frame())
    assert day.transaction_risk["N0"].score < night.transaction_risk["N0"].score
    assert day.transaction_risk["N0"].level != "High"


def test_rapid_pass_through(ledger):
    ledger.add("IN", "2030-01-08 12:00", "X", "RELAY", 200_000).add("OUT", "2030-01-08 12:30", "RELAY", "Y", 194_000)
    result = analyze(ledger.frame())
    assert {"pass_through"} <= set(result.transaction_risk["OUT"].indicators)
    assert "97\u00a0%" in result.transactions.set_index("transaction_id").at["OUT", "explanation"]
    assert result.account_risk["RELAY"].indicators[0] == "pass_through"


@pytest.mark.parametrize("when, amount", [
    ("2030-01-08 11:30", 194_000),  # sent before the money arrived
    ("2030-01-10 12:30", 194_000),  # two days later
    ("2030-01-08 12:30", 60_000),   # only a small part moved on
])
def test_pass_through_needs_order_speed_and_similar_amount(ledger, when, amount):
    ledger.add("IN", "2030-01-08 12:00", "X", "RELAY", 200_000).add("OUT", when, "RELAY", "Y", amount)
    assert "pass_through" not in risk(ledger, "OUT").indicators


def test_pass_through_split_into_parts(ledger):
    ledger.add("IN", "2030-01-08 12:00", "X", "RELAY", 300_000)
    for n in range(3):
        ledger.add(f"OUT{n}", f"2030-01-08 12:{20 + 10 * n}", "RELAY", f"Y{n}", 96_000)
    result = analyze(ledger.frame())
    assert all("pass_through" in result.transaction_risk[f"OUT{n}"].indicators for n in range(3))


def test_collector_and_forwarding(ledger):
    result = analyze(scenarios.add_collector(ledger).frame())
    assert result.transaction_risk["F3"].level == "High"
    assert result.account_risk["POT"].level == "High"
    assert "8 разных отправителей" in result.account_risk["POT"].contributions[-1].text or any(
        "8 разных отправителей" in text for text in result.account_risk["POT"].explanations)
    # People who paid into the pot are not accused.
    assert result.account_risk["DONOR3"].level == "Low"


def test_group_collection_with_equal_amounts_is_not_high(ledger):
    result = analyze(scenarios.add_collector(ledger, amounts=[20_000] * 8, forward=False).frame())
    found = result.transaction_risk["F0"]
    assert found.level == "Low" and "обычном сборе" in found.explanations[0]


def test_busy_shop_is_not_a_collector(ledger):
    result = analyze(ledger.frame())
    assert all("fan_in" not in result.account_risk[f"SHOP{n}"].indicators for n in range(3))


def test_payroll_is_not_high(ledger):
    result = analyze(scenarios.add_payroll(ledger).frame())
    assert all(result.transaction_risk[f"P{n}"].level == "Low" for n in range(14))
    assert result.account_risk["EMPLOYER"].level == "Low"


def test_near_limit_series(ledger):
    result = analyze(scenarios.add_series(ledger).frame())
    assert result.transaction_risk["S0"].level == "High"
    assert result.account_risk["SPLITTER"].score > result.account_risk["TAKER"].score


@pytest.mark.parametrize("amounts", [(99_500, 99_900), (100_000,) * 4, (91_000, 87_000, 94_000, 80_000)])
def test_near_limit_series_needs_repeats_just_under_the_limit(ledger, amounts):
    result = analyze(scenarios.add_series(ledger, amounts).frame())
    assert "structuring" not in result.transaction_risk["S0"].indicators


def test_equal_amounts_are_not_treated_as_large():
    """A file where every payment is the same size used to flag all of them and to stall the analysis."""
    from tests.conftest import Ledger
    ledger = Ledger()
    for n in range(200):
        ledger.add(f"E{n:03d}", f"2030-01-01 {n % 24:02d}:{n % 60:02d}", f"ACC{n % 7}", f"ACC{(n * 3 + 1) % 7}", 1_000)
    result = analyze(ledger.frame())
    assert result.findings == []
    assert (result.transactions["risk_level"] == "Low").all()
