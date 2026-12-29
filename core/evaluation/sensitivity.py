"""How much the result depends on expert-chosen parameters.

Every variant runs the same pipeline with one group of parameters changed. There
are no labels, so this shows stability, not which setting is better.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import pandas as pd

from config.settings import DEFAULT_CONFIG, HIGH_THRESHOLD, MEDIUM_THRESHOLD, ScoringConfig
from core.analytics.evidence import INDICATOR_LABELS, ML, NEW_ACCOUNT
from core.analytics.pipeline import analyze

BASELINE = "Стандартные параметры"


@dataclass(frozen=True)
class Variant:
    group: str
    label: str
    changes: dict
    threshold: int = HIGH_THRESHOLD


def _scaled(config: ScoringConfig, names: list[str], factor: float) -> dict:
    return {name: round(min(0.99, getattr(config, name) * factor), 4) for name in names}


def variants(config: ScoringConfig = DEFAULT_CONFIG) -> list[Variant]:
    weights = [f"weight_{name}" for name in INDICATOR_LABELS if name != ML]
    result = [
        Variant("Веса", "Все веса −20 %", _scaled(config, weights, .8)),
        Variant("Веса", "Все веса −10 %", _scaled(config, weights, .9)),
        Variant("Веса", "Все веса +10 %", _scaled(config, weights, 1.1)),
    ]
    result += [Variant("Веса", f"{label}: вес 0", {f"weight_{name}": 0.0})
               for name, label in INDICATOR_LABELS.items() if name not in (ML, NEW_ACCOUNT)]
    result += [Variant("Модель", f"Вклад модели {round(100 * weight)}", {"weight_ml": weight}) for weight in (.15, .30)]
    result += [
        Variant("Временные окна", "Движение средств: 12 ч", {"flow_window_hours": 12.0}),
        Variant("Временные окна", "Движение средств: 48 ч", {"flow_window_hours": 48.0}),
        Variant("Временные окна", "Серия: 30 мин", {"burst_window_minutes": 30}),
        Variant("Временные окна", "Серия: 120 мин", {"burst_window_minutes": 120}),
        Variant("Временные окна", "Сборщик: 12 ч", {"fan_in_window_hours": 12.0}),
        Variant("Временные окна", "Сборщик: 48 ч", {"fan_in_window_hours": 48.0}),
        Variant("Суммы", "Передано дальше от 70 %", {"flow_min_ratio": .70}),
        Variant("Суммы", "Передано дальше от 90 %", {"flow_min_ratio": .90}),
        Variant("Суммы", "Существенность с 75-го процентиля", {"materiality_low_quantile": .75}),
        Variant("Суммы", "Отступ от лимита 1 %", {"structuring_margin": .01}),
        Variant("Суммы", "Отступ от лимита 5 %", {"structuring_margin": .05}),
        Variant("Возраст счёта", "Новый счёт до 14 дней", {"new_account_days": 14}),
        Variant("Возраст счёта", "Новый счёт до 60 дней", {"new_account_days": 60}),
    ]
    result += [Variant("Порог", f"Высокий риск от {value}", {}, value) for value in (60, 65, 75, 80, 85)]
    return result


def run(valid: pd.DataFrame, config: ScoringConfig = DEFAULT_CONFIG, progress=None) -> pd.DataFrame:
    """One row per variant, the baseline first. `progress` receives a share from 0 to 1."""
    # Rules alone decide the baseline, so the model is fitted only when it has a weight.
    quiet = replace(config, ml_enabled=config.weight_ml > 0)
    base = analyze(valid, quiet)
    base_scores = base.transactions.set_index("transaction_id")["risk_score"]
    base_high = set(base_scores.index[base_scores >= HIGH_THRESHOLD])
    base_indicators = {key: frozenset(risk.indicators) for key, risk in base.transaction_risk.items()}

    def describe(group: str, label: str, result, threshold: int) -> dict:
        scores = result.transactions.set_index("transaction_id")["risk_score"]
        high = set(scores.index[scores >= threshold])
        delta = (scores - base_scores).abs()
        return {
            "group": group, "variant": label, "high": len(high),
            "medium": int(((scores >= MEDIUM_THRESHOLD) & (scores < threshold)).sum()),
            "low": int((scores < MEDIUM_THRESHOLD).sum()),
            "entered": len(high - base_high), "left": len(base_high - high),
            "stable": len(high & base_high) / len(base_high) if base_high else 1.0,
            "mean_change": float(delta.mean()), "max_change": int(delta.max()),
            "indicators_changed": sum(frozenset(risk.indicators) != base_indicators[key]
                                      for key, risk in result.transaction_risk.items()),
        }

    rows = [describe("Основа", BASELINE, base, HIGH_THRESHOLD)]
    todo = variants(config)
    for number, item in enumerate(todo, start=1):
        settings = replace(quiet, **item.changes)
        settings = replace(settings, ml_enabled=settings.weight_ml > 0)
        rows.append(describe(item.group, item.label, analyze(valid, settings) if item.changes else base, item.threshold))
        if progress:
            progress(number / len(todo))
    return pd.DataFrame(rows)
