"""The one entry point that turns validated transactions into an analysis."""

from __future__ import annotations

from dataclasses import dataclass, field

import networkx as nx
import pandas as pd

from config.settings import DEFAULT_CONFIG, ScoringConfig
from core.analytics.account_intelligence import profile_accounts
from core.analytics.anomaly_detection import detect_amount, detect_fan_in, detect_structuring, detect_timing
from core.analytics import ml_anomaly
from core.analytics.evidence import INDICATOR_LABELS, ML, NEW_ACCOUNT, EvidenceBook, Finding
from core.analytics.flow_detection import report_pass_through, report_paths, report_uniform_fees
from core.analytics.preprocessing import build_context
from core.analytics.risk_engine import RiskAssessment, assess
from core.network.chain_detection import find_paths
from core.network.flow_links import FlowLink, find_flow_links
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
    links: list[FlowLink] = field(default_factory=list)  # accepted "money moved on" hypotheses
    notes: list[str] = field(default_factory=list)  # limits reached during this analysis
    ml_note: str = ""  # why there is no model opinion, if there is none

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


def _add_model_opinion(frame: pd.DataFrame, config: ScoringConfig, book: EvidenceBook) -> ml_anomaly.MlResult:
    """The model is always reported next to the score; it enters the score only with a positive weight."""
    result = ml_anomaly.detect(frame, config)
    if result.available and config.weight_ml > 0:
        for row, score in enumerate(result.scores):
            why = ", ".join(ml_anomaly.FEATURE_LABELS[name] for name in result.reasons[row]) or "сочетание признаков"
            book.on_transaction(row, ML, ml_anomaly.strength(score, config),
                                f"Модель считает операцию необычной для этого набора: {why}.")
    return result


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
    notes: list[str] = []
    paths = find_paths(frame, links, config, notes)
    report_paths(frame, paths, config, book)
    report_uniform_fees(frame, paths, config, book)
    _add_account_age(frame, config, book)
    model = _add_model_opinion(frame, config, book)

    unusual = pd.Series(pd.NA, index=frame.index, dtype="Int64")
    if model.available:
        unusual = pd.Series(model.scores).rank(pct=True).mul(100).round().astype("Int64")
    risks = [assess(book.transactions.get(row, []), config) for row in range(len(frame))]
    scored = frame.assign(
        risk_score=[risk.score for risk in risks],
        risk_level=[risk.level for risk in risks],
        indicators=[", ".join(INDICATOR_LABELS[i] for i in risk.indicators) for risk in risks],
        explanation=[" ".join(risk.explanations) for risk in risks],
        ml_percentile=unusual,
        ml_reasons=[", ".join(ml_anomaly.FEATURE_LABELS[name] for name in reasons) for reasons in model.reasons],
    )
    accounts, account_risk = profile_accounts(scored, book, config, detect_communities(scored))
    findings = sorted(book.findings, key=lambda f: (-round(f.strength, 2), -f.amount, f.finding_id))
    return Analysis(
        transactions=scored, accounts=accounts, findings=findings,
        transaction_risk=dict(zip(scored["transaction_id"], risks, strict=True)),
        account_risk=account_risk, graph=build_graph(scored, accounts), config=config,
        links=links, notes=notes, ml_note=model.note)
