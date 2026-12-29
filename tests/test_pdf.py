import io

import pytest
from pypdf import PdfReader

from config.settings import DISCLAIMER
from core.analytics.pipeline import analyze
from core.export.pdf_report import account_pdf
from tests import scenarios


def text_of(content: bytes) -> tuple[str, int]:
    reader = PdfReader(io.BytesIO(content))
    return " ".join(" ".join(page.extract_text() for page in reader.pages).split()), len(reader.pages)


@pytest.fixture
def result(ledger):
    return analyze(scenarios.add_circle(ledger).frame())


def test_report_contains_the_analysis_in_russian(result):
    text, _ = text_of(account_pdf(result, "RING_A", review="уточнить договор"))
    risk = result.account_risk["RING_A"]
    for expected in ("Счёт RING_A", f"{risk.score} из 100", "Циклическое движение средств", "C1, C2, C3", "Прямые связи",
                     "Ограничения", "Отмечен для ручной проверки", "уточнить договор", DISCLAIMER[:40]):
        assert expected in text


def test_ordinary_and_busy_accounts(result):
    for account in ("SHOP0", "SHOPPER1"):
        text, pages = text_of(account_pdf(result, account))
        assert "не участвует ни в одной" in text and pages <= 4


def test_strange_identifiers_do_not_break_the_file(ledger):
    name = "<b>Ж\u200bn\u4e2d" + "X" * 50
    ledger.add("ODD", "2030-01-10 12:00", name, "SHOP1", 90_000)
    assert account_pdf(analyze(ledger.frame()), name).startswith(b"%PDF")


def test_account_without_counterparties(ledger):
    ledger.add("SELF", "2030-01-10 12:00", "ALONE", "ALONE", 9_000)
    assert "нет контрагентов" in text_of(account_pdf(analyze(ledger.frame()), "ALONE"))[0]
