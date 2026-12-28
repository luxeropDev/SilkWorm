"""The one entry point that turns validated transactions into an analysis."""

from __future__ import annotations

from dataclasses import dataclass

import networkx as nx
import pandas as pd

from config.settings import DEFAULT_CONFIG, ScoringConfig
from core.analytics.account_intelligence import profile_accounts
from core.analytics.anomaly_detection import detect_amount, detect_fan_in, detect_structuring, detect_timing
from core.analytics.evidence import INDICATOR_LABELS, NEW_ACCOUNT, EvidenceBook, Finding
from core.analytics.flow_detection import report_pass_through, report_paths
from core.analytics.preprocessing import build_context
from core.analytics.risk_engine import RiskAssessment, assess
from core.network.chain_detection import find_paths
from core.network.flow_links import find_flow_links
from core.network.graph_builder import build_graph
from core.network.network_analysis import detect_communities
from core.text import counted


@dataclass
class Analysis:
    transactions: pd.DataFrame  # validated rows plus score, level, indicators, explanation
    accounts: pd.DataFrame  # indexed by account id
    findings: list[Finding]  # strongest and largest first
    transaction_risk: dict[str, RiskAssessment]
    account_risk: dict[str, RiskAssessment]
    graph: nx.MultiDiGraph
    config: ScoringConfig

    def findings_for(self, account: str) -> list[Finding]:
        return [finding for finding in self.findings if account in finding.accounts]


def _days(age: float) -> str:
    return counted(int(age), "день", "дня", "дней")


def _add_account_age(frame: pd.DataFrame, config: ScoringConfig, book: EvidenceBook) -> None:
    """Context only: the risk engine ignores it without flow or concentration evidence."""
    young = frame[frame["sender_account_age_days"] <= config.new_account_days]
    for row, account, age in zip(young.index, young["sender_account"], young["sender_account_age_days"], strict=True):
        book.on_transaction(row, NEW_ACCOUNT, 1.0, f"Счёту отправителя всего {_days(age)}. Это контекст, а не самостоятельное основание.")
    for account, age in young.groupby("sender_account")["sender_account_age_days"].min().items():
        book.on_account(account, NEW_ACCOUNT, 1.0, f"При первой отправке денег счёту было {_days(age)}. Это только контекст.")


def analyze(valid: pd.DataFrame, config: ScoringConfig = DEFAULT_CONFIG) -> Analysis:
    """Deterministic: the same rows and configuration always give the same result."""
    frame = valid.sort_values(["timestamp", "transaction_id"], kind="stable").reset_index(drop=True)
    context = build_context(frame, config)
    book = EvidenceBook()

    detect_amount(frame, context, config, book)
    detect_timing(frame, context, config, book)
    detect_fan_in(frame, context, config, book)
    detect_structuring(frame, config, book)
    links = find_flow_links(frame, context, config)
    report_pass_through(frame, links, book)
    report_paths(frame, find_paths(frame, links, config), config, book)
    _add_account_age(frame, config, book)

    risks = [assess(book.transactions.get(row, []), config) for row in range(len(frame))]
    scored = frame.assign(
        risk_score=[risk.score for risk in risks],
        risk_level=[risk.level for risk in risks],
        indicators=[", ".join(INDICATOR_LABELS[i] for i in risk.indicators) for risk in risks],
        explanation=[" ".join(risk.explanations) for risk in risks],
    )
    accounts, account_risk = profile_accounts(scored, book, config, detect_communities(scored))
    findings = sorted(book.findings, key=lambda f: (-round(f.strength, 2), -f.amount, f.finding_id))
    return Analysis(
        transactions=scored, accounts=accounts, findings=findings,
        transaction_risk=dict(zip(scored["transaction_id"], risks, strict=True)),
        account_risk=account_risk, graph=build_graph(scored, accounts), config=config)
