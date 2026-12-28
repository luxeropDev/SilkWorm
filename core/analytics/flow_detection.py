"""Turns fund-flow links and paths into pass-through, chain and circular-flow evidence."""

from __future__ import annotations

import pandas as pd

from config.settings import ScoringConfig
from core.analytics.evidence import CHAIN, CIRCULAR, PASS_THROUGH, EvidenceBook
from core.analytics.preprocessing import format_amount, format_gap, hours_between, ramp
from core.network.chain_detection import FlowPath
from core.network.flow_links import FlowLink

# The incoming leg is slightly weaker evidence: its sender does not control what happens next.
_INCOMING_LEG = 0.9
# The first account of a chain may be a victim; the last may be a bona fide recipient.
_ORIGIN_ROLE, _END_ROLE = 0.5, 0.8


def report_pass_through(frame: pd.DataFrame, links: list[FlowLink], book: EvidenceBook) -> None:
    strongest_in: dict[int, FlowLink] = {}
    strongest_out: dict[int, FlowLink] = {}
    strongest_at: dict[str, FlowLink] = {}
    for link in links:
        for index, key in ((strongest_in, link.source), (strongest_out, link.target), (strongest_at, link.account)):
            if key not in index or index[key].strength < link.strength:
                index[key] = link
    how = {"direct": "in one transfer", "split": "split into several transfers", "gather": "after pooling several deposits"}
    for row, link in strongest_in.items():
        book.on_transaction(row, PASS_THROUGH, _INCOMING_LEG * link.strength,
                            f"{link.account} sent {link.ratio:.0%} of the money on {how[link.shape]}, "
                            f"{format_gap(link.gap_hours)} later.")
    for row, link in strongest_out.items():
        origin = "pooled deposits" if link.shape == "gather" else "a receipt"
        book.on_transaction(row, PASS_THROUGH, link.strength,
                            f"{link.account} forwarded {link.ratio:.0%} of {origin} of {format_amount(link.amount)} "
                            f"{format_gap(link.gap_hours)} after it arrived.")
    for account, link in strongest_at.items():
        book.on_account(account, PASS_THROUGH, link.strength,
                        f"Forwarded {link.ratio:.0%} of {format_amount(link.amount)} within "
                        f"{format_gap(link.gap_hours)}, {how[link.shape]}.")


def report_paths(frame: pd.DataFrame, paths: list[FlowPath], config: ScoringConfig, book: EvidenceBook) -> None:
    in_cycles = {row for path in paths if path.is_cycle for row in path.rows}
    for path in paths:
        part = frame.loc[list(path.rows)]
        first, last = float(part["amount"].iloc[0]), float(part["amount"].iloc[-1])
        span = format_gap(hours_between(part["timestamp"].iloc[0], part["timestamp"].iloc[-1]))
        route = " → ".join(path.accounts)
        if path.is_cycle:
            _report_cycle(frame, path, first, last, span, route, book)
        elif not set(path.rows) <= in_cycles:
            _report_chain(frame, path, config, first, last, span, route, book)


def _report_cycle(frame, path: FlowPath, first, last, span, route, book: EvidenceBook) -> None:
    home = path.accounts[0]
    text = (f"Part of a circular path: {last / first:.0%} of {format_amount(first)} returned to {home} "
            f"through {len(path.intermediaries)} intermediaries in {span}.")
    for row in path.rows:
        book.on_transaction(row, CIRCULAR, path.strength, text)
    for account in path.accounts[:-1]:
        book.on_account(account, CIRCULAR, path.strength, f"Takes part in a circular flow: {route} ({span}).")
    book.add_finding(kind=CIRCULAR, title=f"Money returns to {home}",
                     summary=f"{route}. {last / first:.0%} of the sum came back in {span}.",
                     accounts=path.accounts, rows=path.rows, frame=frame, amount=first, strength=path.strength)


def _report_chain(frame, path: FlowPath, config, first, last, span, route, book: EvidenceBook) -> None:
    length = len(path.rows)
    strength = path.strength * (0.85 + 0.15 * ramp(length, config.chain_min_transfers, config.chain_min_transfers + 2))
    at_atm = frame.at[path.rows[-1], "channel"] == "atm"
    for step, row in enumerate(path.rows, start=1):
        text = f"Step {step} of {length} in a chain through {len(path.intermediaries)} intermediaries, completed in {span}."
        if at_atm:
            text += " The last transfer went through an ATM."
        book.on_transaction(row, CHAIN, strength, text)
    roles = [("origin", _ORIGIN_ROLE), *[("intermediary", 1.0)] * len(path.intermediaries), ("final recipient", _END_ROLE)]
    for account, (role, factor) in zip(path.accounts, roles, strict=True):
        book.on_account(account, CHAIN, factor * strength, f"Is the {role} in a chain of {length} transfers: {route}.")
    amounts = frame.loc[list(path.rows), "amount"].to_numpy(dtype=float)
    split = bool((amounts[1:] < config.flow_min_ratio * amounts[:-1]).any())
    movement = f"{format_amount(first)} went in, {format_amount(last)} came out"
    if split:
        movement = f"{format_amount(first)} went in and was split; this branch carried {format_amount(last)}"
    book.add_finding(kind=CHAIN, title=f"{path.accounts[0]} to {path.accounts[-1]} via {len(path.intermediaries)} intermediaries",
                     summary=f"{route}. {movement}, in {span}" + (", ending at an ATM." if at_atm else "."),
                     accounts=path.accounts, rows=path.rows, frame=frame, amount=first, strength=strength)
