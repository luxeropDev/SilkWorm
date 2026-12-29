import pandas as pd
import pytest

from config.settings import PROJECT_ROOT, REQUIRED_COLUMNS
from core.analytics.pipeline import analyze
from core.evaluation.metrics import by_scenario, evaluate, load_labels, precision_recall_points
from core.evaluation.sensitivity import BASELINE, run, variants
from core.evaluation.synthetic import generate
from core.ingestion.loader import DataFileError
from core.ingestion.validator import ingest

SCORES = pd.Series({"A": 90, "B": 80, "C": 70, "D": 69, "E": 10})
TRUTH = pd.Series({"A": 1, "B": 0, "C": 1, "D": 1, "E": 0})


def test_counts_and_shares():
    result = evaluate(SCORES, TRUTH)
    assert (result.true_positive, result.false_positive, result.false_negative, result.true_negative) == (2, 1, 1, 1)
    assert result.precision == result.recall == result.f1 == pytest.approx(2 / 3)
    assert result.false_positive_rate == 0.5 and result.false_negative_rate == pytest.approx(1 / 3)
    assert result.roc_auc == pytest.approx(4 / 6)


def test_undefined_metrics_are_not_replaced_by_zero():
    result = evaluate(SCORES, TRUTH * 0, threshold=95)
    assert result.precision is None and result.recall is None and result.roc_auc is None


def test_recall_never_grows_with_the_threshold():
    points = precision_recall_points(SCORES, TRUTH)
    assert points["recall"].is_monotonic_decreasing


def test_labels_are_validated():
    labels, notes = load_labels(b"transaction_id,is_suspicious\nA,1\nB,0\nZ,1\n", set(SCORES.index))
    assert labels.to_dict() == {"A": 1, "B": 0} and len(notes) == 2
    for content, message in ((b"transaction_id,is_suspicious\nA,2\n", "только 0 и 1"), (b"transaction_id\nA\n", "is_suspicious"),
                             (b"transaction_id,is_suspicious\nA,1\nA,0\n", "несколько раз"), (b"transaction_id,is_suspicious\nQ,1\n", "Ни одна метка")):
        with pytest.raises(DataFileError, match=message):
            load_labels(content, set(SCORES.index))


def test_scenarios_show_misses_and_false_alarms():
    sample = generate(1)
    scores = analyze(sample.transactions).transactions.set_index("transaction_id")["risk_score"]
    table = by_scenario(scores, sample.truth).set_index("scenario")
    assert table.at["chain", "correct"] == 1 and table.at["circle", "correct"] == 1
    # Known weaknesses stay visible instead of being tuned away.
    assert table.at["slow_chain", "flagged"] == 0 and table.at["tuition", "flagged"] > 0


def test_sensitivity_has_a_baseline_and_covers_every_group(ledger):
    from tests import scenarios
    table = run(scenarios.add_circle(ledger).frame())
    assert table.at[0, "variant"] == BASELINE and table.at[0, "stable"] == 1
    assert len(table) == len(variants()) + 1
    assert {"Веса", "Модель", "Временные окна", "Суммы", "Возраст счёта", "Порог"} <= set(table["group"])
    assert (table[["high", "medium", "low"]].sum(axis=1) == table.loc[0, ["high", "medium", "low"]].sum()).all()


def test_new_dataset_goes_through_the_whole_pipeline():
    """The committed sample is a file the detectors were not tuned on."""
    folder = PROJECT_ROOT / "samples"
    data = ingest((folder / "synthetic_transactions.csv").read_bytes())
    assert data.invalid.empty and list(data.valid) == list(REQUIRED_COLUMNS)
    result = analyze(data.valid)
    labels, notes = load_labels((folder / "synthetic_labels.csv").read_bytes(), set(result.transaction_risk))
    metrics = evaluate(result.transactions.set_index("transaction_id")["risk_score"], labels)
    assert metrics.precision > 0.8 and metrics.recall > 0.8
