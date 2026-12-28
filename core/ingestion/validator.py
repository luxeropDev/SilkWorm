"""Validate raw rows. A bad row is quarantined with a reason; it never disappears."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from config.settings import REQUIRED_COLUMNS
from core.ingestion.loader import DataFileError, RawTable, load_csv

_FALLBACK_FORMATS = ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M")
_OFFSET_SUFFIX = r"(?:Z|[+-]\d{2}:?\d{2})$"


@dataclass
class Dataset:
    """Outcome of ingestion."""

    valid: pd.DataFrame
    invalid: pd.DataFrame  # original strings plus `source_line` and `problem`
    warnings: list[str] = field(default_factory=list)

    @property
    def total_rows(self) -> int:
        return len(self.valid) + len(self.invalid)

    def problem_counts(self) -> dict[str, int]:
        counts: Counter[str] = Counter()
        for text in self.invalid["problem"]:
            counts.update(text.split("; "))
        return dict(counts.most_common())


def _parse_timestamps(values: pd.Series) -> pd.Series:
    parsed = pd.to_datetime(values, format="ISO8601", errors="coerce", utc=True)
    for fmt in _FALLBACK_FORMATS:
        gaps = parsed.isna()
        if not gaps.any():
            break
        parsed = parsed.fillna(pd.to_datetime(values.where(gaps), format=fmt, errors="coerce", utc=True))
    return parsed.dt.tz_localize(None)


def validate(raw: RawTable) -> Dataset:
    source = raw.frame.reset_index(drop=True)
    text = source[list(REQUIRED_COLUMNS)].apply(lambda column: column.astype(str).str.strip())
    warnings = list(raw.notes)

    timestamp = _parse_timestamps(text["timestamp"])
    amount = pd.to_numeric(text["amount"].str.replace(r"[\s\u00a0]", "", regex=True), errors="coerce").astype(float)
    amount = amount.where(np.isfinite(amount))
    age = pd.to_numeric(text["sender_account_age_days"], errors="coerce").astype(float)
    age = age.where(np.isfinite(age) & (age >= 0))

    checks = {
        "missing transaction_id": text["transaction_id"] == "",
        "missing sender_account": text["sender_account"] == "",
        "missing receiver_account": text["receiver_account"] == "",
        "invalid timestamp": timestamp.isna(),
        "amount is not a number": amount.isna(),
        "amount is not positive": amount <= 0,
    }
    bad = np.logical_or.reduce([mask.to_numpy(dtype=bool) for mask in checks.values()])
    # The first *usable* row keeps the identifier; later ones are quarantined.
    candidates = text["transaction_id"].where(~bad)
    checks["duplicate transaction_id"] = candidates.notna() & candidates.duplicated(keep="first")
    bad = bad | checks["duplicate transaction_id"].to_numpy(dtype=bool)

    valid = pd.DataFrame({
        "transaction_id": text["transaction_id"],
        "timestamp": timestamp,
        "sender_account": text["sender_account"],
        "receiver_account": text["receiver_account"],
        "amount": amount,
        "channel": text["channel"].str.lower().replace("", "unknown"),
        "city": text["city"].replace("", "unknown"),
        "sender_account_age_days": age,
    })[~bad]
    valid = valid.sort_values(["timestamp", "transaction_id"], kind="stable").reset_index(drop=True)
    if not valid.empty and (valid["amount"] % 1 == 0).all():
        valid["amount"] = valid["amount"].astype("int64")

    reasons = [
        "; ".join(name for name, mask in checks.items() if mask.iloc[row]) for row in np.flatnonzero(bad)
    ]
    invalid = source[bad].copy()
    invalid["problem"] = reasons
    if raw.malformed:
        broken = pd.DataFrame([
            {**dict.fromkeys(REQUIRED_COLUMNS, ""), "transaction_id": line_text[:120],
             "source_line": line, "problem": "wrong number of fields"}
            for line, line_text in raw.malformed
        ])
        invalid = pd.concat([invalid, broken], ignore_index=True)
    invalid = invalid[["source_line", "problem", *REQUIRED_COLUMNS]].sort_values("source_line").reset_index(drop=True)

    warnings += _soft_warnings(text[~bad], valid)
    return Dataset(valid, invalid, warnings)


def _soft_warnings(text: pd.DataFrame, valid: pd.DataFrame) -> list[str]:
    """Problems that do not prevent analysis of a row."""
    found = {
        "{n} rows have no channel; shown as 'unknown'.": int((text["channel"] == "").sum()),
        "{n} rows have no city; shown as 'unknown'.": int((text["city"] == "").sum()),
        "{n} rows have a missing or invalid account age; age context is skipped for them.":
            int(valid["sender_account_age_days"].isna().sum()),
        "{n} transfers have the same sender and receiver; they are left out of flow analysis.":
            int((valid["sender_account"] == valid["receiver_account"]).sum()),
        "{n} timestamps carry a time-zone offset and were converted to UTC; night hours follow UTC for them.":
            int(text["timestamp"].str.contains(_OFFSET_SUFFIX, regex=True).sum()),
    }
    return [message.format(n=count) for message, count in found.items() if count]


def ingest(content: bytes) -> Dataset:
    """Load and validate. Raises DataFileError when nothing can be analysed."""
    dataset = validate(load_csv(content))
    if dataset.valid.empty:
        problems = ", ".join(f"{name} ({count})" for name, count in dataset.problem_counts().items())
        raise DataFileError(f"No valid transactions were found. Problems: {problems}.")
    return dataset
