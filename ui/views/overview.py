from __future__ import annotations

import pandas as pd
import streamlit as st

from core.analytics.evidence import CHAIN, CIRCULAR, INDICATOR_LABELS, ML, NEW_ACCOUNT
from core.analytics.pipeline import Analysis
from core.text import counted, number, percent
from ui import state
from ui.charts.figures import CONFIG, daily_activity, indicator_bars, score_histogram, transaction_map, turnover_map
from ui.components.elements import compact, finding_list, header, no_data, panel, strip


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
    levels, rejected = table["risk_level"].value_counts(), len(state.dataset().invalid)
    strip([
        ("Транзакции", number(len(table)), f"отклонено строк: {number(rejected)}"), ("Счета", number(len(accounts)), "в наборе"),
        ("Объём переводов", compact(table["amount"].sum()), "тенге"),
        ("Высокий риск", number(levels.get("High", 0)), "транзакций, 70–100"),
        ("Средний риск", number(levels.get("Medium", 0)), "транзакций, 40–69"),
        ("Низкий риск", number(levels.get("Low", 0)), "транзакций, 0–39"),
        ("Счета высокого риска", number((accounts["risk_level"] == "High").sum()), f"из {number(len(accounts))}"),
        ("Схемы", number(len(result.findings)), f"из них цепочек и циклов: {number(flows)}"),
    ])
    for note in result.notes:
        st.warning(note, icon=":material/warning:")
    with panel("map"):
        st.subheader("Транзакции по времени и сумме", anchor=False)
        st.plotly_chart(transaction_map(table), config=CONFIG, theme=None, key="overview_map")
    a, b = st.columns([1.25, 1], gap="medium")
    with a, panel("daily"):
        st.subheader("Объём переводов по дням", anchor=False)
        st.plotly_chart(daily_activity(table, 330), config=CONFIG, theme=None, key="overview_daily")
    with b, panel("turnover"):
        st.subheader("Сколько счета получают и отправляют", anchor=False)
        st.plotly_chart(turnover_map(accounts), config=CONFIG, theme=None, key="overview_turnover")
        st.caption("Счета возле пунктира отправляют почти всё, что получили.")

    left, right = st.columns([3, 2], gap="medium")
    with left:
        st.subheader("Что проверить в первую очередь", anchor=False)
        if not result.findings:
            st.info("Схем из нескольких транзакций в этом наборе не найдено.")
        finding_list(result.findings, "overview")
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
                for name, label in INDICATOR_LABELS.items() if name not in (NEW_ACCOUNT, ML)})
            st.plotly_chart(indicator_bars(counts), config=CONFIG, theme=None, key="overview_indicators")
