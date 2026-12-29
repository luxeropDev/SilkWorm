from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from config.settings import DEFAULT_CONFIG
from core.analytics.ml_anomaly import FEATURE_LABELS, build_features, detect
from core.analytics.pipeline import analyze
from core.evaluation.synthetic import SUSPICIOUS, generate


@pytest.fixture(scope="module")
def sample():
    return generate(3)


def chronological(data):
    return data.sort_values(["timestamp", "transaction_id"]).reset_index(drop=True)


def test_features_are_finite_and_do_not_leak(sample):
    frame = chronological(sample.transactions)
    features = build_features(frame, DEFAULT_CONFIG)
    assert list(features) == list(FEATURE_LABELS) and np.isfinite(features.to_numpy()).all()
    changed = frame.assign(city="X", channel="atm", sender_account_age_days=np.nan,
                           transaction_id=frame["transaction_id"].to_numpy()[::-1])
    pd.testing.assert_frame_equal(features, build_features(changed, DEFAULT_CONFIG))


def test_model_is_reproducible_and_stable_between_seeds(sample):
    frame = chronological(sample.transactions)
    first, second = detect(frame, DEFAULT_CONFIG), detect(frame, DEFAULT_CONFIG)
    assert (first.scores == second.scores).all() and first.reasons == second.reasons
    other = detect(frame, DEFAULT_CONFIG, seed=99)
    assert np.corrcoef(first.scores, other.scores)[0, 1] > 0.95


def test_small_dataset_has_no_model_opinion(ledger):
    result = analyze(ledger.frame().head(20))
    assert "не меньше" in result.ml_note and result.transactions["ml_percentile"].isna().all()


def test_model_is_a_second_opinion_unless_enabled(sample):
    base = analyze(sample.transactions)
    silent = analyze(sample.transactions, replace(DEFAULT_CONFIG, ml_enabled=False))
    assert base.transactions["risk_score"].equals(silent.transactions["risk_score"])
    assert base.transactions["ml_percentile"].notna().all() and "отключена" in silent.ml_note
    mixed = analyze(sample.transactions, replace(DEFAULT_CONFIG, weight_ml=0.3))
    assert (mixed.transactions["risk_score"] >= base.transactions["risk_score"]).all()
    assert any("ml" in risk.indicators for risk in mixed.transaction_risk.values())


def test_model_alone_never_gives_a_high_score(sample):
    result = analyze(sample.transactions, replace(DEFAULT_CONFIG, weight_ml=0.3))
    alone = [risk.score for risk in result.transaction_risk.values() if risk.indicators == ["ml"]]
    assert alone and max(alone) < 40


def test_generator_is_reproducible_and_labelled(sample):
    again = generate(3)
    assert sample.transactions.equals(again.transactions) and sample.truth.equals(again.truth)
    assert set(sample.truth.loc[sample.truth["is_suspicious"] == 1, "scenario"]) == set(SUSPICIOUS)
    assert sample.transactions["transaction_id"].is_unique
