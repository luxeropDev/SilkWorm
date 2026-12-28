"""Behavioural detectors: amount, timing, concentration and near-limit series.

Each detector takes the prepared table and reports measured evidence. None of
them assigns a score; weighting is the risk engine's job.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from config.settings import ScoringConfig
from core.analytics.evidence import AMOUNT, BURST, FAN_IN, NIGHT, STRUCTURING, EvidenceBook
from core.analytics.preprocessing import (
    DatasetContext, format_amount, format_gap, hours_between, ramp,
)


def is_night(hours, config: ScoringConfig):
    """Vectorised or scalar test; supports windows that cross midnight."""
    start, end = config.night_start_hour, config.night_end_hour
    if start <= end:
        return (hours >= start) & (hours < end)
    return (hours >= start) | (hours < end)


def _robust_scale(values: np.ndarray) -> float:
    return float(1.4826 * np.median(np.abs(values - np.median(values))))


def _windows(times: np.ndarray, hours: float, minimum: int) -> list[np.ndarray]:
    """Merge overlapping time windows holding at least `minimum` events into episodes."""
    ends = np.searchsorted(times, times + hours * 3600, side="right")
    episodes: list[list[int]] = []
    for start, end in enumerate(ends):
        if end - start < minimum:
            continue
        if episodes and start < episodes[-1][1]:
            episodes[-1][1] = max(episodes[-1][1], int(end))
        else:
            episodes.append([start, int(end)])
    return [np.arange(start, end) for start, end in episodes]


def _seconds(frame: pd.DataFrame) -> np.ndarray:
    return (frame["timestamp"] - frame["timestamp"].min()).dt.total_seconds().to_numpy()


def detect_amount(frame: pd.DataFrame, context: DatasetContext, config: ScoringConfig, book: EvidenceBook) -> None:
    """Robust z-score of log(amount) against the sender's other transfers.

    Short histories are shrunk towards the dataset, so a first-ever transfer is
    judged against the whole population instead of against nothing.
    """
    amounts = frame["amount"].to_numpy(dtype=float)
    logs = np.log(amounts)
    global_center, global_scale = float(np.median(logs)), _robust_scale(logs)
    prior = config.amount_prior_strength
    for account, positions in sorted(frame.groupby("sender_account").indices.items()):
        strongest = (0.0, "")
        for position in positions:
            others = logs[positions[positions != position]]
            weight = len(others) / (len(others) + prior)
            own_center = float(np.median(others)) if len(others) else global_center
            own_scale = _robust_scale(others) if len(others) else global_scale
            center = weight * own_center + (1 - weight) * global_center
            scale = max(config.amount_min_scale, weight * own_scale + (1 - weight) * global_scale)
            z = (logs[position] - center) / scale
            if z <= config.amount_z_start:
                continue
            amount = float(amounts[position])
            strength = ramp(z, config.amount_z_start, config.amount_z_full) * context.materiality(amount)
            if strength <= 0:
                continue
            times = float(np.exp(logs[position] - center))
            basis = "this account's usual activity" if weight >= 0.5 else "the typical level (little account history)"
            text = f"Amount {format_amount(amount)} is about {times:,.0f}x {basis}."
            book.on_transaction(position, AMOUNT, strength, text)
            strongest = max(strongest, (strength, text))
        book.on_account(account, AMOUNT, *strongest)


def detect_timing(frame: pd.DataFrame, context: DatasetContext, config: ScoringConfig, book: EvidenceBook) -> None:
    """Night transfers and rapid outgoing sequences."""
    night = np.asarray(is_night(frame["timestamp"].dt.hour.to_numpy(), config))
    window = f"{config.night_start_hour:02d}:00-{config.night_end_hour:02d}:00"
    for position in np.flatnonzero(night):
        clock = frame["timestamp"].iat[position].strftime("%H:%M")
        book.on_transaction(position, NIGHT, 1.0, f"Made at {clock}, inside the night window ({window}).")

    seconds = _seconds(frame)
    for account, rows in sorted(frame.groupby("sender_account").indices.items()):
        for members in _windows(seconds[rows], config.burst_window_minutes / 60, config.burst_min_count):
            part = frame.iloc[rows[members]]
            at_night = bool(night[part.index].mean() >= 0.5)
            receivers = part["receiver_account"].nunique()
            total = float(part["amount"].sum())
            payout = not at_night and receivers >= config.payout_min_receivers
            strength = ramp(len(part), config.burst_min_count - 1, config.burst_min_count + 2)
            strength *= context.materiality(total)
            strength *= 1.0 if at_night else config.daytime_burst_factor
            strength *= config.payout_factor if payout else 1.0
            span = format_gap(hours_between(part["timestamp"].iloc[0], part["timestamp"].iloc[-1]))
            text = f"One of {len(part)} outgoing transfers to {receivers} recipient{'s' if receivers > 1 else ''} within {span}"
            text += " at night." if at_night else "."
            if payout:
                text += " The shape resembles a scheduled mass payout, so its weight is reduced."
            for row in part.index:
                book.on_transaction(row, BURST, strength, text)
            sent = f"Sent {len(part)} transfers totalling {format_amount(total)} within {span}"
            sent += " at night." if at_night else "."
            book.on_account(account, BURST, strength, sent)
            if at_night:
                book.on_account(account, NIGHT, 1.0, f"A transfer sequence was made during the night window ({window}).")
                if strength >= 0.5:
                    book.add_finding(
                        kind=BURST, title=f"Night transfer series from {account}",
                        summary=f"{len(part)} transfers to {receivers} accounts within {span}, starting at "
                                f"{part['timestamp'].iloc[0]:%H:%M}. Consistent with account takeover; the account "
                                "holder may be the victim.",
                        accounts=[account, *part["receiver_account"]], rows=part.index, frame=frame,
                        amount=total, strength=strength)


def detect_fan_in(frame: pd.DataFrame, context: DatasetContext, config: ScoringConfig, book: EvidenceBook) -> None:
    """Many distinct senders in a short window, judged against the receiver's own pattern.

    A shop receives from many people all month; a collection account receives
    nearly everything at once. The share of the account's senders that appear in
    the episode separates the two.
    """
    seconds = _seconds(frame)
    by_receiver = frame.groupby("receiver_account")
    sender_counts = by_receiver["sender_account"].nunique().to_dict()
    for account, rows in sorted(by_receiver.indices.items()):
        all_senders = sender_counts[account]
        if all_senders < config.fan_in_min_senders:
            continue
        for members in _windows(seconds[rows], config.fan_in_window_hours, config.fan_in_min_senders):
            part = frame.iloc[rows[members]]
            senders = part["sender_account"].nunique()
            if senders < config.fan_in_min_senders:
                continue
            total = float(part["amount"].sum())
            share = senders / all_senders
            strength = ramp(senders, config.fan_in_min_senders - 2, config.fan_in_full_senders)
            strength *= ramp(share, config.fan_in_min_share, config.fan_in_full_share) * context.materiality(total)
            variation = float(part["amount"].std(ddof=0) / part["amount"].mean())
            uniform = variation < config.uniform_amount_cv
            strength *= config.uniform_amount_factor if uniform else 1.0
            if strength <= 0:
                continue
            span = format_gap(hours_between(part["timestamp"].iloc[0], part["timestamp"].iloc[-1]))
            text = (f"{account} received money from {senders} distinct senders within {span} "
                    f"({share:.0%} of all senders it ever had).")
            if uniform:
                text += " The amounts are almost identical, as in an ordinary group collection, so the weight is reduced."
            for row in part.index:
                book.on_transaction(row, FAN_IN, strength, text)
            book.on_account(account, FAN_IN, strength, text)
            if strength >= 0.5:
                book.add_finding(
                    kind=FAN_IN, title=f"{account} collects from {senders} senders",
                    summary=f"{len(part)} deposits totalling {format_amount(total)} within {span}. "
                            "The senders may be victims rather than participants.",
                    accounts=[account, *part["sender_account"]], rows=part.index, frame=frame,
                    amount=total, strength=strength)


def detect_structuring(frame: pd.DataFrame, config: ScoringConfig, book: EvidenceBook) -> None:
    """Repeated transfers from one sender, all just below the same round limit."""
    amount = frame["amount"].to_numpy(dtype=float)
    limit = np.zeros(len(frame))
    for level in config.structuring_levels:
        limit[(amount < level) & (amount >= level * (1 - config.structuring_margin))] = level
    near = frame.assign(limit=limit)[limit > 0]
    for (account, level), group in near.groupby(["sender_account", "limit"], sort=True):
        for members in _windows(_seconds(group), config.structuring_window_hours, config.structuring_min_count):
            part = group.iloc[members]
            total = float(part["amount"].sum())
            strength = ramp(len(part), config.structuring_min_count - 2, config.structuring_min_count + 1)
            span = format_gap(hours_between(part["timestamp"].iloc[0], part["timestamp"].iloc[-1]))
            text = (f"One of {len(part)} transfers sized just below {format_amount(level)} "
                    f"within {span}, {format_amount(total)} in total.")
            for row in part.index:
                book.on_transaction(row, STRUCTURING, strength, text)
            book.on_account(account, STRUCTURING, strength, "Sent " + text[len("One of "):])
            for receiver, received in part.groupby("receiver_account", sort=True):
                if len(received) >= config.structuring_min_count:
                    book.on_account(receiver, STRUCTURING, 0.7 * strength,
                                    f"Received {len(received)} transfers sized just below {format_amount(level)} from {account}.")
            book.add_finding(
                kind=STRUCTURING, title=f"{account} splits a sum below {format_amount(level)}",
                summary=f"{len(part)} transfers totalling {format_amount(total)} within {span}, each at most "
                        f"{config.structuring_margin:.0%} under the limit. It may be an attempt to stay under a check.",
                accounts=[account, *part["receiver_account"]], rows=part.index, frame=frame,
                amount=total, strength=strength)
