"""Second CSV: educational cryptocurrency transfers. The blockchain is never contacted."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from core.ingestion.loader import DataFileError, load_csv
from core.ingestion.validator import Dataset, bad_identifier, parse_timestamps

COLUMNS = ("transaction_id", "timestamp", "sender_wallet", "receiver_wallet", "amount", "asset")
# The bank account that belongs to a wallet, if the author of the file states it.
OWNER_COLUMNS = ("sender_account", "receiver_account")


@dataclass
class CryptoData(Dataset):
    owners: pd.DataFrame = field(default_factory=pd.DataFrame)  # account, wallet, stated_in


def ingest_crypto(content: bytes, bank_accounts: set[str]) -> CryptoData:
    raw = load_csv(content, COLUMNS, OWNER_COLUMNS)
    source = raw.frame.reset_index(drop=True)
    names = [*COLUMNS, *OWNER_COLUMNS]
    text = source[names].apply(lambda column: column.astype(str).str.strip())
    timestamp = parse_timestamps(text["timestamp"])
    amount = pd.to_numeric(text["amount"], errors="coerce").astype(float)
    amount = amount.where(np.isfinite(amount))
    checks = {
        "нет transaction_id": text["transaction_id"] == "",
        "нет кошелька": (text["sender_wallet"] == "") | (text["receiver_wallet"] == ""),
        "отправитель и получатель совпадают": (text["sender_wallet"] == text["receiver_wallet"]) & (text["sender_wallet"] != ""),
        "недопустимый идентификатор": np.logical_or.reduce([bad_identifier(text[name]) for name in names if name not in ("timestamp", "amount")]),
        "неверная дата или время": timestamp.isna(),
        "сумма не является числом": amount.isna(),
        "сумма не больше нуля": amount <= 0,
        "не указан актив": text["asset"] == "",
    }
    bad = np.logical_or.reduce([np.asarray(mask, dtype=bool) for mask in checks.values()])
    usable = text["transaction_id"].where(~bad)
    checks["повтор transaction_id"] = usable.notna() & usable.duplicated()
    bad = bad | checks["повтор transaction_id"].to_numpy(dtype=bool)

    valid = text.assign(timestamp=timestamp, amount=amount, asset=text["asset"].str.upper())[~bad]
    valid = valid.sort_values(["timestamp", "transaction_id"], kind="stable").reset_index(drop=True)
    invalid = source[bad].copy()
    invalid["problem"] = ["; ".join(name for name, mask in checks.items() if np.asarray(mask)[row]) for row in np.flatnonzero(bad)]
    if raw.malformed:
        broken = pd.DataFrame([{**dict.fromkeys(names, ""), "transaction_id": line[:120], "source_line": number,
                                "problem": "неверное число полей"} for number, line in raw.malformed])
        invalid = pd.concat([invalid, broken], ignore_index=True)
    invalid = invalid[["source_line", "problem", *names]].sort_values("source_line").reset_index(drop=True)
    if valid.empty:
        raise DataFileError(f"Корректных крипто-переводов не найдено. Отклонено строк: {len(invalid)}.")

    stated = pd.concat([
        valid[["sender_account", "sender_wallet", "transaction_id"]].set_axis(["account", "wallet", "stated_in"], axis=1),
        valid[["receiver_account", "receiver_wallet", "transaction_id"]].set_axis(["account", "wallet", "stated_in"], axis=1)])
    owners = (stated[stated["account"] != ""].groupby(["account", "wallet"], sort=True)["stated_in"]
              .agg(lambda ids: ", ".join(sorted(set(ids)))).reset_index())
    warnings = list(raw.notes)
    unknown = sorted(set(owners["account"]) - bank_accounts)
    if unknown:
        warnings.append(f"Счетов из файла нет в банковском наборе: {', '.join(unknown[:5])}. Их связи с кошельками не используются.")
    owners = owners[owners["account"].isin(bank_accounts)].reset_index(drop=True)
    shared = owners.loc[owners["wallet"].duplicated(keep=False), "wallet"].unique()
    if len(shared):
        warnings.append(f"Кошелёк указан сразу у нескольких счетов: {', '.join(shared[:5])}. Проверьте источник сведений.")
    if owners.empty:
        warnings.append("В файле не указано, каким счетам принадлежат кошельки, поэтому подтверждённых связей с банком нет.")
    return CryptoData(valid, invalid, warnings, owners)
