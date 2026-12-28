"""Markdown reports. Every figure is read from the analysis; nothing is recomputed."""

from __future__ import annotations

import pandas as pd

from config.settings import DISCLAIMER, HIGH_THRESHOLD, LEVEL_LABELS, MEDIUM_THRESHOLD
from core.analytics.evidence import INDICATOR_LABELS
from core.analytics.pipeline import Analysis
from core.analytics.preprocessing import format_amount
from core.ingestion.statistics import describe
from core.text import number, transfers


def _cell(value) -> str:
    return str(value).replace("\\", "\\\\").replace("|", "\\|").replace("<", "&lt;").replace("\n", " ")


def _table(headers: list[str], rows: list[list]) -> list[str]:
    return ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers),
            *("| " + " | ".join(_cell(value) for value in row) + " |" for row in rows), ""]


def _transactions(table: pd.DataFrame) -> list[str]:
    return _table(["Оценка", "Уровень", "Транзакция", "Время", "Отправитель", "Получатель", "Сумма", "Объяснение"], [
        [row.risk_score, LEVEL_LABELS[row.risk_level], row.transaction_id, f"{row.timestamp:%d.%m.%Y %H:%M}",
         row.sender_account, row.receiver_account, format_amount(row.amount), row.explanation]
        for row in table.itertuples()])


def _findings(findings) -> list[str]:
    lines: list[str] = []
    for finding in findings:
        lines += [f"### {_cell(finding.title)}", "",
                  f"*{INDICATOR_LABELS[finding.kind]}, {finding.start:%d.%m.%Y %H:%M} — {finding.end:%d.%m.%Y %H:%M}*", "",
                  _cell(finding.summary), "", f"Транзакции: {_cell(', '.join(finding.transaction_ids))}", ""]
    return lines or ["Схемы не обнаружены.", ""]


def dataset_report(analysis: Analysis, source_name: str) -> str:
    stats = describe(analysis.transactions)
    levels = analysis.transactions["risk_level"].value_counts()
    high = analysis.transactions.query("risk_level == 'High'").sort_values(["risk_score", "transaction_id"], ascending=[False, True])
    accounts = analysis.accounts.query("risk_level == 'High'")
    return "\n".join([
        "# Аналитический отчёт SilkWorm", "", f"> {DISCLAIMER}", "",
        f"Исходный файл: {_cell(source_name)}", "",
        *_table(["Показатель", "Значение"], [
            ["Транзакции", number(stats.transactions)], ["Счета", number(stats.accounts)],
            ["Объём переводов", format_amount(stats.volume)],
            ["Период", f"{stats.first:%d.%m.%Y} — {stats.last:%d.%m.%Y}"],
            [f"Высокий риск ({HIGH_THRESHOLD}–100)", int(levels.get("High", 0))],
            [f"Средний риск ({MEDIUM_THRESHOLD}–{HIGH_THRESHOLD - 1})", int(levels.get("Medium", 0))],
            [f"Низкий риск (0–{MEDIUM_THRESHOLD - 1})", int(levels.get("Low", 0))]]),
        "## Обнаруженные схемы", "", *_findings(analysis.findings),
        "## Счета с высоким риском", "",
        *_table(["Оценка", "Счёт", "Индикаторы", "Объяснение"], [
            [row.risk_score, row.Index, row.indicators, row.explanation] for row in accounts.itertuples()]),
        "## Транзакции с высоким риском", "", *_transactions(high),
        "## Как читать отчёт", "",
        "Оценки рассчитаны по правилам и не сверялись с подтверждёнными случаями. Счёт может попасть в отчёт и как "
        "пострадавший. У крупных, срочных и ночных переводов часто есть обычные причины.", "",
    ])


def account_report(analysis: Analysis, account: str) -> str:
    row = analysis.accounts.loc[account]
    risk = analysis.account_risk[account]
    table = analysis.transactions
    history = table[(table["sender_account"] == account) | (table["receiver_account"] == account)]
    return "\n".join([
        f"# Счёт {_cell(account)}", "", f"> {DISCLAIMER}", "",
        f"**Оценка риска: {risk.score}/100, {LEVEL_LABELS[risk.level].lower()} риск**", "",
        *(f"- {_cell(text)}" for text in risk.explanations), "",
        *_table(["Показатель", "Значение"], [
            ["Входящие переводы", f"{format_amount(row.incoming_volume)}, {transfers(row.incoming_count)}"],
            ["Исходящие переводы", f"{format_amount(row.outgoing_volume)}, {transfers(row.outgoing_count)}"],
            ["Контрагенты", row.counterparties],
            ["Период активности", f"{row.first_seen:%d.%m.%Y %H:%M} — {row.last_seen:%d.%m.%Y %H:%M}"]]),
        "## Обнаруженные схемы", "", *_findings(analysis.findings_for(account)),
        "## Транзакции", "", *_transactions(history),
    ])
