"""Where the money received by one account may have gone, with explicit uncertainty.

Money in an account is fungible, so transaction data cannot prove which incoming
transfer paid for which outgoing one. The model is therefore stated openly:

1. transfers matched by amount and time (``flow_links``) take their share first;
2. what remains is spread over the incoming transfers that still have a balance,
   in proportion to that balance;
3. an outgoing transfer can only use money that arrived earlier and within the
   window; nothing is spent twice, and a shortfall is reported as unexplained.

For every pair the possible range is given as well. A wide range means that the
source is ambiguous.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from config.settings import ScoringConfig
from core.network.flow_links import FlowLink

MATCH, POOL = "match", "pool"


@dataclass(frozen=True)
class Allocation:
    source: int  # row of the incoming transfer
    target: int  # row of the outgoing transfer
    amount: float  # assigned by the model
    low: float  # smallest and largest plausible amount given the balances,
    high: float  # if received money is spent before the account's own
    basis: str  # match | pool


@dataclass(frozen=True)
class AccountFlow:
    account: str
    allocations: tuple[Allocation, ...]
    received: float
    sent: float
    unspent: dict[int, float]  # incoming row -> money not assigned to any outgoing transfer
    unexplained: dict[int, float]  # outgoing row -> money not covered by known incoming transfers

    @property
    def explained(self) -> float:
        return sum(item.amount for item in self.allocations)

    @property
    def ambiguous(self) -> bool:
        return any(item.high - item.low > 0.01 * max(1.0, item.amount) for item in self.allocations)


def allocate_account(frame: pd.DataFrame, account: str, links: list[FlowLink], config: ScoringConfig) -> AccountFlow:
    """`frame` is chronological with a 0..n-1 index, the same that produced `links`."""
    moves = frame[frame["sender_account"] != frame["receiver_account"]]
    incoming = moves[moves["receiver_account"] == account]
    outgoing = moves[moves["sender_account"] == account]
    came, went = incoming["amount"].astype(float).to_dict(), outgoing["amount"].astype(float).to_dict()
    left_in, left_out = dict(came), dict(went)
    times = frame["timestamp"]
    window = pd.Timedelta(hours=max(config.flow_window_hours, config.gather_window_hours))
    assigned: dict[tuple[int, int, str], float] = {}

    for link in links:
        if link.account == account:
            assigned[link.source, link.target, MATCH] = link.allocated
            left_in[link.source] -= link.allocated
            left_out[link.target] -= link.allocated

    eligible: dict[int, list[int]] = {}
    for target in went:
        moment = times.at[target]
        # Strictly earlier: the order of transfers with equal timestamps is unknown.
        eligible[target] = [row for row in came if moment - window <= times.at[row] < moment]
        pool = sum(max(0.0, left_in[row]) for row in eligible[target])
        used = min(pool, max(0.0, left_out[target]))
        if used <= 0.005:
            continue
        for row in eligible[target]:
            part = used * max(0.0, left_in[row]) / pool
            if part > 0.005:
                assigned[row, target, POOL] = part
                left_in[row] -= part
                left_out[target] -= part

    demand, supply = sum(went[row] for row in went if eligible[row]), sum(came.values())
    shortage = max(0.0, demand - supply)  # outgoing transfers that compete for the same money
    allocations = []
    for (source, target, basis), amount in sorted(assigned.items(), key=lambda item: (item[0][1], item[0][0], item[0][2])):
        total = sum(came[row] for row in eligible[target])
        high = min(went[target], came[source])
        low = max(0.0, min(went[target], total) - (total - came[source]) - shortage)
        allocations.append(Allocation(source, target, float(amount), float(min(low, amount)), float(high), basis))

    def rest(values: dict[int, float]) -> dict[int, float]:
        return {row: value for row, value in values.items() if value > 0.01}

    return AccountFlow(account, tuple(allocations), sum(came.values()), sum(went.values()), rest(left_in), rest(left_out))
