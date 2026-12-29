from __future__ import annotations

import streamlit as st

from config.settings import HIGH_THRESHOLD, LEVEL_LABELS, RESULTS_PATH
from core.export.pdf_report import account_pdf
from core.export.report_generator import account_report, dataset_report
from core.export.results_exporter import build_results, results_csv, table_csv, write_results
from core.text import number, transactions
from ui import state
from ui.components.case import ACCOUNT, review_table, reviews
from ui.components.elements import account_picker, header, no_data, panel, prose


def _results(result) -> None:
    content = results_csv(result.transactions)
    st.subheader("results.csv", anchor=False)
    suspicious = int((result.transactions["risk_score"] >= HIGH_THRESHOLD).sum())
    prose(f"{transactions(len(result.transactions))} с теми же оценками, что и в интерфейсе. Оценка {HIGH_THRESHOLD} и выше "
          f"означает подозрительную транзакцию, таких {number(suspicious)}.")
    if not state.is_default_config():
        st.warning("Параметры оценки изменены, поэтому файл будет отличаться от стандартного результата.", icon=":material/tune:")
    if not state.is_organizer_dataset():
        st.warning("Загружен другой файл, а не набор организаторов. Для сдачи нужен результат по набору организаторов.", icon=":material/info:")
    current = RESULTS_PATH.read_bytes() if RESULTS_PATH.is_file() else None
    with st.container(horizontal=True):
        st.download_button("Скачать results.csv", content, "results.csv", "text/csv", type="primary", icon=":material/download:")
        if st.button("Сохранить в папку проекта", icon=":material/save:", disabled=current == content,
                     help="Заменяет results.csv в корне проекта."):
            try:
                write_results(result.transactions, RESULTS_PATH)
            except OSError:
                st.error("Не удалось сохранить файл: нет доступа или закончилось место. Скачайте его кнопкой слева.")
            else:
                st.rerun()
    st.caption("Файл в папке проекта совпадает с текущим расчётом." if current == content
               else "В папке проекта ещё нет results.csv." if current is None
               else "В папке проекта другие оценки. Сохраните файл, чтобы их заменить.")
    with st.expander("Предпросмотр"):
        st.dataframe(build_results(result.transactions), hide_index=True, height=300, width=360)


def render() -> None:
    header("Экспорт и отчёты", "Файл results.csv для сдачи, выборки транзакций с объяснениями и готовые отчёты для проверки.")
    result = state.analysis()
    if result is None:
        return no_data()
    left, right = st.columns(2, gap="medium")
    with left:
        with panel("results"):
            _results(result)
    with left, panel("explained"):
        st.subheader("Транзакции с объяснениями", anchor=False)
        levels = st.segmented_control("Уровень риска", ["High", "Medium", "Low"], selection_mode="multi", default=["High", "Medium"], key="export_levels",
                                      format_func=LEVEL_LABELS.get)
        table = result.transactions[result.transactions["risk_level"].isin(levels)]
        st.download_button(f"Скачать: {transactions(len(table))}", table_csv(table), "transactions_explained.csv", "text/csv",
                           disabled=table.empty, icon=":material/download:")
    with right, panel("report"):
        st.subheader("Аналитический отчёт", anchor=False)
        prose("Сводка по набору, все обнаруженные схемы, счета и транзакции с высоким риском и причинами. Формат Markdown.")
        st.download_button("Скачать отчёт", dataset_report(result, st.session_state.source_name), "silkworm_report.md",
                           "text/markdown", icon=":material/download:")
    with right, panel("account_report"):
        st.subheader("Сводка по счёту", anchor=False)
        account = account_picker(result, "export_picker")
        name, note = f"account_{account}".replace("/", "_"), reviews().get((ACCOUNT, account))
        with st.container(horizontal=True):
            st.download_button("Отчёт PDF", lambda: account_pdf(result, account, review=note), f"{name}.pdf", "application/pdf", icon=":material/picture_as_pdf:")
            st.download_button("Markdown", lambda: account_report(result, account), f"{name}.md", "text/markdown", icon=":material/download:")
    with right, panel("accounts"):
        st.subheader("Оценки всех счетов", anchor=False)
        prose("Оценка, уровень, индикаторы, обороты и контрагенты каждого счёта. Формат CSV.")
        st.download_button("Скачать все счета", table_csv(result.accounts.reset_index()), "accounts.csv", "text/csv", icon=":material/download:")
    with left, panel("journal"):
        st.subheader("Отмеченные для проверки", anchor=False)
        journal = review_table(result)
        if journal.empty:
            prose("Пока ничего не отмечено. Кнопка «Отметить для проверки» есть у каждого счёта и транзакции.")
        else:
            st.dataframe(journal, hide_index=True)
            st.download_button("Скачать журнал", table_csv(journal), "review_journal.csv", "text/csv", icon=":material/download:")
        st.caption("Журнал хранится до закрытия вкладки. Скачайте его, чтобы сохранить.")
