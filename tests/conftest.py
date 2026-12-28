"""Synthetic fixtures. All identifiers here are invented for tests."""

from __future__ import annotations

import pandas as pd
import pytest

from config.settings import ORGANIZER_DATASET, REQUIRED_COLUMNS

HEADER = ",".join(REQUIRED_COLUMNS)


def make_csv(*rows: str, header: str = HEADER) -> bytes:
    return "\n".join([header, *rows]).encode()


class Ledger:
    """Builds small transaction tables; ordinary background keeps baselines realistic."""

    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, tx_id, when, sender, receiver, amount, channel="mobile", age=900):
        self.rows.append(dict(zip(REQUIRED_COLUMNS, (
            tx_id, pd.Timestamp(when), sender, receiver, amount, channel, "Testville", age), strict=True)))
        return self

    def background(self, days=20):
        """Six shoppers buying from three shops around midday, 4k-13k each."""
        for day in range(days):
            for n in range(6):
                when = pd.Timestamp("2030-01-01 10:00") + pd.Timedelta(days=day, hours=n, minutes=7 * n)
                self.add(f"BG{day:02d}{n}", when, f"SHOPPER{n}", f"SHOP{(day + n) % 3}", 4000 + 1500 * ((day * 5 + n) % 7))
        return self

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows).sort_values(["timestamp", "transaction_id"]).reset_index(drop=True)


@pytest.fixture
def ledger() -> Ledger:
    return Ledger().background()


@pytest.fixture(scope="session")
def organizer_bytes() -> bytes:
    if not ORGANIZER_DATASET.exists():
        pytest.skip("organizer dataset is not available")
    return ORGANIZER_DATASET.read_bytes()
