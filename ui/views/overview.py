from __future__ import annotations

import pandas as pd
import streamlit as st

from core.analytics.evidence import CHAIN, CIRCULAR, INDICATOR_LABELS, NEW_ACCOUNT
from core.analytics.pipeline import Analysis
from core.text import counted, number, percent
from ui import state
from ui.charts.figures import CONFIG, indicator_bars, score_histogram, transaction_map
from ui.components.elements import compact, finding_card, header, no_data, panel, strip

_SHOWN = 4


def _summary(result: Analysis) -> str:
    table = result.transactions
    high = table[table["risk_level"] == "High"]
    if high.empty:
        return "Транзакций с высоким риском нет. Начните с оценок среднего уровня в разделе «Анализ рисков»."
    share, volume = len(high) / len(table), high["amount"].sum() / table["amount"].sum()
    text = f"Высокий риск у {percent(share)} транзакций, на них приходится {percent(volume)} объёма переводов."
    in_patterns = high["transaction_id"].isin({tx for finding in result.findings for tx in finding.transaction_ids}).mean()
    if in_patterns >= 0.5:
        found = counted(len(result.findings), "обнаруженную схему", "обнаруженные схемы", "обнаруженных схем")
        text += (f" Из них {percent(in_patterns)} входят в {found}, поэтому быстрее проверять схемы, "
                 "а не отдельные переводы.")
    return text


def render() -> None:
    result = state.analysis()
    if result is None:
        header("SilkWorm", "Следуй за деньгами. Раскрой сеть. Защити людей.", cover=True)
        return no_data()
    header("SilkWorm", _summary(result), cover=True)
    table, accounts = result.transactions, result.accounts
    flows = sum(finding.kind in (CHAIN, CIRCULAR) for finding in result.findings)
    strip([
        ("Транзакции", number(len(table)), "проверено"), ("Счета", number(len(accounts)), "в наборе"),
        ("Объём переводов", compact(table["amount"].sum()), "тенге"),
        ("Транзакции высокого риска", number((table["risk_level"] == "High").sum()), f"из {number(len(table))}"),
        ("Счета высокого риска", number((accounts["risk_level"] == "High").sum()), f"из {number(len(accounts))}"),
        ("Потоки через посредников", number(flows), "цепочки и циклы"),
    ])
    with panel("map"):
        st.subheader("Транзакции по времени и сумме", anchor=False)
        st.plotly_chart(transaction_map(table), config=CONFIG, theme=None, key="overview_map")

    left, right = st.columns([3, 2], gap="medium")
    with left:
        st.subheader("Что проверить в первую очередь", anchor=False)
        if not result.findings:
            st.info("Схем из нескольких транзакций в этом наборе не найдено.")
        everything = st.session_state.get("overview_all", False)
        for finding in result.findings[: None if everything else _SHOWN]:
            finding_card(finding, "overview")
        if len(result.findings) > _SHOWN:
            st.toggle(f"Показать все схемы ({len(result.findings)})", key="overview_all")
    with right:
        st.subheader("Как распределены оценки", anchor=False)
        with panel("scores"):
            st.caption("Число транзакций в каждом диапазоне, высота логарифмическая")
            st.plotly_chart(score_histogram(table["risk_score"]), config=CONFIG, theme=None, key="overview_scores")
        st.subheader("Какие индикаторы сработали", anchor=False)
        with panel("indicators"):
            st.caption("Число транзакций, в которых замечен каждый индикатор")
            counts = pd.Series({
                label: sum(name in risk.indicators for risk in result.transaction_risk.values())
                for name, label in INDICATOR_LABELS.items() if name != NEW_ACCOUNT})
            st.plotly_chart(indicator_bars(counts), config=CONFIG, theme=None, key="overview_indicators")
