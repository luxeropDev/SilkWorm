"""Chronological chains and circular flows built from fund-flow links."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from config.settings import ScoringConfig
from core.network.flow_links import FlowLink


@dataclass(frozen=True)
class FlowPath:
    rows: tuple[int, ...]  # transfers, in chronological order
    accounts: tuple[str, ...]  # one longer than rows; first == last for a cycle
    strength: float
    ratios: tuple[float, ...] = ()  # share of the received money that each intermediary sent on

    @property
    def is_cycle(self) -> bool:
        return self.accounts[0] == self.accounts[-1]

    @property
    def intermediaries(self) -> tuple[str, ...]:
        return self.accounts[1:-1]


_MAX_PATHS = 5_000  # guards against combinatorial growth on dense data


def find_paths(frame: pd.DataFrame, links: list[FlowLink], config: ScoringConfig,
               notes: list[str] | None = None) -> list[FlowPath]:
    """Return maximal chains and all distinct cycles.

    Links always point forward in time, so the search space is acyclic even when
    the accounts repeat. A cycle is reported when money reaches an account that
    already appeared earlier in the same path.
    """
    following: dict[int, list[FlowLink]] = {}
    has_previous: set[int] = set()
    for link in links:
        # Gathered deposits are many parallel starts of one pot, not a chain of transfers.
        if link.shape != "gather":
            following.setdefault(link.source, []).append(link)
            has_previous.add(link.target)

    sender, receiver = frame["sender_account"].to_dict(), frame["receiver_account"].to_dict()
    chains: list[FlowPath] = []
    cycles: dict[tuple[int, ...], FlowPath] = {}
    visited = 0

    starts = [row for row in sorted(following) if row not in has_previous]
    stack = [((row,), (sender[row], receiver[row]), (), ()) for row in reversed(starts)]
    while stack and visited < _MAX_PATHS:
        visited += 1
        rows, accounts, strengths, ratios = stack.pop()
        extended = False
        if len(rows) < config.chain_max_transfers:
            for link in reversed(following.get(rows[-1], [])):
                target = receiver[link.target]
                new_rows, new_strengths = (*rows, link.target), (*strengths, link.strength)
                new_ratios = (*ratios, link.ratio)
                if target in accounts:
                    first = accounts.index(target)
                    loop = new_rows[first:]
                    if len(loop) >= 3:  # A->B->A is an ordinary refund, not a circular scheme
                        cycles[loop] = FlowPath(
                            loop, (*accounts[first:], target), float(np.mean(new_strengths[first:])),
                            new_ratios[first:])
                        extended = True
                    continue
                stack.append((new_rows, (*accounts, target), new_strengths, new_ratios))
                extended = True
        if not extended and len(rows) >= config.chain_min_transfers:
            chains.append(FlowPath(rows, accounts, float(np.mean(strengths)), ratios))
    if stack and notes is not None:
        notes.append(f"Переводов, похожих на цепочки, слишком много: просмотрено {_MAX_PATHS} путей, часть схем могла не попасть в список.")
    return sorted([*cycles.values(), *chains], key=lambda path: (not path.is_cycle, path.rows))
