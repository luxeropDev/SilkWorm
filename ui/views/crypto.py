"""Educational bridge between the bank dataset and a second CSV with wallet transfers."""

from __future__ import annotations

import hashlib

import pandas as pd
import streamlit as st

from config.settings import PROJECT_ROOT
from core.analytics.pipeline import Analysis
from core.crypto.bridge import CRYPTO, CrossPath, find_cross_paths, find_hypotheses
from core.crypto.transfers import COLUMNS, OWNER_COLUMNS, CryptoData, ingest_crypto
from core.export.results_exporter import table_csv
from core.ingestion.loader import DataFileError
from core.text import counted, number
from ui.charts.figures import CONFIG
from ui.charts.network_view import bridge_figure, cross_path_figure
from ui.components.elements import panel, prose, strip

SAMPLE = PROJECT_ROOT / "samples" / "crypto_transfers.csv"


@st.cache_resource(max_entries=4, show_spinner="Проверяем файл")
def _ingest(digest: str, bank_digest: str, _content: bytes, _accounts: set[str]) -> CryptoData:
    return ingest_crypto(_content, _accounts)


def _load(result: Analysis) -> CryptoData | None:
    left, right = st.columns([2.2, 1], gap="large", vertical_alignment="bottom")
    file = left.file_uploader("Файл CSV с крипто-переводами", type=["csv", "txt"], key="crypto_file",
                              help=f"Обязательные колонки: {', '.join(COLUMNS)}. По желанию: {', '.join(OWNER_COLUMNS)} — "
                                   "банковские счета владельцев кошельков.")
    with right:
        if SAMPLE.is_file() and st.button("Показать учебный пример", icon=":material/school:"):
            st.session_state.crypto_source = (SAMPLE.read_bytes(), "учебный пример")
            st.session_state.crypto_upload = file.file_id if file else None
    if file is not None and file.file_id != st.session_state.get("crypto_upload"):
        st.session_state.crypto_upload = file.file_id
        st.session_state.crypto_source = (file.getvalue(), file.name)
    source = st.session_state.get("crypto_source")
    if source is None:
        st.caption("Используйте только вымышленные данные. Приложение не подключается к блокчейну и не запрашивает курсы.")
        return None
    content, name = source
    try:
        data = _ingest(hashlib.sha256(content).hexdigest(), st.session_state.digest, content, set(result.accounts.index))
    except DataFileError as error:
        st.error(f"Файл {name} не загружен. {error}", icon=":material/error:")
        return None
    st.caption(f"Источник: {name}." + (" Кошельки и их связь со счетами придуманы для демонстрации." if content == (SAMPLE.read_bytes() if SAMPLE.is_file() else None) else ""))
    return data


def _path(result: Analysis, paths: list[CrossPath]) -> None:
    if not paths:
        st.info("Сквозных путей не найдено. Нужны кошелёк с указанным владельцем и поступление на его счёт не раньше чем за "
                "48 часов до крипто-перевода.")
        return
    number_ = st.selectbox("Путь", range(len(paths)), key=f"cross_{len(paths)}",
                           format_func=lambda n: f"{paths[n].title}, {counted(len(paths[n].steps), 'шаг', 'шага', 'шагов')}, {number(paths[n].hours, 1)} ч")
    path = paths[number_]
    with panel("cross_path"):
        st.plotly_chart(cross_path_figure(path, result.accounts), config=CONFIG, theme=None, key=f"cross_figure_{number_}")
        st.caption("Пунктир — владелец кошелька указан в загруженном файле. Суммы в тенге и в криптовалюте не сравниваются, потому что курс неизвестен.")
        if path.other_entries:
            st.caption(f"Показано крупнейшее поступление на счёт. За 48 часов были ещё поступления: {path.other_entries}, источник неоднозначен.")
    st.dataframe(pd.DataFrame([{"domain": "Кошельки" if step.domain == CRYPTO else "Банк", "id": step.transaction_id, "time": step.timestamp,
                                "from": step.sender, "to": step.receiver, "amount": f"{number(step.amount, 2 if step.domain == CRYPTO else 0)} {step.unit}"}
                               for step in path.steps]), hide_index=True, column_config={
        "domain": "Где", "id": "ID", "time": st.column_config.DatetimeColumn("Время", format="DD.MM.YYYY HH:mm"), "from": "Откуда", "to": "Куда", "amount": "Сумма"})


