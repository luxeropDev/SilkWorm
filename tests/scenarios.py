"""Synthetic patterns with a known expected outcome."""

from tests.conftest import Ledger


def add_circle(ledger: Ledger) -> Ledger:
    return (ledger.add("C1", "2030-01-10 12:00", "RING_A", "RING_B", 300_000)
            .add("C2", "2030-01-10 13:10", "RING_B", "RING_C", 296_000)
            .add("C3", "2030-01-10 15:00", "RING_C", "RING_A", 291_000))


def add_chain(ledger: Ledger, age=8) -> Ledger:
    return (ledger.add("M1", "2030-01-11 12:00", "PAYER", "MULE1", 500_000)
            .add("M2", "2030-01-11 12:20", "MULE1", "MULE2", 480_000, age=age)
            .add("M3", "2030-01-11 12:45", "MULE2", "MULE3", 465_000, age=age)
            .add("M4", "2030-01-11 13:05", "MULE3", "ENDPOINT", 450_000, "atm", age=age))


def add_collector(ledger: Ledger, amounts=None, forward=True) -> Ledger:
    amounts = amounts or [15_000, 32_000, 21_000, 44_000, 18_500, 27_000, 39_000, 24_000]
    for n, amount in enumerate(amounts):
        ledger.add(f"F{n}", f"2030-01-12 {9 + n}:15", f"DONOR{n}", "POT", amount)
    if forward:
        ledger.add("FOUT", "2030-01-12 18:00", "POT", "BOSS", round(sum(amounts) * 0.96), age=5)
    return ledger


def add_series(ledger: Ledger, amounts=(99_500, 99_900, 99_200, 99_800)) -> Ledger:
    for n, amount in enumerate(amounts):
        ledger.add(f"S{n}", f"2030-01-13 {11 + n}:10", "SPLITTER", "TAKER", amount)
    return ledger


def add_night_series(ledger: Ledger, hour="03") -> Ledger:
    for n in range(5):
        ledger.add(f"N{n}", f"2030-01-14 {hour}:{10 + 3 * n}", "HOLDER", f"DROP{n}", 60_000 + 4_000 * n)
    return ledger


def add_payroll(ledger: Ledger) -> Ledger:
    for n in range(14):
        ledger.add(f"P{n}", f"2030-01-15 10:{10 + 3 * n}", "EMPLOYER", f"WORKER{n}", 180_000 + 12_000 * n, "web")
    return ledger
