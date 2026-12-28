"""Links between an incoming transfer and the outgoing transfer(s) that carry it on.

This is the single model of "the same money moving on". Pass-through, chain and
circular-flow detection all read these links, so they can never disagree.
Three shapes are recognised at an account:

* direct - one transfer in, one similar transfer out;
* split  - one transfer in, several transfers out that add up to it;
* gather - several transfers in, one transfer out that adds up to them.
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
    best: dict[tuple[int, int], FlowLink] = {}

    def propose(sources, targets, account: str, shape: str, gap_hours: float) -> None:
        received, sent = float(amounts[sources].sum()), float(amounts[targets].sum())
        ratio = sent / received
        if not config.flow_min_ratio <= ratio <= config.flow_max_ratio:
            return
        strength = context.materiality(received) * _speed(gap_hours, config)
        if strength < config.flow_min_strength:
            return
        for source in sources:
            for target in targets:
                key = (int(rows[source]), int(rows[target]))
                if key not in best or best[key].strength < strength:
                    best[key] = FlowLink(*key, account, shape, ratio, gap_hours, received, strength)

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
    return [best[key] for key in sorted(best)]
