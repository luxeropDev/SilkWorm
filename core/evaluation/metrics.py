"""Precision, recall and errors against labels supplied by the user or generated with the data."""

from __future__ import annotations

from dataclasses import dataclass, replace

import pandas as pd

from config.settings import HIGH_THRESHOLD
from core.ingestion.loader import DataFileError, load_csv

LABEL_COLUMNS = ("transaction_id", "is_suspicious")
NO_LABELS = ("Разметка организаторов недоступна. Precision и Recall для основного датасета "
             "не могут быть достоверно рассчитаны.")
_YES, _NO = {"1", "true", "да", "yes"}, {"0", "false", "нет", "no"}


@dataclass(frozen=True)
class Metrics:
    threshold: int
    true_positive: int
    false_positive: int
    false_negative: int
    true_negative: int
    roc_auc: float | None  # undefined when only one class is present
    average_precision: float | None

    @property
    def precision(self) -> float | None:
        return _share(self.true_positive, self.true_positive + self.false_positive)

    @property
    def recall(self) -> float | None:
        return _share(self.true_positive, self.true_positive + self.false_negative)

    @property
    def f1(self) -> float | None:
        return _share(2 * self.true_positive, 2 * self.true_positive + self.false_positive + self.false_negative)

    @property
    def false_positive_rate(self) -> float | None:
        return _share(self.false_positive, self.false_positive + self.true_negative)

    @property
    def false_negative_rate(self) -> float | None:
        return _share(self.false_negative, self.false_negative + self.true_positive)


def _share(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def load_labels(content: bytes, known_ids: set[str]) -> tuple[pd.Series, list[str]]:
    """Labels indexed by transaction id. They are never passed to the detectors."""
    raw = load_csv(content, LABEL_COLUMNS)
    ids = raw.frame["transaction_id"].astype(str).str.strip()
    text = raw.frame["is_suspicious"].astype(str).str.strip().str.lower()
    wrong = ~text.isin(_YES | _NO)
    if wrong.any():
        raise DataFileError(f"В колонке is_suspicious допустимы только 0 и 1. Ошибка в строке {int(raw.frame.loc[wrong, 'source_line'].iloc[0])}.")
    if ids.duplicated().any():
        raise DataFileError(f"Метка для {ids[ids.duplicated()].iloc[0]} указана несколько раз.")
    labels = pd.Series(text.isin(_YES).astype(int).to_numpy(), index=ids.to_numpy())
    found = labels[labels.index.isin(known_ids)]
    if found.empty:
        raise DataFileError("Ни одна метка не относится к загруженным транзакциям. Проверьте, что файл разметки от этого набора.")
    notes = [*raw.notes]
    if raw.malformed:
        notes.append(f"Строк с неверным числом полей: {len(raw.malformed)}, они пропущены.")
    if len(found) < len(labels):
        notes.append(f"Меток для неизвестных транзакций: {len(labels) - len(found)}, они не учитываются.")
    if len(found) < len(known_ids):
        notes.append(f"Транзакций без метки: {len(known_ids) - len(found)}, в метриках их нет.")
    return found, notes


def evaluate(scores: pd.Series, labels: pd.Series, threshold: int = HIGH_THRESHOLD) -> Metrics:
    """`scores` and `labels` are indexed by transaction id; only labelled transactions count."""
    counts = _count(scores, labels, threshold)
    if labels.nunique() < 2:
        return counts
    from sklearn.metrics import average_precision_score, roc_auc_score
    score = scores.reindex(labels.index)
    return replace(counts, roc_auc=float(roc_auc_score(labels, score)), average_precision=float(average_precision_score(labels, score)))


def precision_recall_points(scores: pd.Series, labels: pd.Series) -> pd.DataFrame:
    """Precision and recall at every threshold that changes the result."""
    rows = []
    for threshold in sorted({1, *scores.reindex(labels.index).astype(int)} - {0}):
        item = _count(scores, labels, threshold)
        rows.append({"threshold": threshold, "precision": item.precision, "recall": item.recall})
    return pd.DataFrame(rows).dropna()


def _count(scores: pd.Series, labels: pd.Series, threshold: int) -> Metrics:
    score = scores.reindex(labels.index).to_numpy()
    truth, flagged = labels.to_numpy() == 1, score >= threshold
    return Metrics(threshold, int((flagged & truth).sum()), int((flagged & ~truth).sum()),
                   int((~flagged & truth).sum()), int((~flagged & ~truth).sum()), None, None)


def by_scenario(scores: pd.Series, truth: pd.DataFrame, threshold: int = HIGH_THRESHOLD) -> pd.DataFrame:
    """What was caught and what was missed, scenario by scenario."""
    table = truth.assign(score=scores.reindex(truth["transaction_id"]).to_numpy())
    grouped = table.groupby("scenario", sort=True).agg(
        is_suspicious=("is_suspicious", "max"), transactions=("score", "size"),
        flagged=("score", lambda values: int((values >= threshold).sum())), median=("score", "median")).reset_index()
    grouped["correct"] = (grouped["flagged"] / grouped["transactions"]).where(
        grouped["is_suspicious"] == 1, 1 - grouped["flagged"] / grouped["transactions"])
    return grouped.sort_values(["is_suspicious", "correct", "scenario"], ascending=[False, True, True]).reset_index(drop=True)
