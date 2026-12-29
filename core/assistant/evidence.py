"""The only data that may leave the computer: calculated facts under pseudonyms.

No text from the file is included. Accounts, transactions and patterns get short
labels (S1, T1, P1), the city is left out and the channel is reduced to a known
word, so a name or an instruction hidden in the dataset cannot reach the model.
The labels are replaced with the real identifiers here, after the answer.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

import pandas as pd

from config.settings import LEVEL_LABELS
from core.analytics.evidence import INDICATOR_LABELS
from core.analytics.pipeline import Analysis
from core.network.flow_allocation import allocate_account

MAX_TRANSACTIONS, MAX_PATTERNS, MAX_NEIGHBOURS = 14, 6, 10
LABEL = re.compile(r"(?<![A-Za-zА-Яа-яЁё0-9])([STP]\d{1,3})(?![A-Za-zА-Яа-яЁё0-9])")
_CHANNELS = {"card", "web", "mobile", "atm"}
LIMITS = [
    "Оценка рассчитана по правилам и не является вероятностью или доказательством.",
    "Связь поступлений и отправок выведена по сумме и времени, а не доказана.",
    "Известны только операции из одного файла; истории до и после периода нет.",
    "Счёт может принадлежать пострадавшему.",
]


@dataclass(frozen=True)
class EvidencePack:
    data: dict  # exactly what is sent
    names: dict[str, str]  # label -> real identifier, never sent

    def to_json(self) -> str:
        return json.dumps(self.data, ensure_ascii=False, indent=1)

    def restore(self, text: str) -> str:
        """Put real identifiers back into a finished answer."""
        return LABEL.sub(lambda match: self.names.get(match[1], match[1]), text)


def _number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else round(float(value), 2)


def build_evidence(result: Analysis, account: str) -> EvidencePack:
    names: dict[str, str] = {}
    labels: dict[tuple[str, str], str] = {}

    def label(kind: str, value: str) -> str:
        if (kind, value) not in labels:
            labels[kind, value] = code = f"{kind}{sum(k == kind for k, _ in labels) + 1}"
            names[code] = value
        return labels[kind, value]

    label("S", account)
    row, risk = result.accounts.loc[account], result.account_risk[account]
    table = result.transactions
    own = table[(table["sender_account"] == account) | (table["receiver_account"] == account)]
    findings = result.findings_for(account)[:MAX_PATTERNS]

    key = own.sort_values(["risk_score", "amount", "transaction_id"], ascending=[False, False, True]).head(MAX_TRANSACTIONS)
    in_patterns = {tx for finding in findings for tx in finding.transaction_ids}
    extra = table[table["transaction_id"].isin(in_patterns - set(key["transaction_id"]))].head(MAX_TRANSACTIONS)
    transactions = []
    for item in pd.concat([key, extra]).sort_values(["timestamp", "transaction_id"]).itertuples():
        transactions.append({
            "id": label("T", item.transaction_id), "time": f"{item.timestamp:%Y-%m-%d %H:%M}",
            "from": label("S", item.sender_account), "to": label("S", item.receiver_account),
            "amount_kzt": _number(item.amount), "channel": item.channel if item.channel in _CHANNELS else "other",
            "score": int(item.risk_score),
            "indicators": [INDICATOR_LABELS[name] for name in result.transaction_risk[item.transaction_id].indicators]})

    patterns = [{
        "id": label("P", finding.finding_id), "type": INDICATOR_LABELS[finding.kind],
        "accounts": [label("S", name) for name in finding.accounts[:MAX_NEIGHBOURS]],
        "transactions": [labels["T", tx] for tx in finding.transaction_ids if ("T", tx) in labels],
        "amount_kzt": _number(finding.amount),
        "duration_hours": round((finding.end - finding.start).total_seconds() / 3600, 1)} for finding in findings]

    others = own["receiver_account"].where(own["sender_account"] == account, own["sender_account"])
    near = result.accounts.loc[sorted(set(others) - {account})].sort_values("risk_score", ascending=False, kind="stable")
    flow = allocate_account(table, account, result.links, result.config)
    data = {
        "account": "S1", "score": risk.score, "level": LEVEL_LABELS[risk.level],
        "reasons": [{"indicator": INDICATOR_LABELS[item.indicator], "points": round(item.points)} for item in risk.contributions],
        "statistics": {
            "incoming_count": int(row.incoming_count), "incoming_kzt": _number(row.incoming_volume),
            "outgoing_count": int(row.outgoing_count), "outgoing_kzt": _number(row.outgoing_volume),
            "counterparties": int(row.counterparties),
            "account_age_days": None if pd.isna(row.account_age_days) else int(row.account_age_days)},
        "flow": {"received_then_sent_kzt": _number(round(flow.explained)), "source_is_ambiguous": flow.ambiguous},
        "key_transactions": transactions, "patterns": patterns,
        "neighbours": [{"id": label("S", name), "score": int(item.risk_score)} for name, item in near.head(MAX_NEIGHBOURS).iterrows()],
        "limitations": LIMITS,
    }
    return EvidencePack(data, names)
