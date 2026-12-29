"""Links between an incoming transfer and the outgoing transfer(s) that carry it on.

This is the single model of "the same money moving on". Pass-through, chain and
circular-flow detection all read these links, so they can never disagree.
Three shapes are recognised at an account:

* direct - one transfer in, one similar transfer out;
* split  - one transfer in, several transfers out that add up to it;
* gather - several transfers in, one transfer out that adds up to them.

A link is a hypothesis about where money went, not proof. Hypotheses compete for
the same money: the best match is accepted first and uses up the balance of its
transfers, so no incoming sum is ever spent twice. When a transfer also fitted
other counterparts, the link records how many, and the interface says so.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from config.settings import ScoringConfig
from core.analytics.preprocessing import DatasetContext, ramp


@dataclass(frozen=True)
class FlowLink:
    source: int  # row of an incoming transfer
    target: int  # row of an outgoing transfer
    account: str  # the account in the middle
    shape: str  # direct | split | gather
    ratio: float  # share of the received money that was sent on
    gap_hours: float
    amount: float  # money received (total for gather)
    strength: float
    allocated: float = 0.0  # part of the source assigned to this target
    alternatives: int = 0  # other matches that fitted the same money equally by the rules


@dataclass(frozen=True)
class _Proposal:
    sources: tuple[int, ...]
    targets: tuple[int, ...]
    account: str
    shape: str
    ratio: float
    gap_hours: float
    received: float
    strength: float


def _speed(gap_hours: float, config: ScoringConfig) -> float:
    """1 within the fast window, falling linearly to 0.3 at the end of the flow window."""
    return 1.0 - 0.7 * ramp(gap_hours, config.flow_fast_hours, config.flow_window_hours)


def find_flow_links(frame: pd.DataFrame, context: DatasetContext, config: ScoringConfig) -> list[FlowLink]:
    moves = frame[frame["sender_account"] != frame["receiver_account"]]
    incoming = moves.groupby("receiver_account", sort=True).indices
    outgoing = moves.groupby("sender_account", sort=True).indices
    rows = moves.index.to_numpy()
    seconds = (moves["timestamp"] - frame["timestamp"].min()).dt.total_seconds().to_numpy()
    amounts = moves["amount"].to_numpy(dtype=float)
    proposals: list[_Proposal] = []

    def propose(sources, targets, account: str, shape: str, gap_hours: float) -> None:
        received, sent = float(amounts[sources].sum()), float(amounts[targets].sum())
        ratio = sent / received
        if not config.flow_min_ratio <= ratio <= config.flow_max_ratio:
            return
        strength = context.materiality(received) * _speed(gap_hours, config)
        if strength < config.flow_min_strength:
            return
        proposals.append(_Proposal(tuple(map(int, sources)), tuple(map(int, targets)), account, shape,
                                   ratio, gap_hours, received, strength))

    for account in sorted(incoming.keys() & outgoing.keys()):
        ins, outs = incoming[account], outgoing[account]
        in_time, out_time = seconds[ins], seconds[outs]
        for position, source in enumerate(ins):
            start = in_time[position]
            low = np.searchsorted(out_time, start, side="right")
            high = np.searchsorted(out_time, start + config.flow_window_hours * 3600, side="right")
            for target in outs[low:high]:
                propose([source], [target], account, "direct", (seconds[target] - start) / 3600)
            split_end = np.searchsorted(out_time, start + config.split_window_hours * 3600, side="right")
            parts = [t for t in outs[low:split_end] if amounts[t] >= 0.05 * amounts[source]]
            if len(parts) >= 2:
                propose([source], parts, account, "split", (seconds[parts[-1]] - start) / 3600)
        for target in outs:
            end = seconds[target]
            low = np.searchsorted(in_time, end - config.gather_window_hours * 3600, side="left")
            high = np.searchsorted(in_time, end, side="left")
            sources = ins[low:high]
            if len(sources) >= config.gather_min_inflows:
                gap = (end - in_time[high - 1]) / 3600
                if gap <= config.flow_window_hours:
                    propose(list(sources), [target], account, "gather", gap)
    return _assign(proposals, amounts, rows, config)


def _assign(proposals: list[_Proposal], amounts: np.ndarray, rows: np.ndarray, config: ScoringConfig) -> list[FlowLink]:
    """Accept proposals from the best match down while the money they need is still unassigned."""
    left_in, left_out = dict(enumerate(amounts)), dict(enumerate(amounts))
    by_source: dict[int, list[int]] = {}
    by_target: dict[int, list[int]] = {}
    for number, item in enumerate(proposals):
        for source in item.sources:
            by_source.setdefault(source, []).append(number)
        for target in item.targets:
            by_target.setdefault(target, []).append(number)

    links: list[FlowLink] = []
    ranked = sorted(range(len(proposals)), key=lambda n: (
        -round(proposals[n].strength, 9), abs(1 - proposals[n].ratio), proposals[n].gap_hours,
        proposals[n].sources, proposals[n].targets))
    accepted: set[int] = set()
    taken: dict[int, tuple[dict, dict]] = {}
    for number in ranked:
        item = proposals[number]
        inflow, outflow = sum(left_in[s] for s in item.sources), sum(left_out[t] for t in item.targets)
        total = min(inflow, outflow)
        if total < config.flow_min_ratio * item.received - 1e-6:
            continue
        accepted.add(number)
        # Proportional shares: with several transfers on one side, nothing tells which tenge went where.
        share_in = {s: total * left_in[s] / inflow for s in item.sources}
        share_out = {t: total * left_out[t] / outflow for t in item.targets}
        for source, value in share_in.items():
            left_in[source] -= value
        for target, value in share_out.items():
            left_out[target] -= value
        taken[number] = share_in, share_out

    for number in accepted:
        item, (share_in, share_out) = proposals[number], taken[number]
        total = sum(share_in.values())
        rivals = {n for s in item.sources for n in by_source[s]} | {n for t in item.targets for n in by_target[t]}
        # A smaller reading of the same transfers is not an alternative destination.
        own = set(item.sources) | set(item.targets)
        rivals = [n for n in rivals - accepted if not own >= {*proposals[n].sources, *proposals[n].targets}]
        for source in item.sources:
            for target in item.targets:
                value = share_in[source] * share_out[target] / total
                if value > 0:
                    links.append(FlowLink(int(rows[source]), int(rows[target]), item.account, item.shape, item.ratio,
                                          item.gap_hours, item.received, item.strength, value, len(rivals)))
    return sorted(links, key=lambda link: (link.source, link.target))
