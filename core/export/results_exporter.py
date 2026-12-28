"""CSV exports. `results.csv` has a fixed two-column contract."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

from config.settings import LEVEL_LABELS

RESULT_COLUMNS = ["transaction_id", "risk_score"]


def build_results(scored: pd.DataFrame) -> pd.DataFrame:
    """Exactly the scores held by the analysis, ordered by transaction id."""
    results = scored[RESULT_COLUMNS].copy()
    results["risk_score"] = results["risk_score"].astype("int64")
    if results["transaction_id"].duplicated().any():
        raise ValueError("Идентификаторы транзакций в results.csv не должны повторяться.")
    if not results["risk_score"].between(0, 100).all():
        raise ValueError("Оценка риска должна быть от 0 до 100.")
    return results.sort_values("transaction_id", kind="stable").reset_index(drop=True)


def results_csv(scored: pd.DataFrame) -> bytes:
    return build_results(scored).to_csv(index=False, sep=",", lineterminator="\n").encode("utf-8")


def write_results(scored: pd.DataFrame, path: Path) -> int:
    """Write atomically, so a failure never leaves a half-written file. Returns the row count."""
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(results_csv(scored))
    os.replace(temporary, path)
    return len(scored)


def table_csv(table: pd.DataFrame) -> bytes:
    """Working export for spreadsheets: BOM for Cyrillic, text cells cannot start a formula."""
    def neutralise(value):
        return f"'{value}" if isinstance(value, str) and value[:1] in "=+-@\t\r" and value else value

    safe = table.copy()
    if "risk_level" in safe:
        safe["risk_level"] = safe["risk_level"].map(LEVEL_LABELS)
    for column in safe.columns:
        if not (pd.api.types.is_numeric_dtype(safe[column]) or pd.api.types.is_datetime64_any_dtype(safe[column])):
            safe[column] = safe[column].map(neutralise)
    return safe.to_csv(index=False, lineterminator="\n").encode("utf-8-sig")
