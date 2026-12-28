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
from core.text import counted, number, percent, plural, transfers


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
            basis = ("обычных операций этого счёта" if weight >= 0.5
                     else "типичного уровня по набору (у счёта мало истории)")
            text = f"Сумма {format_amount(amount)} примерно в {number(times)} {plural(round(times), 'раз', 'раза', 'раз')} больше {basis}."
            book.on_transaction(position, AMOUNT, strength, text)
            strongest = max(strongest, (strength, text))
        book.on_account(account, AMOUNT, *strongest)


def detect_timing(frame: pd.DataFrame, context: DatasetContext, config: ScoringConfig, book: EvidenceBook) -> None:
    """Night transfers and rapid outgoing sequences."""
    night = np.asarray(is_night(frame["timestamp"].dt.hour.to_numpy(), config))
    window = f"{config.night_start_hour:02d}:00–{config.night_end_hour:02d}:00"
    for position in np.flatnonzero(night):
        clock = frame["timestamp"].iat[position].strftime("%H:%M")
        book.on_transaction(position, NIGHT, 1.0, f"Операция в {clock} попадает в ночной интервал ({window}).")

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
            series = f"{transfers(len(part))} на {counted(receivers, 'счёт', 'счёта', 'счетов')} за {span}"
            series += " ночью" if at_night else ""
            text = f"Входит в серию: {series}."
            if payout:
                text += " Похоже на плановую массовую выплату, поэтому вес снижен."
            for row in part.index:
                book.on_transaction(row, BURST, strength, text)
            sent = f"Отправлена серия: {series}, всего {format_amount(total)}."
            book.on_account(account, BURST, strength, sent)
            if at_night:
                book.on_account(account, NIGHT, 1.0, f"Серия переводов сделана в ночной интервал ({window}).")
                if strength >= 0.5:
                    book.add_finding(
                        kind=BURST, title=f"Ночная серия переводов со счёта {account}",
                        summary=f"{series[0].upper()}{series[1:]}, начало в {part['timestamp'].iloc[0]:%H:%M}. "
                                "Так бывает при захвате доступа к счёту, поэтому владелец может быть пострадавшим.",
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
            origin = f"{number(senders)} {plural(senders, 'разного отправителя', 'разных отправителей', 'разных отправителей')}"
            text = f"{account} получил деньги от {origin} за {span} ({percent(share)} всех его отправителей)."
            if uniform:
                text += " Суммы почти одинаковы, как при обычном сборе средств, поэтому вес снижен."
            for row in part.index:
                book.on_transaction(row, FAN_IN, strength, text)
            book.on_account(account, FAN_IN, strength, text)
            if strength >= 0.5:
                book.add_finding(
                    kind=FAN_IN, title=f"{account} собирает деньги от {counted(senders, 'отправителя', 'отправителей', 'отправителей')}",
                    summary=f"{counted(len(part), 'поступление', 'поступления', 'поступлений')} на {format_amount(total)} за {span}. "
                            "Отправители могут быть пострадавшими, а не участниками.",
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
            series = f"{transfers(len(part))} чуть ниже {format_amount(level)} за {span}, всего {format_amount(total)}"
            for row in part.index:
                book.on_transaction(row, STRUCTURING, strength, f"Входит в серию: {series}.")
            book.on_account(account, STRUCTURING, strength, f"Отправлена серия: {series}.")
            for receiver, received in part.groupby("receiver_account", sort=True):
                if len(received) >= config.structuring_min_count:
                    book.on_account(receiver, STRUCTURING, 0.7 * strength,
                                    f"Получено со счёта {account}: {transfers(len(received))} чуть ниже {format_amount(level)}.")
            book.add_finding(
                kind=STRUCTURING, title=f"{account} делит сумму на части ниже {format_amount(level)}",
                summary=f"{transfers(len(part))} на {format_amount(total)} за {span}, каждый ниже уровня не более чем на "
                        f"{percent(config.structuring_margin)}. Возможно, так пытались избежать проверки.",
                accounts=[account, *part["receiver_account"]], rows=part.index, frame=frame,
                amount=total, strength=strength)
