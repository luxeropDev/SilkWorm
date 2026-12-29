"""Generated transactions with known labels. Used only to test the method.

The generator does not read the detector parameters. Some suspicious scenarios
are deliberately outside what the rules can see (a slow chain, a greedy
intermediary), and some legitimate ones look like schemes, so the metrics show
weaknesses as well as strengths. None of this says anything about the accuracy
on the organizer dataset, whose labels are not available.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from config.settings import REQUIRED_COLUMNS

START = pd.Timestamp("2031-03-01")
DAYS = 30

SCENARIO_LABELS = {
    "purchase": "Покупки в магазинах", "rent": "Аренда каждый месяц", "personal": "Переводы между людьми",
    "salary": "Зарплатная ведомость", "large_purchase": "Крупная законная покупка", "collection": "Сбор одинаковыми суммами",
    "refund": "Возврат покупки", "tuition": "Деньги родителей на учёбу", "night_single": "Одиночная ночная покупка",
    "supplier": "Оплата поставщикам", "chain": "Быстрая цепочка посредников", "slow_chain": "Медленная цепочка",
    "greedy_chain": "Цепочка с большим удержанием", "mule": "Сборщик и вывод", "circle": "Круговое движение",
    "structuring": "Дробление ниже лимита", "takeover": "Ночной захват счёта", "split_merge": "Дробление и слияние",
}
SUSPICIOUS = ("chain", "slow_chain", "greedy_chain", "mule", "circle", "structuring", "takeover", "split_merge")


@dataclass(frozen=True)
class LabeledSet:
    transactions: pd.DataFrame  # the organizer schema
    truth: pd.DataFrame  # transaction_id, is_suspicious, scenario


def generate(seed: int = 1, people: int = 120, purchases: int = 900) -> LabeledSet:
    """The same seed always gives the same dataset."""
    rng = np.random.default_rng(seed)
    rows: list[tuple] = []
    persons = [f"P{n:03d}" for n in range(people)]
    shops = [f"M{n:02d}" for n in range(14)]
    ages = {name: int(rng.integers(60, 2500)) for name in [*persons, *shops]}
    fresh = 0

    def moment(first: int = 8, last: int = 22) -> pd.Timestamp:
        return START + pd.Timedelta(days=int(rng.integers(0, DAYS - 3)), hours=int(rng.integers(first, last)),
                                    minutes=int(rng.integers(0, 60)), seconds=int(rng.integers(0, 60)))

    def pay(scenario: str, when, sender: str, receiver: str, amount: float, step: int = 100) -> float:
        value = max(step, int(round(amount / step)) * step)
        channel = str(rng.choice(["mobile", "card", "web", "atm"], p=[.5, .28, .17, .05]))
        rows.append((when, sender, receiver, value, channel, str(rng.choice(["Астана", "Алматы", "Актобе"])),
                     ages.setdefault(sender, 900), scenario))
        return value

    def newcomers(count: int) -> list[str]:
        """Intermediaries: mostly new accounts, but some are old ones that were bought."""
        nonlocal fresh
        names = [f"N{fresh + n:03d}" for n in range(count)]
        fresh += count
        for name in names:
            ages[name] = int(rng.integers(2, 40)) if rng.random() < .75 else int(rng.integers(200, 1500))
        return names

    def some(count: int) -> list[str]:
        return [str(name) for name in rng.choice(persons, count, replace=False)]

    def later(when, low: float, high: float):
        return when + pd.Timedelta(minutes=float(rng.uniform(low, high)))

    # --- ordinary life ---------------------------------------------------------
    for _ in range(purchases):
        pay("purchase", moment(), some(1)[0], str(rng.choice(shops)), rng.lognormal(9.1, .75))
    for tenant in some(25):
        pay("rent", moment(), tenant, str(rng.choice(persons[:12])), rng.uniform(90_000, 220_000), 5000)
    for _ in range(170):
        a, b = some(2)
        pay("personal", moment(), a, b, rng.lognormal(9.4, .9), 500)
    for company in range(3):
        when, name = moment(10, 16), f"FIRM{company}"
        ages[name] = 1800
        for worker in some(14):
            when = later(when, .2, 1.5)
            pay("salary", when, name, worker, rng.uniform(180_000, 520_000), 1000)
    for buyer in some(9):
        pay("large_purchase", moment(), buyer, str(rng.choice(shops)), rng.uniform(600_000, 5_000_000), 10_000)
    for _ in range(2):
        organiser, *friends = some(12)
        when = moment(9, 12)
        for friend in friends:
            when = later(when, 5, 90)
            pay("collection", when, friend, organiser, 5000)
        pay("collection", later(when, 60, 600), organiser, str(rng.choice(shops)), 55_000)
    for buyer in some(8):
        shop, when, amount = str(rng.choice(shops)), moment(), float(rng.uniform(15_000, 90_000))
        pay("refund", when, buyer, shop, amount)
        pay("refund", later(when, 60, 1300), shop, buyer, amount)
    for _ in range(5):  # looks like a transit account, but is a family matter
        parent, child = some(2)
        when, amount = moment(), float(rng.uniform(250_000, 600_000))
        pay("tuition", when, parent, child, amount, 5000)
        pay("tuition", later(when, 30, 900), child, "UNIVERSITY", amount * float(rng.uniform(.85, 1)), 5000)
    for person in some(30):
        pay("night_single", moment(0, 6), person, str(rng.choice(shops)), rng.lognormal(8.9, .6))
    for shop in shops:
        for _ in range(2):
            pay("supplier", moment(9, 18), shop, f"SUPPLIER{int(rng.integers(0, 3))}", rng.uniform(80_000, 400_000), 1000)

    # --- schemes ---------------------------------------------------------------
    def chain(scenario: str, length: int, keep: tuple[float, float], gap: tuple[float, float]) -> None:
        route, when, amount = [some(1)[0], *newcomers(length), some(1)[0]], moment(9, 20), float(rng.uniform(180_000, 900_000))
        for a, b in zip(route, route[1:]):
            amount = pay(scenario, when, a, b, amount) * float(rng.uniform(*keep))
            when = later(when, *gap)

    for length in (2, 3, 4, 5):
        chain("chain", length, (.92, .99), (5, 150))
    chain("slow_chain", 3, (.92, .99), (1700, 2600))
    chain("greedy_chain", 3, (.55, .75), (10, 120))
    for _ in range(2):
        pot, when, total = newcomers(1)[0], moment(9, 14), 0.0
        for victim in some(int(rng.integers(7, 12))):
            when = later(when, 10, 200)
            total += pay("mule", when, victim, pot, rng.uniform(12_000, 60_000), 500)
        pay("mule", later(when, 15, 200), pot, some(1)[0], total * float(rng.uniform(.9, .98)))
    for length in (2, 3):
        home, when, amount = some(1)[0], moment(9, 16), float(rng.uniform(150_000, 400_000))
        route, rate = [home, *newcomers(length), home], float(rng.uniform(.96, .995))
        for a, b in zip(route, route[1:]):
            amount = pay("circle", when, a, b, amount) * rate
            when = later(when, 30, 280)
    for limit in (100_000, 200_000):
        (sender, receiver), when = some(2), moment(9, 15)
        for _ in range(int(rng.integers(4, 7))):
            pay("structuring", when, sender, receiver, limit * float(rng.uniform(.982, .999)))
            when = later(when, 10, 90)
    for _ in range(2):
        victim, when = some(1)[0], moment(1, 5)
        for receiver in some(int(rng.integers(4, 7))):
            pay("takeover", when, victim, receiver, rng.uniform(30_000, 160_000))
            when = later(when, 1, 7)
    source, (hub, *parts, sink), when = some(1)[0], newcomers(5), moment(10, 16)
    pay("split_merge", when, source, hub, 900_000)
    for part in parts:
        out = later(when, 10, 50)
        amount = pay("split_merge", out, hub, part, 291_000 + float(rng.uniform(-20_000, 20_000)))
        pay("split_merge", later(out, 10, 70), part, sink, amount * .97)

    table = pd.DataFrame(rows, columns=[*REQUIRED_COLUMNS[1:], "scenario"])
    table = table.sort_values("timestamp", kind="stable").reset_index(drop=True)
    table.insert(0, "transaction_id", [f"S{n:05d}" for n in range(1, len(table) + 1)])
    truth = table[["transaction_id", "scenario"]].assign(is_suspicious=table["scenario"].isin(SUSPICIOUS).astype(int))
    return LabeledSet(table[list(REQUIRED_COLUMNS)], truth[["transaction_id", "is_suspicious", "scenario"]])
