"""Unsupervised second opinion: an Isolation Forest on behavioural features.

The model sees neither identifiers, nor row order, city, channel, account age,
nor the output of the rules. Its result is a relative unusualness, not a
probability of anything. How it enters the score is decided by the risk engine.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from config.settings import ScoringConfig
from core.analytics.preprocessing import ramp

FEATURE_LABELS: dict[str, str] = {
    "log_amount": "сумма",
    "amount_vs_sender": "сумма относительно обычной для отправителя",
    "amount_vs_receiver": "сумма относительно обычной для получателя",
    "hours_since_sent": "время с предыдущей отправки",
    "sent_last_hour": "число отправок за час",
    "sent_last_day": "число отправок за сутки",
    "senders_last_day": "число разных отправителей получателю за сутки",
    "forwarded_share": "доля суммы, недавно полученная отправителем",
    "onward_share": "доля суммы, быстро отправленная получателем дальше",
    "new_pair": "первый перевод между этими счетами",
    "night": "ночное время",
}
_DAY = 86_400.0


@dataclass(frozen=True)
class MlResult:
    scores: np.ndarray  # raw forest score per row, 0..1; about 0.5 is ordinary
    reasons: list[tuple[str, ...]]  # the most unusual features of each row
    note: str = ""  # why the model was not used, if it was not

    @property
    def available(self) -> bool:
        return not self.note


def _window_sum(times: np.ndarray, values: np.ndarray, start: float, end: float) -> float:
    """Sum of values with start <= time <= end; times are sorted."""
    low, high = np.searchsorted(times, start, "left"), np.searchsorted(times, end, "right")
    return float(values[low:high].sum())


def build_features(frame: pd.DataFrame, config: ScoringConfig) -> pd.DataFrame:
    """One row per transaction. `frame` must be chronological with a 0..n-1 index."""
    count = len(frame)
    seconds = (frame["timestamp"] - frame["timestamp"].min()).dt.total_seconds().to_numpy()
    amount = frame["amount"].to_numpy(dtype=float)
    logs = np.log(amount)
    overall = float(np.median(logs))
    sent = frame.groupby("sender_account").indices
    received = frame.groupby("receiver_account").indices
    table = {name: np.zeros(count) for name in FEATURE_LABELS}
    table["log_amount"] = logs
    hours = frame["timestamp"].dt.hour.to_numpy()
    start, end = config.night_start_hour, config.night_end_hour
    table["night"] = (((hours >= start) & (hours < end)) if start <= end else ((hours >= start) | (hours < end))).astype(float)
    table["new_pair"] = (~frame.duplicated(["sender_account", "receiver_account"])).astype(float).to_numpy()
    table["hours_since_sent"][:] = np.log1p(24 * 30)

    def shrunk_median(rows: np.ndarray) -> float:
        return (float(np.median(logs[rows])) * len(rows) + overall * 3) / (len(rows) + 3)

    for name, rows in sorted(sent.items()):
        times = seconds[rows]
        table["amount_vs_sender"][rows] = logs[rows] - shrunk_median(rows)
        table["hours_since_sent"][rows[1:]] = np.log1p(np.diff(times) / 3600)
        for window, column in ((3600.0, "sent_last_hour"), (_DAY, "sent_last_day")):
            table[column][rows] = np.log1p(np.arange(len(rows)) - np.searchsorted(times, times - window, "left"))
        incoming = received.get(name)
        if incoming is not None:
            for row in rows:
                came = _window_sum(seconds[incoming], amount[incoming], seconds[row] - _DAY, seconds[row] - 1e-6)
                table["forwarded_share"][row] = min(1.0, came / amount[row])
    for name, rows in sorted(received.items()):
        times, names = seconds[rows], frame["sender_account"].to_numpy()[rows]
        table["amount_vs_receiver"][rows] = logs[rows] - shrunk_median(rows)
        lows = np.searchsorted(times, times - _DAY, "left")
        table["senders_last_day"][rows] = [np.log1p(len(set(names[low:place + 1]))) for place, low in enumerate(lows)]
        outgoing = sent.get(name)
        if outgoing is not None:
            for row in rows:
                left = _window_sum(seconds[outgoing], amount[outgoing], seconds[row] + 1e-6, seconds[row] + _DAY)
                table["onward_share"][row] = min(1.0, left / amount[row])
    return pd.DataFrame(table)


def detect(frame: pd.DataFrame, config: ScoringConfig, seed: int | None = None) -> MlResult:
    """Fit on this dataset and score it. The seed is fixed, so the result is reproducible."""
    count = len(frame)
    if not config.ml_enabled:
        return MlResult(np.zeros(count), [()] * count, "Модель отключена в параметрах.")
    if count < config.ml_min_rows:
        return MlResult(np.zeros(count), [()] * count,
                        f"Модели нужно не меньше {config.ml_min_rows} транзакций, иначе понятие «обычного» неустойчиво.")
    try:
        from sklearn.ensemble import IsolationForest
    except ImportError:
        return MlResult(np.zeros(count), [()] * count, "Библиотека scikit-learn не установлена.")

    features = build_features(frame, config)
    forest = IsolationForest(n_estimators=config.ml_trees, max_samples=min(256, count),
                             random_state=config.ml_seed if seed is None else seed)
    values = features.to_numpy()
    forest.fit(values)
    scores = np.round(-forest.score_samples(values), 6)
    center = np.median(values, axis=0)
    spread = np.maximum(1.4826 * np.median(np.abs(values - center), axis=0), np.maximum(values.std(axis=0), 1e-9))
    distance = np.abs(values - center) / spread
    order = np.argsort(-distance, axis=1, kind="stable")[:, :3]
    names = list(features.columns)
    reasons = [tuple(names[column] for column in order[row] if distance[row, column] >= 1) for row in range(count)]
    return MlResult(scores, reasons)


def strength(score: float, config: ScoringConfig) -> float:
    return ramp(score, config.ml_score_start, config.ml_score_full)
