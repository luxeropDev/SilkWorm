"""Descriptive statistics of a validated dataset."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class DatasetStatistics:
    transactions: int
    accounts: int
    senders: int
    receivers: int
    volume: float
    mean_amount: float
    median_amount: float
    max_amount: float
    first: pd.Timestamp
    last: pd.Timestamp


def describe(valid: pd.DataFrame) -> DatasetStatistics:
    amount = valid["amount"]
    return DatasetStatistics(
        transactions=len(valid),
        accounts=len(set(valid["sender_account"]) | set(valid["receiver_account"])),
        senders=int(valid["sender_account"].nunique()),
        receivers=int(valid["receiver_account"].nunique()),
        volume=float(amount.sum()),
        mean_amount=float(amount.mean()),
        median_amount=float(amount.median()),
        max_amount=float(amount.max()),
        first=valid["timestamp"].min(),
        last=valid["timestamp"].max(),
    )
