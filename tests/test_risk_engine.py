from dataclasses import replace

import pytest

from config.settings import DEFAULT_CONFIG, ScoringConfig, risk_level
from core.analytics.evidence import Evidence
from core.analytics.pipeline import analyze
from core.analytics.risk_engine import NO_EVIDENCE, assess
from tests import scenarios


def ev(indicator, strength=1.0):
    return Evidence(indicator, strength, f"{indicator} text")


@pytest.mark.parametrize("score, level", [(0, "Low"), (39, "Low"), (40, "Medium"), (69, "Medium"), (70, "High"), (100, "High")])
def test_category_boundaries(score, level):
    assert risk_level(score) == level


def test_no_evidence_scores_zero_with_an_explanation():
    result = assess([], DEFAULT_CONFIG)
    assert (result.score, result.level, result.explanations) == (0, "Low", [NO_EVIDENCE])


def test_single_indicator_scores_its_weight():
    assert assess([ev("amount")], DEFAULT_CONFIG).score == 45
    assert assess([ev("amount", 0.5)], DEFAULT_CONFIG).score == 23  # 22.5 rounds half up


def test_correlated_flow_indicators_are_not_double_counted():
    everything = assess([ev("chain"), ev("pass_through"), ev("circular")], DEFAULT_CONFIG)
    assert everything.score == assess([ev("circular")], DEFAULT_CONFIG).score == 92
    assert [item.indicator for item in everything.contributions] == ["circular"]
    assert {item.indicator for item in everything.supporting} == {"chain", "pass_through"}


def test_independent_evidence_adds_up_without_exceeding_100():
    # 1 - 0.55 * 0.75 = 0.5875
    assert assess([ev("amount"), ev("night")], DEFAULT_CONFIG).score == 59
    everything = [ev(name) for name in ("amount", "night", "burst", "circular", "fan_in", "structuring", "new_account")]
    assert 95 <= assess(everything, DEFAULT_CONFIG).score <= 100


def test_contributions_add_up_to_the_score():
    result = assess([ev("amount", 0.7), ev("chain", 0.9), ev("new_account")], DEFAULT_CONFIG)
    assert sum(item.points for item in result.contributions) == pytest.approx(result.score)
    assert 1 <= len(result.explanations) <= 3


def test_account_age_never_scores_on_its_own():
    assert assess([ev("new_account")], DEFAULT_CONFIG).score == 0
    assert assess([ev("new_account"), ev("amount")], DEFAULT_CONFIG).score == 45
    assert assess([ev("new_account"), ev("chain")], DEFAULT_CONFIG).score > 85


@pytest.fixture
def mixed(ledger):
    for add in (scenarios.add_circle, scenarios.add_chain, scenarios.add_collector, scenarios.add_series,
                scenarios.add_night_series, scenarios.add_payroll):
        add(ledger)
    return ledger.frame()


def test_every_row_and_account_is_scored_and_explained(mixed):
    result = analyze(mixed)
    for table in (result.transactions, result.accounts):
        assert table["risk_score"].between(0, 100).all()
        assert (table["risk_score"] % 1 == 0).all()
        assert (table["explanation"].str.len() > 20).all()
        assert [risk_level(score) for score in table["risk_score"]] == table["risk_level"].tolist()
    assert len(result.transactions) == len(mixed)


def test_result_does_not_depend_on_row_order(mixed):
    first = analyze(mixed)
    second = analyze(mixed.sample(frac=1, random_state=3))
    columns = ["transaction_id", "risk_score", "explanation"]
    assert first.transactions[columns].equals(second.transactions[columns])
    assert first.accounts.equals(second.accounts)
    assert first.findings == second.findings


def test_city_and_channel_do_not_move_scores(mixed):
    base = analyze(mixed).transactions["risk_score"]
    changed = analyze(mixed.assign(city="Elsewhere", channel="web")).transactions["risk_score"]
    assert base.equals(changed)


def test_configuration_changes_scores(mixed):
    relaxed = analyze(mixed, replace(DEFAULT_CONFIG, weight_circular=0.3, weight_pass_through=0.2))
    assert relaxed.transaction_risk["C2"].score < analyze(mixed).transaction_risk["C2"].score


def test_night_window_may_cross_midnight(ledger):
    ledger.add("LATE", "2030-01-08 23:30", "SHOPPER1", "SHOP1", 6_000)
    config = ScoringConfig(night_start_hour=23, night_end_hour=5)
    assert "night" in analyze(ledger.frame(), config).transaction_risk["LATE"].indicators


def test_account_figures_match_transactions(mixed):
    accounts = analyze(mixed).accounts
    pot = accounts.loc["POT"]
    assert (pot.incoming_count, pot.outgoing_count, pot.counterparties) == (8, 1, 9)
    assert pot.incoming_volume == 220_500
    assert accounts["outgoing_volume"].sum() == accounts["incoming_volume"].sum() == mixed["amount"].sum()


def test_single_row_dataset(ledger):
    result = analyze(ledger.frame().head(1))
    assert len(result.transactions) == 1 and result.findings == []
