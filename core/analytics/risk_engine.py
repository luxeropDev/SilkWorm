"""Combines evidence into a 0-100 score. The only place where scores are made.

Indicators are grouped into families of correlated signals. Only the strongest
member of a family counts, so one event is never paid for twice. Families are
combined as independent grounds for suspicion:

    score = 100 * (1 - product(1 - weight * strength))

The result is bounded, order-independent and never decreases when evidence is
added.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from config.settings import ScoringConfig, risk_level
from core.analytics.evidence import (
    AMOUNT, BURST, CHAIN, CIRCULAR, FAN_IN, ML, NEW_ACCOUNT, NIGHT, PASS_THROUGH, STRUCTURING, UNIFORM_FEE, Evidence,
)

FAMILIES: dict[str, str] = {
    AMOUNT: "amount",
    NIGHT: "hours",
    BURST: "cadence",
    STRUCTURING: "cadence",
    PASS_THROUGH: "flow",
    CHAIN: "flow",
    CIRCULAR: "flow",
    FAN_IN: "concentration",
    # Forwarding money and agreeing on one rate are separate observations.
    UNIFORM_FEE: "coordination",
    NEW_ACCOUNT: "context",
    ML: "model",
}
# Account age only sharpens these grounds; it is ignored without them.
_CONTEXT_NEEDS = {"flow", "concentration"}
_CONTEXT_MIN_IMPACT = 0.4

NO_EVIDENCE = "Индикаторы риска не сработали: сумма, время и движение средств выглядят обычно."


@dataclass(frozen=True)
class Contribution:
    indicator: str
    points: float  # share of the final score; contributions add up to it
    text: str


@dataclass(frozen=True)
class RiskAssessment:
    score: int
    level: str
    contributions: tuple[Contribution, ...]  # strongest first, only counted evidence
    supporting: tuple[Evidence, ...]  # observed but not counted (same family)

    @property
    def explanations(self) -> list[str]:
        """One to three sentences for the analyst."""
        texts = [item.text for item in self.contributions] or [NO_EVIDENCE]
        texts += [item.text for item in self.supporting]
        return texts[:3]

    @property
    def indicators(self) -> list[str]:
        return list(dict.fromkeys([c.indicator for c in self.contributions] + [e.indicator for e in self.supporting]))


def _weight(indicator: str, config: ScoringConfig) -> float:
    return min(0.99, max(0.0, getattr(config, f"weight_{indicator}")))


def assess(evidence: list[Evidence], config: ScoringConfig) -> RiskAssessment:
    ranked = sorted(evidence, key=lambda e: (-_weight(e.indicator, config) * e.strength, e.indicator, e.text))
    counted: dict[str, Evidence] = {}
    supporting: list[Evidence] = []
    for item in ranked:
        family = FAMILIES[item.indicator]
        if family not in counted:
            counted[family] = item
        elif all(item.indicator != seen.indicator for seen in [*counted.values(), *supporting]):
            supporting.append(item)

    impact = {family: _weight(item.indicator, config) * item.strength for family, item in counted.items()}
    if max((impact.get(family, 0.0) for family in _CONTEXT_NEEDS), default=0.0) < _CONTEXT_MIN_IMPACT:
        counted.pop("context", None)
        impact.pop("context", None)

    raw = 1 - math.prod(1 - value for value in impact.values())
    # Rounding first removes binary noise, so that 22.5 becomes 23 and not 22.
    score = min(100, max(0, math.floor(round(100 * raw, 6) + 0.5)))
    share = {family: -math.log(1 - value) for family, value in impact.items() if value > 0}
    total = sum(share.values())
    contributions = sorted(
        (Contribution(counted[family].indicator, score * part / total, counted[family].text)
         for family, part in share.items()),
        key=lambda c: (-c.points, c.indicator),
    )
    visible = tuple(c for c in contributions if c.points >= 0.5)
    return RiskAssessment(score, risk_level(score), visible or tuple(contributions[:1]), tuple(supporting))
