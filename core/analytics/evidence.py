"""Vocabulary shared by detectors, the risk engine and the interface."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

AMOUNT = "amount"
NIGHT = "night"
BURST = "burst"
PASS_THROUGH = "pass_through"
CHAIN = "chain"
CIRCULAR = "circular"
FAN_IN = "fan_in"
STRUCTURING = "structuring"
UNIFORM_FEE = "uniform_fee"
NEW_ACCOUNT = "new_account"
ML = "ml"

INDICATOR_LABELS: dict[str, str] = {
    AMOUNT: "Необычная сумма",
    NIGHT: "Ночная операция",
    BURST: "Частая серия переводов",
    PASS_THROUGH: "Быстрый транзит",
    CHAIN: "Цепочка посредников",
    CIRCULAR: "Циклическое движение средств",
    FAN_IN: "Концентрация отправителей",
    STRUCTURING: "Суммы чуть ниже лимита",
    UNIFORM_FEE: "Единая ставка посредников",
    NEW_ACCOUNT: "Новый счёт (контекст)",
    ML: "Необычность по модели",
}


@dataclass(frozen=True)
class Evidence:
    """One measured observation. `strength` is 0..1, before weighting."""

    indicator: str
    strength: float
    text: str


@dataclass(frozen=True)
class Finding:
    """A pattern spanning several transactions: one item on the analyst's worklist."""

    finding_id: str
    kind: str  # an indicator key
    title: str
    summary: str
    accounts: tuple[str, ...]  # in flow order where the pattern has one
    transaction_ids: tuple[str, ...]  # chronological
    amount: float  # the sum that entered the pattern
    strength: float
    start: pd.Timestamp
    end: pd.Timestamp


@dataclass
class EvidenceBook:
    """Collects everything detectors report."""

    transactions: dict[int, list[Evidence]] = field(default_factory=dict)  # by row position
    accounts: dict[str, list[Evidence]] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    _numbers: dict[str, int] = field(default_factory=dict)  # findings per kind, for their ids

    def on_transaction(self, row: int, indicator: str, strength: float, text: str) -> None:
        if strength > 0:
            self.transactions.setdefault(int(row), []).append(Evidence(indicator, min(1.0, strength), text))

    def on_account(self, account: str, indicator: str, strength: float, text: str) -> None:
        if strength > 0:
            self.accounts.setdefault(account, []).append(Evidence(indicator, min(1.0, strength), text))

    def add_finding(self, *, kind: str, title: str, summary: str, accounts, rows, frame: pd.DataFrame,
                    amount: float, strength: float) -> None:
        order = sorted(rows)  # the frame is chronological, so this is time order
        times = frame["timestamp"]
        self._numbers[kind] = number = self._numbers.get(kind, 0) + 1
        self.findings.append(Finding(
            finding_id=f"{kind}-{number}", kind=kind, title=title, summary=summary,
            accounts=tuple(dict.fromkeys(accounts)), transaction_ids=tuple(frame["transaction_id"].loc[order]),
            amount=float(amount), strength=float(strength),
            start=times.at[order[0]], end=times.at[order[-1]],
        ))
