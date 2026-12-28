"""Russian number, date and plural formatting shared by the core and the interface."""

from __future__ import annotations

import pandas as pd

_SPACE = "\u00a0"  # keeps "683 000 ₸" on one line
_MONTHS = ("янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек")


def number(value: float, digits: int = 0) -> str:
    """1234.5 -> '1 234,5' (with non-breaking spaces)."""
    return f"{value:,.{digits}f}".replace(",", _SPACE).replace(".", ",")


def percent(share: float) -> str:
    return f"{number(100 * share)}{_SPACE}%"


def plural(count: int, one: str, few: str, many: str) -> str:
    """The noun form that agrees with the number: 1 счёт, 2 счёта, 5 счетов."""
    last, teens = count % 10, count % 100
    if last == 1 and teens != 11:
        return one
    return few if 2 <= last <= 4 and not 12 <= teens <= 14 else many


def counted(count: int, one: str, few: str, many: str) -> str:
    return f"{number(count)}{_SPACE}{plural(count, one, few, many)}"


def transactions(count: int) -> str:
    return counted(count, "транзакция", "транзакции", "транзакций")


def transfers(count: int) -> str:
    return counted(count, "перевод", "перевода", "переводов")


def day(moment: pd.Timestamp, year: bool = False) -> str:
    text = f"{moment.day}{_SPACE}{_MONTHS[moment.month - 1]}"
    return f"{text}{_SPACE}{moment.year}" if year else text


def day_time(moment: pd.Timestamp) -> str:
    return f"{day(moment)}, {moment:%H:%M}"
