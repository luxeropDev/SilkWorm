from __future__ import annotations

import pandas as pd
import streamlit as st

from config.settings import ORGANIZER_DATASET, REQUIRED_COLUMNS
from core.export.results_exporter import table_csv
from core.ingestion.loader import DataFileError
from core.ingestion.statistics import describe
from core.ingestion.validator import Dataset
from core.text import day, number, transactions
from ui import state
from ui.components.elements import channel_label, compact, header, strip, transaction_detail, transaction_table

_TABLE = ["transaction_id", "timestamp", "sender_account", "receiver_account", "amount", "channel", "city",
          "sender_account_age_days", "risk_score"]


def _upload() -> None:
    file = st.file_uploader("Файл CSV с транзакциями", type=["csv", "txt"],
                            help="Обязательные колонки в любом порядке: " + ", ".join(REQUIRED_COLUMNS))
    if file is not None:
        # Process an upload once; otherwise it would override a later switch to another dataset.
        if file.file_id != st.session_state.get("upload_id"):
            st.session_state.upload_id = file.file_id
            try:
                state.set_source(file.getvalue(), file.name)
                st.session_state.upload_error = None
                st.session_state.upload_notice = True
            except DataFileError as error:
                st.session_state.upload_error = f"Файл {file.name} не загружен. {error}"
            st.rerun()
    else:
        st.session_state.upload_error = None
    if st.session_state.pop("upload_notice", False):
        st.toast("Файл загружен, анализ обновлён.", icon=":material/check_circle:")
    if st.session_state.get("upload_error"):
        st.error(st.session_state.upload_error, icon=":material/error:")
        if state.dataset() is not None:
            st.caption(f"Продолжаем работать с предыдущим набором: {st.session_state.source_name}.")
    if ORGANIZER_DATASET.is_file() and not state.is_organizer_dataset():
        if st.button("Вернуть набор организаторов", icon=":material/restart_alt:"):
            state.set_source(ORGANIZER_DATASET.read_bytes(), ORGANIZER_DATASET.name)
            st.session_state.upload_error = None
            st.rerun()


def _validation(data: Dataset) -> None:
    if data.invalid.empty:
        st.success(f"Прочитано строк: {number(data.total_rows)}. Все прошли проверку.", icon=":material/check_circle:")
    else:
        problems = ", ".join(f"{name} ({count})" for name, count in data.problem_counts().items())
        st.warning(f"Отклонено строк: {number(len(data.invalid))} из {number(data.total_rows)}, в расчёте они не участвуют. "
                   f"Причины: {problems}. Подробности на вкладке «Отклонённые строки».", icon=":material/warning:")
    for warning in data.warnings:
        st.info(warning, icon=":material/info:")


def _filters(table: pd.DataFrame) -> pd.DataFrame:
    first, last = table["timestamp"].min().date(), table["timestamp"].max().date()
    a, b, c, d = st.columns([2.2, 1.6, 1.3, 1.3])
    query = a.text_input("Поиск", key="filter_query", placeholder="Номер транзакции или счёта")
    period = b.date_input("Период", (first, last), min_value=first, max_value=last, key="filter_period", format="DD.MM.YYYY")
    channels = c.multiselect("Канал", sorted(table["channel"].unique()), key="filter_channel", placeholder="Все",
                              format_func=channel_label)
    cities = d.multiselect("Город", sorted(table["city"].unique()), key="filter_city", placeholder="Все")
    keep = pd.Series(True, index=table.index)
    if query.strip():
        text = query.strip()
        keep &= (table[["transaction_id", "sender_account", "receiver_account"]]
                 .apply(lambda column: column.str.contains(text, case=False, regex=False)).any(axis=1))
    if len(period) == 2:
        keep &= table["timestamp"].dt.date.between(*period)
    if channels:
        keep &= table["channel"].isin(channels)
    if cities:
        keep &= table["city"].isin(cities)
    return table[keep]


def _statistics(table: pd.DataFrame) -> None:
    left, middle, right = st.columns(3, gap="large")
    quantiles = table["amount"].quantile([0, .25, .5, .75, .9, .99, 1])
    left.markdown("**Распределение сумм**")
    left.dataframe(pd.DataFrame({"Уровень": ["Минимум", "25 %", "Медиана", "75 %", "90 %", "99 %", "Максимум"], "Сумма, ₸": quantiles.round().astype(int).values}),
                   hide_index=True, column_config={"Сумма, ₸": st.column_config.NumberColumn(format="localized")})
    for place, column, title in ((middle, "channel", "Канал"), (right, "city", "Город")):
        grouped = table.groupby(column)["amount"].agg(["size", "sum", "median"]).sort_values("size", ascending=False).reset_index()
        if column == "channel":
            grouped[column] = grouped[column].map(channel_label)
        grouped.columns = [title, "Транзакции", "Объём, ₸", "Медиана, ₸"]
        place.markdown(f"**{title}**")
        place.dataframe(grouped, hide_index=True, column_config={
            name: st.column_config.NumberColumn(format="localized") for name in grouped.columns[1:]})


def render() -> None:
    header("Анализ данных", "Загрузите файл с транзакциями, проверьте его качество и просмотрите записи.")
    _upload()
    data = state.dataset()
    if data is None:
        return
    _validation(data)
    stats = describe(data.valid)
    strip([
        ("Транзакции", number(stats.transactions), f"из {number(data.total_rows)}, отклонено {number(len(data.invalid))}"), ("Счета", number(stats.accounts), f"отправляют {number(stats.senders)}, получают {number(stats.receivers)}"),
        ("Объём переводов", compact(stats.volume), "тенге"), ("Средняя сумма", number(stats.mean_amount), "тенге"),
        ("Медианная сумма", number(stats.median_amount), "тенге"),
        ("Период", f"{day(stats.first)} – {day(stats.last)}", f"{stats.last:%Y}"),
    ])
    result = state.analysis()
    records, rejected, numbers = st.tabs(["Транзакции", f"Отклонённые строки ({len(data.invalid)})", "Статистика"])
    with records:
        table = _filters(result.transactions)
        st.caption(f"Показано: {number(len(table))} из {number(len(result.transactions))}. Нажмите на заголовок, чтобы отсортировать, "
                   "или выберите строку, чтобы увидеть подробности.")
        if table.empty:
            st.info("По этим фильтрам ничего не найдено. Расширьте период или очистите поиск.")
        else:
            selected = transaction_table(table, _TABLE, "data_table")
            if selected:
                transaction_detail(result, selected, "data")
    with rejected:
        if data.invalid.empty:
            st.info("Все строки прошли проверку.")
        else:
            st.dataframe(data.invalid, hide_index=True, column_config={"source_line": "Строка файла", "problem": "Причина"})
            st.download_button("Скачать отклонённые строки", table_csv(data.invalid), "rejected_rows.csv", "text/csv", icon=":material/download:")
    with numbers:
        _statistics(result.transactions)