def _hypotheses(result: Analysis, data: CryptoData) -> None:
    prose("Гипотеза — это совпадение суммы и времени для кошелька без указанного владельца. Она не доказывает связь и не попадает на граф. "
          "Введите учебный курс: приложение не запрашивает его само.")
    assets = sorted(data.valid["asset"].unique())[:4]
    rates = {asset: column.number_input(f"Тенге за 1 {asset}", min_value=0.0, value=0.0, step=10.0, key=f"rate_{asset}")
             for asset, column in zip(assets, st.columns(max(3, len(assets))), strict=False)}
    if not any(rates.values()):
        st.caption("Пока курс равен нулю, гипотезы не строятся.")
        return
    table = find_hypotheses(result.transactions, data.valid, data.owners, rates)
    if table.empty:
        st.info("Совпадений в пределах 6 часов и 3 % суммы нет.")
        return
    st.dataframe(table.assign(difference=100 * table["difference"]), hide_index=True, column_config={
        "bank_transaction": "Банковская операция", "account": "Счёт получателя", "crypto_transaction": "Крипто-перевод", "wallet": "Кошелёк",
        "bank_amount": st.column_config.NumberColumn("Сумма, ₸", format="localized"),
        "crypto_value": st.column_config.NumberColumn("По введённому курсу, ₸", format="localized"),
        "difference": st.column_config.NumberColumn("Расхождение", format="%.1f %%"), "hours": st.column_config.NumberColumn("Через, ч", format="%.1f")})


def render_bridge(result: Analysis) -> None:
    prose("Второй файл с учебными крипто-переводами показывает, куда деньги могли уйти со счёта дальше. Оценки риска от него не меняются.")
    data = _load(result)
    if data is None:
        return
    if not data.invalid.empty:
        st.warning(f"Отклонено строк: {len(data.invalid)} из {data.total_rows}. "
                   f"Причины: {', '.join(f'{name} ({count})' for name, count in data.problem_counts().items())}.", icon=":material/warning:")
        with st.expander("Отклонённые строки"):
            st.dataframe(data.invalid, hide_index=True, column_config={"source_line": "Строка файла", "problem": "Причина"})
            st.download_button("Скачать отклонённые строки", table_csv(data.invalid), "rejected_crypto.csv", "text/csv")
    for warning in data.warnings:
        st.info(warning, icon=":material/info:")
    paths = find_cross_paths(result.transactions, data.valid, data.owners)
    wallets = set(data.valid["sender_wallet"]) | set(data.valid["receiver_wallet"])
    strip([("Крипто-переводы", number(len(data.valid)), ""), ("Кошельки", number(len(wallets)), ""),
           ("Активы", number(data.valid["asset"].nunique()), ", ".join(sorted(data.valid["asset"].unique())[:4])),
           ("Связи со счетами", number(len(data.owners)), "указаны в файле"), ("Сквозные пути", number(len(paths)), "банк и кошельки")])
    routes, graph, guesses = st.tabs(["Сквозные пути", "Общий граф", "Гипотезы"])
    with routes:
        _path(result, paths)
    with graph, panel("bridge"):
        figure, hidden = bridge_figure(data, paths, result.accounts)
        st.plotly_chart(figure, config=CONFIG, theme=None, key="bridge_figure")
        st.caption("Шестиугольник — кошелёк. Круг, ромб и квадрат — банковский счёт с низким, средним и высоким риском. "
                   "Пунктир — владелец указан в файле, его источник виден при наведении."
                   + (f" Не показано переводов: {hidden}." if hidden else ""))
    with guesses:
        _hypotheses(result, data)
