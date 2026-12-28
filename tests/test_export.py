import io

import pandas as pd
import pytest

from config.settings import DISCLAIMER, RESULTS_PATH
from core.analytics.pipeline import analyze
from core.cli import main
from core.export.report_generator import account_report, dataset_report
from core.export.results_exporter import results_csv, table_csv, write_results
from core.ingestion.validator import ingest
from tests import scenarios


@pytest.fixture
def analysis(ledger):
    return analyze(scenarios.add_circle(ledger).frame())


def test_exact_file_format(analysis):
    lines = results_csv(analysis.transactions).decode("utf-8").split("\n")
    assert lines[0] == "transaction_id,risk_score"
    assert lines[-1] == "" and len(lines) == len(analysis.transactions) + 2
    for line in lines[1:-1]:
        identifier, score = line.split(",")
        assert identifier and score.isdecimal() and 0 <= int(score) <= 100


def test_every_transaction_once_with_the_analysed_score(analysis, tmp_path):
    path = tmp_path / "results.csv"
    assert write_results(analysis.transactions, path) == len(analysis.transactions)
    exported = pd.read_csv(path, dtype={"transaction_id": str}).set_index("transaction_id")["risk_score"]
    assert exported.to_dict() == {key: risk.score for key, risk in analysis.transaction_risk.items()}
    assert [item.name for item in tmp_path.iterdir()] == ["results.csv"]


def test_identifiers_survive_unchanged(ledger):
    ledger.add("000042", "2030-01-08 12:00", "SHOPPER1", "SHOP1", 5_000)
    assert b"\n000042," in results_csv(analyze(ledger.frame()).transactions)


def test_invalid_scores_and_duplicates_are_refused(analysis):
    with pytest.raises(ValueError, match="от 0 до 100"):
        results_csv(analysis.transactions.assign(risk_score=101))
    with pytest.raises(ValueError, match="не должны повторяться"):
        results_csv(pd.concat([analysis.transactions] * 2))


def test_working_export_cannot_start_a_formula():
    table = pd.DataFrame({"city": ["=1+1", "Алматы"], "amount": [-5, 5]})
    back = pd.read_csv(io.BytesIO(table_csv(table)))
    assert back["city"].tolist() == ["'=1+1", "Алматы"] and back["amount"].tolist() == [-5, 5]


def test_working_export_shows_russian_levels(analysis):
    exported = pd.read_csv(io.BytesIO(table_csv(analysis.transactions)))
    assert set(exported["risk_level"]) <= {"Низкий", "Средний", "Высокий"}
    assert exported["risk_score"].tolist() == analysis.transactions["risk_score"].tolist()


def test_reports_carry_scores_and_the_disclaimer(analysis):
    report, account = dataset_report(analysis, "demo.csv"), account_report(analysis, "RING_A")
    assert DISCLAIMER in report and DISCLAIMER in account
    assert "Деньги вернулись на счёт RING_A" in report and "C1, C2, C3" in report
    assert f"{analysis.account_risk['RING_A'].score}/100" in account


def test_command_line(tmp_path, capsys):
    source, target = tmp_path / "in.csv", tmp_path / "out.csv"
    source.write_text("nonsense")
    assert main([str(source), "-o", str(target)]) == 1
    assert "Не хватает обязательных колонок" in capsys.readouterr().err and not target.exists()
    assert main([str(tmp_path / "absent.csv"), "-o", str(target)]) == 1
    assert "файл не найден" in capsys.readouterr().err


def test_committed_results_match_the_organizer_dataset(organizer_bytes):
    transactions = analyze(ingest(organizer_bytes).valid).transactions
    assert len(transactions) == 1000
    assert RESULTS_PATH.read_bytes() == results_csv(transactions)
