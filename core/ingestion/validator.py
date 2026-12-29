"""Validate raw rows. A bad row is quarantined with a reason; it never disappears."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from config.settings import MAX_ID_LENGTH, REQUIRED_COLUMNS
from core.ingestion.loader import DataFileError, RawTable, load_csv

_FALLBACK_FORMATS = ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M")
_OFFSET_SUFFIX = r"(?:Z|[+-]\d{2}:?\d{2})$"
_DUPLICATE = "повтор transaction_id"
UNKNOWN = "не указан"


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


def parse_timestamps(values: pd.Series) -> pd.Series:
    parsed = pd.to_datetime(values, format="ISO8601", errors="coerce", utc=True)
    for fmt in _FALLBACK_FORMATS:
        gaps = parsed.isna()
        if not gaps.any():
            break
        parsed = parsed.fillna(pd.to_datetime(values.where(gaps), format=fmt, errors="coerce", utc=True))
    return parsed.dt.tz_localize(None)


def bad_identifier(values: pd.Series) -> pd.Series:
    """Too long to be an identifier, or containing invisible control characters."""
    return (values.str.len() > MAX_ID_LENGTH) | values.str.contains(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e]", regex=True)


def validate(raw: RawTable) -> Dataset:
    source = raw.frame.reset_index(drop=True)
    text = source[list(REQUIRED_COLUMNS)].apply(lambda column: column.astype(str).str.strip())
    warnings = list(raw.notes)

    timestamp = parse_timestamps(text["timestamp"])
    amount = pd.to_numeric(text["amount"].str.replace(r"[\s\u00a0]", "", regex=True), errors="coerce").astype(float)
    amount = amount.where(np.isfinite(amount))
    age = pd.to_numeric(text["sender_account_age_days"], errors="coerce").astype(float)
    age = age.where(np.isfinite(age) & (age >= 0))

    checks = {
        "нет transaction_id": text["transaction_id"] == "",
        "нет sender_account": text["sender_account"] == "",
        "нет receiver_account": text["receiver_account"] == "",
        "недопустимый идентификатор": bad_identifier(text["transaction_id"]) | bad_identifier(text["sender_account"])
        | bad_identifier(text["receiver_account"]),
        "неверная дата или время": timestamp.isna(),
        "сумма не является числом": amount.isna(),
        "сумма не больше нуля": amount <= 0,
    }
    bad = np.logical_or.reduce([mask.to_numpy(dtype=bool) for mask in checks.values()])
    # The first *usable* row keeps the identifier; later ones are quarantined.
    candidates = text["transaction_id"].where(~bad)
    checks[_DUPLICATE] = candidates.notna() & candidates.duplicated(keep="first")
    bad = bad | checks[_DUPLICATE].to_numpy(dtype=bool)

    valid = pd.DataFrame({
        "transaction_id": text["transaction_id"],
        "timestamp": timestamp,
        "sender_account": text["sender_account"],
        "receiver_account": text["receiver_account"],
        "amount": amount,
        "channel": text["channel"].str.lower().replace("", UNKNOWN),
        "city": text["city"].replace("", UNKNOWN),
        "sender_account_age_days": age,
    })[~bad]
    valid = valid.sort_values(["timestamp", "transaction_id"], kind="stable").reset_index(drop=True)
    # Beyond 2**53 a float no longer holds whole numbers exactly, and int64 would overflow.
    if not valid.empty and (valid["amount"] % 1 == 0).all() and valid["amount"].max() < 2 ** 53:
        valid["amount"] = valid["amount"].astype("int64")

    reasons = [
        "; ".join(name for name, mask in checks.items() if mask.iloc[row]) for row in np.flatnonzero(bad)
    ]
    invalid = source[bad].copy()
    invalid["problem"] = reasons
    if raw.malformed:
        broken = pd.DataFrame([
            {**dict.fromkeys(REQUIRED_COLUMNS, ""), "transaction_id": line_text[:120],
             "source_line": line, "problem": "неверное число полей"}
            for line, line_text in raw.malformed
        ])
        invalid = pd.concat([invalid, broken], ignore_index=True)
    invalid = invalid[["source_line", "problem", *REQUIRED_COLUMNS]].sort_values("source_line").reset_index(drop=True)

    warnings += _soft_warnings(text[~bad], valid)
    return Dataset(valid, invalid, warnings)


def _soft_warnings(text: pd.DataFrame, valid: pd.DataFrame) -> list[str]:
    """Problems that do not prevent analysis of a row."""
    found = {
        "Канал не указан, строк: {n}. На оценку это не влияет.": int((text["channel"] == "").sum()),
        "Город не указан, строк: {n}. На оценку это не влияет.": int((text["city"] == "").sum()),
        "Возраст счёта отсутствует или неверен, строк: {n}. Для них он не учитывается.":
            int(valid["sender_account_age_days"].isna().sum()),
        "Отправитель и получатель совпадают, строк: {n}. В анализе движения средств они не участвуют.":
            int((valid["sender_account"] == valid["receiver_account"]).sum()),
        "Время указано с часовым поясом, строк: {n}. Оно переведено в UTC, и ночные часы для них считаются по UTC.":
            int(text["timestamp"].str.contains(_OFFSET_SUFFIX, regex=True).sum()),
    }
    return [message.format(n=count) for message, count in found.items() if count]


def ingest(content: bytes) -> Dataset:
    """Load and validate. Raises DataFileError when nothing can be analysed."""
    dataset = validate(load_csv(content))
    if dataset.valid.empty:
        problems = ", ".join(f"{name} ({count})" for name, count in dataset.problem_counts().items())
        raise DataFileError(f"Корректных транзакций не найдено. Проблемы: {problems}.")
    return dataset
