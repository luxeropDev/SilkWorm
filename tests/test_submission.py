"""The PDF for the submission: at most five pages, and it agrees with results.csv."""

import io

import pandas as pd
import pytest
from pypdf import PdfReader

from config.settings import ORGANIZER_DATASET, RESULTS_PATH
from core.analytics.pipeline import analyze
from core.ingestion.validator import ingest
from tools.build_submission import EXAMPLE, MAX_PAGES, OUTPUT, build

pytestmark = pytest.mark.skipif(not ORGANIZER_DATASET.exists(), reason="organizer dataset is not available")


def text_of(source) -> str:
    return " ".join(" ".join(page.extract_text() for page in PdfReader(source).pages).split())


def test_committed_pdf_fits_the_limit():
    assert len(PdfReader(OUTPUT).pages) <= MAX_PAGES


def test_figures_and_team():
    result = analyze(ingest(ORGANIZER_DATASET.read_bytes()).valid)
    pdf = build(result, ["Участник: роль"], "https://example.org/repo", "https://example.org/video")
    text = text_of(io.BytesIO(bytes(pdf.output())))
    scores = pd.read_csv(RESULTS_PATH).set_index("transaction_id")["risk_score"]
    assert pdf.page_no() <= MAX_PAGES
    assert f"Высокий риск у {(scores >= 70).sum()} транзакций" in text.replace("\u00a0", " ")
    assert f"T000803, оценка {scores['T000803']}" in text.replace("\u00a0", " ") and "Участник" in text and "example.org/repo" in text


def test_example_is_one_finding():
    result = analyze(ingest(ORGANIZER_DATASET.read_bytes()).valid)
    assert any(finding.kind == "uniform_fee" and set(finding.transaction_ids) == set(EXAMPLE) for finding in result.findings)
