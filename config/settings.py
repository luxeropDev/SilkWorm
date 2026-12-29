"""Central configuration: input schema, risk levels and scoring parameters.

Every number that influences a score lives in ``ScoringConfig``. The object is
frozen and hashable, so it can be a cache key and a score can always be traced
back to the exact parameters that produced it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ORGANIZER_DATASET = PROJECT_ROOT / "materials" / "transactions.csv"
RESULTS_PATH = PROJECT_ROOT / "results.csv"

REQUIRED_COLUMNS: tuple[str, ...] = (
    "transaction_id",
    "timestamp",
    "sender_account",
    "receiver_account",
    "amount",
    "channel",
    "city",
    "sender_account_age_days",
)

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_ROWS = 200_000  # beyond this the interface would stop responding
MAX_ID_LENGTH = 64

MEDIUM_THRESHOLD = 40
HIGH_THRESHOLD = 70  # also the "suspicious" cut-off in results.csv

DISCLAIMER = (
    "Оценка риска — это аналитический индикатор, а не доказательство преступления. "
    "Каждый вывод должен независимо проверить человек."
)


@dataclass(frozen=True)
class ScoringConfig:
    """Weights are the score (0..1) an indicator gives alone at full strength."""

    # --- weights -----------------------------------------------------------
    # Amount alone can never reach the high band: large is not suspicious.
    weight_amount: float = 0.45
    weight_night: float = 0.25
    weight_burst: float = 0.62
    weight_pass_through: float = 0.72
    weight_chain: float = 0.85
    weight_circular: float = 0.92
    weight_fan_in: float = 0.60
    weight_structuring: float = 0.80
    weight_uniform_fee: float = 0.35
    # The model is a second opinion: on synthetic data it added nothing to the rules (docs/ml.md).
    weight_ml: float = 0.0
    # Applied only on top of flow or concentration evidence, never on its own.
    weight_new_account: float = 0.25

    # --- amounts -----------------------------------------------------------
    amount_z_start: float = 2.5
    amount_z_full: float = 5.0
    amount_prior_strength: float = 3.0
    amount_min_scale: float = 0.5
    # Amounts below the first quantile are immaterial, above the second fully so.
    materiality_low_quantile: float = 0.50
    materiality_high_quantile: float = 0.90

    # --- timing ------------------------------------------------------------
    night_start_hour: int = 0
    night_end_hour: int = 6
    burst_window_minutes: int = 60
    burst_min_count: int = 3
    daytime_burst_factor: float = 0.5
    payout_min_receivers: int = 8
    payout_factor: float = 0.4

    # --- fund flow ---------------------------------------------------------
    flow_window_hours: float = 24.0
    flow_fast_hours: float = 3.0
    flow_min_ratio: float = 0.80
    flow_max_ratio: float = 1.02
    flow_min_strength: float = 0.20
    split_window_hours: float = 6.0
    gather_window_hours: float = 48.0
    gather_min_inflows: int = 3
    chain_min_transfers: int = 3
    chain_max_transfers: int = 8

    # --- concentration -----------------------------------------------------
    fan_in_window_hours: float = 24.0
    fan_in_min_senders: int = 5
    fan_in_full_senders: int = 8
    fan_in_min_share: float = 0.30
    fan_in_full_share: float = 0.60
    uniform_amount_cv: float = 0.05
    uniform_amount_factor: float = 0.35

    # --- structuring -------------------------------------------------------
    structuring_levels: tuple[int, ...] = (
        50_000, 100_000, 200_000, 500_000, 1_000_000, 2_000_000, 5_000_000,
    )
    structuring_margin: float = 0.02
    structuring_window_hours: float = 48.0
    structuring_min_count: int = 3

    # --- context -----------------------------------------------------------
    new_account_days: int = 30

    # --- coordination: every intermediary keeps the same share --------------
    uniform_fee_tolerance: float = 0.001
    uniform_fee_min_fee: float = 0.002
    uniform_fee_min_accounts: int = 2

    # --- unsupervised model ------------------------------------------------
    ml_enabled: bool = True
    ml_min_rows: int = 100
    ml_trees: int = 300
    ml_seed: int = 7
    ml_score_start: float = 0.55
    ml_score_full: float = 0.70


DEFAULT_CONFIG = ScoringConfig()


# Level keys are internal identifiers; people always see these words.
LEVEL_LABELS = {"Low": "Низкий", "Medium": "Средний", "High": "Высокий"}


def risk_level(score: int) -> str:
    """Map an integer score to its category key."""
    if score >= HIGH_THRESHOLD:
        return "High"
    if score >= MEDIUM_THRESHOLD:
        return "Medium"
    return "Low"
