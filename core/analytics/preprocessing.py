"""Shared numeric helpers and the per-dataset context used by all detectors."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from config.settings import ScoringConfig
from core.text import number


def ramp(value: float, start: float, full: float) -> float:
    """Linear 0..1 strength between two evidence levels."""
    if full <= start:
        return float(value >= full)
    return float(min(1.0, max(0.0, (value - start) / (full - start))))


@dataclass(frozen=True)
class DatasetContext:
    """What 'a material amount' means in this particular dataset."""

    amount_low: float
    amount_high: float

    def materiality(self, amount: float) -> float:
        """0 for everyday sums, 1 for sums at the top of the dataset (log scale)."""
        if self.amount_high <= self.amount_low:  # nearly all sums are equal: only a larger one stands out
            return float(amount > self.amount_low)
        return ramp(float(np.log(amount)), float(np.log(self.amount_low)), float(np.log(self.amount_high)))


def build_context(transactions: pd.DataFrame, config: ScoringConfig) -> DatasetContext:
    amount = transactions["amount"]
    return DatasetContext(
        amount_low=float(amount.quantile(config.materiality_low_quantile)),
        amount_high=float(amount.quantile(config.materiality_high_quantile)),
    )


def hours_between(earlier: pd.Timestamp, later: pd.Timestamp) -> float:
    return (later - earlier).total_seconds() / 3600


def format_amount(value: float) -> str:
    return f"{number(value)}\u00a0₸"


def format_gap(hours: float) -> str:
    if hours < 1:
        return f"{max(1, round(hours * 60))}\u00a0мин"
    if hours < 48:
        return f"{number(hours, 1)}\u00a0ч"
    return f"{number(hours / 24, 1)}\u00a0сут"
