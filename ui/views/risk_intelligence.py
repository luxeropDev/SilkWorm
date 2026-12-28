from __future__ import annotations

from dataclasses import replace

import streamlit as st

from config.settings import DEFAULT_CONFIG, LEVEL_LABELS
from core.analytics.evidence import (
    AMOUNT, BURST, CHAIN, CIRCULAR, FAN_IN, INDICATOR_LABELS, NEW_ACCOUNT, NIGHT, PASS_THROUGH, STRUCTURING,
)
from core.export.results_exporter import table_csv
from core.text import number, transactions
from ui import state
from ui.components.elements import header, no_data, transaction_detail, transaction_table

_TABLE = ["risk_score", "risk_level", "transaction_id", "sender_account", "receiver_account", "amount", "timestamp", "explanation"]
_WEIGHTS = {f"weight_{name}": INDICATOR_LABELS[name] for name in (
    AMOUNT, NIGHT, BURST, PASS_THROUGH, CHAIN, CIRCULAR, FAN_IN, STRUCTURING, NEW_ACCOUNT)}


def _configuration() -> None:
    config = st.session_state.config
    title = "Параметры оценки" + ("" if state.is_default_config() else " (изменены)")
    with st.expander(title, icon=":material/tune:"):
        st.caption("Вес — это оценка, которую индикатор даёт в одиночку при полной силе. После применения пересчитываются "
                   "все транзакции, счета и выгрузки.")
        with st.form("scoring", border=False):
            columns, values = st.columns(3, gap="large"), {}
            for position, (name, label) in enumerate(_WEIGHTS.items()):
                values[name] = columns[position % 3].slider(label, 0, 99, round(getattr(config, name) * 100)) / 100
            night = st.slider("Ночной интервал, часы", 0, 12, (config.night_start_hour, config.night_end_hour))
            apply = st.form_submit_button("Применить и пересчитать", type="primary")
        if apply:
            st.session_state.config = replace(config, **values, night_start_hour=night[0], night_end_hour=night[1])
            st.rerun()
        if not state.is_default_config() and st.button("Вернуть стандартные"):
            st.session_state.config = DEFAULT_CONFIG
            st.rerun()


def render() -> None:
    header("Анализ рисков", "Транзакции по убыванию риска. Для каждой видно, из каких признаков сложилась оценка.")
    result = state.analysis()
    if result is None:
        return no_data()
    table = result.transactions.sort_values(["risk_score", "amount", "transaction_id"], ascending=[False, False, True])
    counts = table["risk_level"].value_counts()

    a, b, c = st.columns([1.88, 2, 1.4], vertical_alignment="bottom")
    st.session_state.setdefault("filter_levels", ["High"])
    levels = a.segmented_control("Уровень риска", ["High", "Medium", "Low"], selection_mode="multi", key="filter_levels",
                                 format_func=lambda level: f"{LEVEL_LABELS[level]} {number(counts.get(level, 0))}")
    kinds = b.multiselect("Индикатор", [k for k in INDICATOR_LABELS if k != NEW_ACCOUNT], key="filter_kinds",
                          format_func=INDICATOR_LABELS.get, placeholder="Любой")
    query = c.text_input("Поиск", key="filter_risk_query", placeholder="Номер транзакции или счёта").strip()

    if levels:
        table = table[table["risk_level"].isin(levels)]
    if kinds:
        table = table[[any(kind in result.transaction_risk[tx].indicators for kind in kinds) for tx in table["transaction_id"]]]
    if query:
        table = table[table[["transaction_id", "sender_account", "receiver_account"]]
                      .apply(lambda column: column.str.contains(query, case=False, regex=False)).any(axis=1)]
    if table.empty:
        st.info("По этим фильтрам транзакций нет. Добавьте уровень риска или очистите фильтр индикаторов.")
    else:
        selected = transaction_table(table, _TABLE, "risk_table", height=400)
        with st.container(horizontal=True, vertical_alignment="center"):
            st.download_button("Скачать список", table_csv(table), "filtered_transactions.csv", "text/csv", icon=":material/download:")
            st.caption(f"{transactions(len(table))} на {number(table['amount'].sum())} ₸. Выберите строку, чтобы увидеть основания; "
                       "по умолчанию показана первая.")
        transaction_detail(result, selected or table["transaction_id"].iloc[0], "risk")
    _configuration()
