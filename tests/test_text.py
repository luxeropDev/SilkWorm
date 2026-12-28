import pandas as pd
import pytest

from core.analytics.pipeline import analyze
from core.export.report_generator import account_report, dataset_report
from core.text import counted, day_time, number, percent, plural
from tests import scenarios


def test_numbers_use_russian_separators():
    assert number(1234567.891, 1) == "1\u00a0234\u00a0567,9"
    assert percent(0.974) == "97\u00a0%"


@pytest.mark.parametrize("count, form", [
    (0, "счетов"), (1, "счёт"), (2, "счёта"), (4, "счёта"), (5, "счетов"), (11, "счетов"), (12, "счетов"),
    (14, "счетов"), (21, "счёт"), (22, "счёта"), (111, "счетов"), (1001, "счёт")])
def test_plural_forms(count, form):
    assert plural(count, "счёт", "счёта", "счетов") == form
    assert counted(count, "счёт", "счёта", "счетов").endswith(form)


def test_dates_have_russian_months():
    assert day_time(pd.Timestamp("2030-05-07 03:04")) == "7\u00a0мая, 03:04"


def test_every_explanation_and_report_is_in_russian(ledger):
    """The only Latin words allowed are identifiers that come from the data and the product name."""
    for add in (scenarios.add_circle, scenarios.add_chain, scenarios.add_collector, scenarios.add_series,
                scenarios.add_night_series, scenarios.add_payroll):
        add(ledger)
    ledger.add("BIG", "2030-01-08 14:00", "SHOPPER1", "SHOP1", 5_000_000)
    frame = ledger.frame()
    result = analyze(frame)
    names = {*frame["transaction_id"], *frame["sender_account"], *frame["receiver_account"], "SilkWorm", "demo.csv"}
    texts = [evidence for risk in (*result.transaction_risk.values(), *result.account_risk.values()) for evidence in risk.explanations]
    texts += [part for finding in result.findings for part in (finding.title, finding.summary)]
    texts += [dataset_report(result, "demo.csv"), account_report(result, "RING_A")]
    for text in texts:
        for name in sorted(names, key=len, reverse=True):
            text = text.replace(name, "")
        latin = [word for word in text.replace("|", " ").split() if any("a" <= letter.lower() <= "z" for letter in word)]
        assert latin == [], text
