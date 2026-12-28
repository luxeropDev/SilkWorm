"""Turns fund-flow links and paths into pass-through, chain and circular-flow evidence."""

from __future__ import annotations

import pandas as pd

from config.settings import ScoringConfig
from core.analytics.evidence import CHAIN, CIRCULAR, PASS_THROUGH, EvidenceBook
from core.analytics.preprocessing import format_amount, format_gap, hours_between, ramp
from core.network.chain_detection import FlowPath
from core.network.flow_links import FlowLink
from core.text import counted, percent, transfers

# The incoming leg is slightly weaker evidence: its sender does not control what happens next.
_INCOMING_LEG = 0.9
# The first account of a chain may be a victim; the last may be a bona fide recipient.
_ORIGIN_ROLE, _END_ROLE = 0.5, 0.8


def _through(count: int) -> str:
    return f"через {counted(count, 'посредника', 'посредников', 'посредников')}"


def report_pass_through(frame: pd.DataFrame, links: list[FlowLink], book: EvidenceBook) -> None:
    strongest_in: dict[int, FlowLink] = {}
    strongest_out: dict[int, FlowLink] = {}
    strongest_at: dict[str, FlowLink] = {}
    for link in links:
        for index, key in ((strongest_in, link.source), (strongest_out, link.target), (strongest_at, link.account)):
            if key not in index or index[key].strength < link.strength:
                index[key] = link
    how = {"direct": "одним переводом", "split": "несколькими частями", "gather": "после сбора нескольких поступлений"}
    for row, link in strongest_in.items():
        book.on_transaction(row, PASS_THROUGH, _INCOMING_LEG * link.strength,
                            f"{link.account} отправил дальше {percent(link.ratio)} этих денег {how[link.shape]}, "
                            f"через {format_gap(link.gap_hours)}.")
    for row, link in strongest_out.items():
        origin = "собранных поступлений" if link.shape == "gather" else "поступления"
        book.on_transaction(row, PASS_THROUGH, link.strength,
                            f"{link.account} отправил дальше {percent(link.ratio)} {origin} на {format_amount(link.amount)} "
                            f"через {format_gap(link.gap_hours)} после получения.")
    for account, link in strongest_at.items():
        book.on_account(account, PASS_THROUGH, link.strength,
                        f"Отправлено дальше {percent(link.ratio)} от {format_amount(link.amount)} "
                        f"через {format_gap(link.gap_hours)}, {how[link.shape]}.")


def report_paths(frame: pd.DataFrame, paths: list[FlowPath], config: ScoringConfig, book: EvidenceBook) -> None:
    in_cycles = {row for path in paths if path.is_cycle for row in path.rows}
    amount, times = frame["amount"], frame["timestamp"]
    for path in paths:
        start, end = path.rows[0], path.rows[-1]
        first, last = float(amount.at[start]), float(amount.at[end])
        span = format_gap(hours_between(times.at[start], times.at[end]))
        route = " → ".join(path.accounts)
        if path.is_cycle:
            _report_cycle(frame, path, first, last, span, route, book)
        elif not set(path.rows) <= in_cycles:
            _report_chain(frame, path, config, first, last, span, route, book)


def _report_cycle(frame, path: FlowPath, first, last, span, route, book: EvidenceBook) -> None:
    home = path.accounts[0]
    text = (f"Часть циклического движения: {percent(last / first)} от {format_amount(first)} вернулись на {home} "
            f"{_through(len(path.intermediaries))} за {span}.")
    for row in path.rows:
        book.on_transaction(row, CIRCULAR, path.strength, text)
    for account in path.accounts[:-1]:
        book.on_account(account, CIRCULAR, path.strength, f"Участвует в циклическом движении средств: {route} ({span}).")
    book.add_finding(kind=CIRCULAR, title=f"Деньги вернулись на счёт {home}",
                     summary=f"{route}. {percent(last / first)} суммы вернулись за {span}.",
                     accounts=path.accounts, rows=path.rows, frame=frame, amount=first, strength=path.strength)


def _report_chain(frame, path: FlowPath, config, first, last, span, route, book: EvidenceBook) -> None:
    length = len(path.rows)
    strength = path.strength * (0.85 + 0.15 * ramp(length, config.chain_min_transfers, config.chain_min_transfers + 2))
    at_atm = frame.at[path.rows[-1], "channel"] == "atm"
    for step, row in enumerate(path.rows, start=1):
        text = f"Шаг {step} из {length} в цепочке {_through(len(path.intermediaries))}, пройденной за {span}."
        if at_atm:
            text += " Последняя операция прошла через банкомат."
        book.on_transaction(row, CHAIN, strength, text)
    roles = [("источник", _ORIGIN_ROLE), *[("посредник", 1.0)] * len(path.intermediaries), ("конечный получатель", _END_ROLE)]
    for account, (role, factor) in zip(path.accounts, roles, strict=True):
        book.on_account(account, CHAIN, factor * strength, f"Роль в цепочке ({transfers(length)}) — {role}: {route}.")
    amounts = frame["amount"].loc[list(path.rows)].to_numpy(dtype=float)
    split = bool((amounts[1:] < config.flow_min_ratio * amounts[:-1]).any())
    movement = f"Вошло {format_amount(first)}, вышло {format_amount(last)}"
    if split:
        movement = f"Вошло {format_amount(first)}, затем сумма разделена; по этой ветви прошло {format_amount(last)}"
    book.add_finding(kind=CHAIN, title=f"{path.accounts[0]} → {path.accounts[-1]} {_through(len(path.intermediaries))}",
                     summary=f"{route}. {movement}, за {span}" + (", в конце — банкомат." if at_atm else "."),
                     accounts=path.accounts, rows=path.rows, frame=frame, amount=first, strength=strength)
