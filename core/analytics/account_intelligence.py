"""Account-level facts and risk."""

from __future__ import annotations

import pandas as pd

from config.settings import ScoringConfig
from core.analytics.evidence import INDICATOR_LABELS, EvidenceBook
from core.analytics.risk_engine import RiskAssessment, assess


def profile_accounts(
    scored: pd.DataFrame, book: EvidenceBook, config: ScoringConfig, communities: dict[str, int],
) -> tuple[pd.DataFrame, dict[str, RiskAssessment]]:
    """One row per account, indexed by account id, highest risk first."""
    names = sorted(set(scored["sender_account"]) | set(scored["receiver_account"]))
    assessments = {name: assess(book.accounts.get(name, []), config) for name in names}

    out = scored.groupby("sender_account").agg(
        outgoing_count=("amount", "size"), outgoing_volume=("amount", "sum"),
        out_first=("timestamp", "min"), out_last=("timestamp", "max"), account_age_days=("sender_account_age_days", "last"))
    inc = scored.groupby("receiver_account").agg(
        incoming_count=("amount", "size"), incoming_volume=("amount", "sum"),
        in_first=("timestamp", "min"), in_last=("timestamp", "max"))
    table = pd.DataFrame(index=pd.Index(names, name="account")).join(out).join(inc)

    pairs = pd.concat([
        scored[["sender_account", "receiver_account"]].set_axis(["account", "other"], axis=1),
        scored[["receiver_account", "sender_account"]].set_axis(["account", "other"], axis=1),
    ])
    pairs = pairs[pairs["account"] != pairs["other"]]
    table["counterparties"] = pairs.groupby("account")["other"].nunique()

    for column in ("outgoing_count", "incoming_count", "counterparties"):
        table[column] = table[column].fillna(0).astype(int)
    for column in ("outgoing_volume", "incoming_volume"):
        table[column] = table[column].fillna(0.0).astype(float)
    table["first_seen"] = table[["out_first", "in_first"]].min(axis=1)
    table["last_seen"] = table[["out_last", "in_last"]].max(axis=1)
    active_days = (table["last_seen"] - table["first_seen"]).dt.total_seconds() / 86400
    table["transactions_per_day"] = (table["outgoing_count"] + table["incoming_count"]) / active_days.clip(lower=1)
    table["community"] = pd.Series(communities, dtype="Int64")
    table["risk_score"] = [assessments[name].score for name in names]
    table["risk_level"] = [assessments[name].level for name in names]
    table["indicators"] = [", ".join(INDICATOR_LABELS[i] for i in assessments[name].indicators) for name in names]
    table["explanation"] = [" ".join(assessments[name].explanations) for name in names]
    order = ["risk_score", "risk_level", "indicators", "explanation", "incoming_count", "outgoing_count",
             "incoming_volume", "outgoing_volume", "counterparties", "transactions_per_day",
             "first_seen", "last_seen", "account_age_days", "community"]
    table = table[order].reset_index().sort_values(["risk_score", "account"], ascending=[False, True])
    return table.set_index("account"), assessments
