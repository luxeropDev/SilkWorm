"""Paths between bank accounts and wallets, and hypotheses that are kept apart from them.

A bank account and a wallet are connected only when the file states it. Amounts
in different assets are never compared: conservation is checked inside one asset,
and a hypothesis needs an exchange rate typed in by the analyst.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

BANK, CRYPTO = "bank", "crypto"
WINDOW = pd.Timedelta(hours=48)
KEEP = (0.80, 1.02)  # the same bounds as for bank transfers
MAX_HOPS, MAX_PATHS, MAX_HYPOTHESES = 6, 300, 100


@dataclass(frozen=True)
class Step:
    domain: str
    transaction_id: str
    sender: str
    receiver: str
    amount: float
    unit: str
    timestamp: pd.Timestamp


@dataclass(frozen=True)
class CrossPath:
    steps: tuple[Step, ...]
    entry_account: str
    exit_account: str | None
    other_entries: int  # other bank transfers that could have funded the wallet

    @property
    def title(self) -> str:
        end = self.exit_account or self.steps[-1].receiver
        return f"{self.entry_account} → {end}"

    @property
    def hours(self) -> float:
        return (self.steps[-1].timestamp - self.steps[0].timestamp).total_seconds() / 3600


def _bank(row) -> Step:
    return Step(BANK, row.transaction_id, row.sender_account, row.receiver_account, float(row.amount), "₸", row.timestamp)


def _crypto(row) -> Step:
    return Step(CRYPTO, row.transaction_id, row.sender_wallet, row.receiver_wallet, float(row.amount), row.asset, row.timestamp)


def find_cross_paths(bank: pd.DataFrame, crypto: pd.DataFrame, owners: pd.DataFrame) -> list[CrossPath]:
    """Bank transfer in -> wallet of that account -> other wallets -> possibly a bank account again."""
    account_of = {row.wallet: row.account for row in owners.itertuples()}  # a shared wallet keeps its last owner in name order
    sent: dict[str, list[Step]] = {}
    for row in crypto.itertuples():
        sent.setdefault(row.sender_wallet, []).append(_crypto(row))
    involved = set(owners["account"])
    incoming: dict[str, list[Step]] = {}
    outgoing: dict[str, list[Step]] = {}
    for row in bank[bank["receiver_account"].isin(involved)].itertuples():
        incoming.setdefault(row.receiver_account, []).append(_bank(row))
    for row in bank[bank["sender_account"].isin(involved)].itertuples():
        outgoing.setdefault(row.sender_account, []).append(_bank(row))

    found: list[CrossPath] = []
    for wallet in sorted(set(account_of) & set(sent)):
        account = account_of[wallet]
        for first in sent[wallet]:
            before = [step for step in incoming.get(account, []) if pd.Timedelta(0) < first.timestamp - step.timestamp <= WINDOW]
            if not before:
                continue
            entry = max(before, key=lambda step: (step.amount, step.transaction_id))
            stack: list[tuple[Step, ...]] = [(first,)]
            while stack and len(found) < MAX_PATHS:
                path = stack.pop()
                last = path[-1]
                owner = account_of.get(last.receiver)
                if owner is not None and owner != account:
                    after = [step for step in outgoing.get(owner, []) if pd.Timedelta(0) < step.timestamp - last.timestamp <= WINDOW]
                    tail = (max(after, key=lambda step: (step.amount, step.transaction_id)),) if after else ()
                    found.append(CrossPath((entry, *path, *tail), account, owner, len(before) - 1))
                    continue
                visited = {step.sender for step in path} | {last.receiver}
                onward = [step for step in sent.get(last.receiver, [])
                          if pd.Timedelta(0) < step.timestamp - last.timestamp <= WINDOW and step.unit == last.unit
                          and step.receiver not in visited and KEEP[0] <= step.amount / last.amount <= KEEP[1]]
                if onward and len(path) < MAX_HOPS:
                    stack += [(*path, step) for step in reversed(onward)]
                elif len(path) >= 2:
                    found.append(CrossPath((entry, *path), account, None, len(before) - 1))
    return sorted(found, key=lambda path: (path.exit_account is None, -len(path.steps), path.steps[0].timestamp, path.steps[1].transaction_id))


def find_hypotheses(bank: pd.DataFrame, crypto: pd.DataFrame, owners: pd.DataFrame, rates: dict[str, float],
                    hours: float = 6, tolerance: float = 0.03) -> pd.DataFrame:
    """Coincidences of amount and time. They never become edges between an account and a wallet."""
    known = set(owners["wallet"])
    rows = []
    moments, amounts = bank["timestamp"], bank["amount"].astype(float)
    for item in crypto.itertuples():
        rate = rates.get(item.asset, 0)
        if rate <= 0 or item.sender_wallet in known:
            continue
        value = item.amount * rate
        near = bank[(moments < item.timestamp) & (moments >= item.timestamp - pd.Timedelta(hours=hours))
                    & ((amounts - value).abs() <= tolerance * value)]
        for match in near.itertuples():
            rows.append({"bank_transaction": match.transaction_id, "account": match.receiver_account,
                         "crypto_transaction": item.transaction_id, "wallet": item.sender_wallet, "bank_amount": float(match.amount),
                         "crypto_value": value, "difference": float(match.amount) / value - 1,
                         "hours": (item.timestamp - match.timestamp).total_seconds() / 3600})
    columns = ["bank_transaction", "account", "crypto_transaction", "wallet", "bank_amount", "crypto_value", "difference", "hours"]
    table = pd.DataFrame(rows, columns=columns)
    return table.sort_values(["difference", "hours"], key=lambda column: column.abs(), kind="stable").head(MAX_HYPOTHESES).reset_index(drop=True)
