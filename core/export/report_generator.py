"""Markdown reports. Every figure is read from the analysis; nothing is recomputed."""

from __future__ import annotations

import pandas as pd

from config.settings import DISCLAIMER, HIGH_THRESHOLD, MEDIUM_THRESHOLD
from core.analytics.evidence import INDICATOR_LABELS
from core.analytics.pipeline import Analysis
from core.analytics.preprocessing import format_amount
from core.ingestion.statistics import describe


def _cell(value) -> str:
    return str(value).replace("\\", "\\\\").replace("|", "\\|").replace("<", "&lt;").replace("\n", " ")


def _table(headers: list[str], rows: list[list]) -> list[str]:
    return ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers),
            *("| " + " | ".join(_cell(value) for value in row) + " |" for row in rows), ""]


def _transactions(table: pd.DataFrame) -> list[str]:
    return _table(["Score", "Level", "Transaction", "Time", "From", "To", "Amount", "Why"], [
        [row.risk_score, row.risk_level, row.transaction_id, f"{row.timestamp:%Y-%m-%d %H:%M}",
         row.sender_account, row.receiver_account, format_amount(row.amount), row.explanation]
        for row in table.itertuples()])


def _findings(findings) -> list[str]:
    lines: list[str] = []
    for finding in findings:
        lines += [f"### {_cell(finding.title)}", "",
                  f"*{INDICATOR_LABELS[finding.kind]}, {finding.start:%Y-%m-%d %H:%M} to {finding.end:%Y-%m-%d %H:%M}*", "",
                  _cell(finding.summary), "", f"Transactions: {_cell(', '.join(finding.transaction_ids))}", ""]
    return lines or ["No patterns were detected.", ""]


def dataset_report(analysis: Analysis, source_name: str) -> str:
    stats = describe(analysis.transactions)
    levels = analysis.transactions["risk_level"].value_counts()
    high = analysis.transactions.query("risk_level == 'High'").sort_values(["risk_score", "transaction_id"], ascending=[False, True])
    accounts = analysis.accounts.query("risk_level == 'High'")
    return "\n".join([
        "# SilkWorm analytical report", "", f"> {DISCLAIMER}", "",
        f"Source file: {_cell(source_name)}", "",
        *_table(["Measure", "Value"], [
            ["Transactions", f"{stats.transactions:,}"], ["Accounts", f"{stats.accounts:,}"],
            ["Volume", format_amount(stats.volume)],
            ["Period", f"{stats.first:%Y-%m-%d} to {stats.last:%Y-%m-%d}"],
            [f"High risk ({HIGH_THRESHOLD}-100)", int(levels.get("High", 0))],
            [f"Medium risk ({MEDIUM_THRESHOLD}-{HIGH_THRESHOLD - 1})", int(levels.get("Medium", 0))],
            ["Low risk", int(levels.get("Low", 0))]]),
        "## Detected patterns", "", *_findings(analysis.findings),
        "## High-risk accounts", "",
        *_table(["Score", "Account", "Indicators", "Why"], [
            [row.risk_score, row.Index, row.indicators, row.explanation] for row in accounts.itertuples()]),
        "## High-risk transactions", "", *_transactions(high),
        "## How to read this", "",
        "Scores are rule-based and were not checked against confirmed cases. An account can appear here as a victim. "
        "Large, urgent or night-time transfers often have ordinary reasons.", "",
    ])


def account_report(analysis: Analysis, account: str) -> str:
    row = analysis.accounts.loc[account]
    risk = analysis.account_risk[account]
    table = analysis.transactions
    history = table[(table["sender_account"] == account) | (table["receiver_account"] == account)]
    return "\n".join([
        f"# Account {_cell(account)}", "", f"> {DISCLAIMER}", "",
        f"**Risk: {risk.score}/100, {risk.level}**", "",
        *(f"- {_cell(text)}" for text in risk.explanations), "",
        *_table(["Measure", "Value"], [
            ["Received", f"{format_amount(row.incoming_volume)} in {row.incoming_count} transfers"],
            ["Sent", f"{format_amount(row.outgoing_volume)} in {row.outgoing_count} transfers"],
            ["Counterparties", row.counterparties],
            ["Active", f"{row.first_seen:%Y-%m-%d %H:%M} to {row.last_seen:%Y-%m-%d %H:%M}"]]),
        "## Detected patterns", "", *_findings(analysis.findings_for(account)),
        "## Transactions", "", *_transactions(history),
    ])
