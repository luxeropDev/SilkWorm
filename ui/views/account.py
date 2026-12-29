from __future__ import annotations

import streamlit as st

from config.settings import LEVEL_LABELS
from core.analytics.preprocessing import format_amount
from core.export.pdf_report import account_pdf
from core.export.report_generator import account_report
from core.text import counted, day, number, percent, transfers
from ui import state
from ui.charts.figures import CONFIG, transaction_map
from ui.components.case import ACCOUNT, assistant, money_trail, review_control, reviews
from ui.components.elements import account_picker, compact, facts, finding_list, header, no_data, panel, risk_panel, strip, transaction_table
from ui.views.network import draw_neighborhood, legend


def render() -> None:
    header("Анализ счёта", "Всё об одном счёте: риск и его причины, обороты, контрагенты, схемы и история операций.")
    result = state.analysis()
    if result is None:
        return no_data()
    top, action = st.columns([2, 1.15], vertical_alignment="bottom", gap="large")
    with top:
        account = account_picker(result, "account_picker")
    name, note = f"account_{account}".replace("/", "_"), reviews().get((ACCOUNT, account))
    with action.container(horizontal=True, horizontal_alignment="right"):
        # Generated on click, so that switching accounts stays fast.
        st.download_button("Отчёт PDF", lambda: account_pdf(result, account, review=note), f"{name}.pdf", "application/pdf",
                           icon=":material/picture_as_pdf:", type="primary")
        st.download_button("Markdown", lambda: account_report(result, account), f"{name}.md", "text/markdown", icon=":material/download:")
    review_control(ACCOUNT, account, "account")
    row = result.accounts.loc[account]
    table = result.transactions
    history = table[(table["sender_account"] == account) | (table["receiver_account"] == account)].copy()
    outgoing = history["sender_account"] == account
    history["direction"] = outgoing.map({True: "Отправлено", False: "Получено"})
    history["counterparty"] = history["receiver_account"].where(outgoing, history["sender_account"])

    strip([
        ("Входящие переводы", compact(row.incoming_volume), f"₸, {transfers(row.incoming_count)}"),
        ("Исходящие переводы", compact(row.outgoing_volume), f"₸, {transfers(row.outgoing_count)}"),
        ("Контрагенты", number(row.counterparties), "счетов"),
        ("Частота", number(row.transactions_per_day, 1), "переводов в день"),
        ("Период активности", f"{day(row.first_seen)} – {day(row.last_seen)}", ""),
    ])

    left, right = st.columns([1, 1.7], gap="medium")
    with left, panel("account_risk"):
        st.subheader("Оценка риска", anchor=False)
        risk_panel(result.account_risk[account])
        flow = "нет входящих" if not row.incoming_volume else percent(row.outgoing_volume / row.incoming_volume)
        facts([("Отправлено от полученного", flow),
               ("Крупнейший перевод", format_amount(history["amount"].max())),
               ("Возраст при последнем переводе", "не указан" if row.isna()["account_age_days"]
                else counted(int(row.account_age_days), "день", "дня", "дней")),
               ("Сообщество", "нет" if row.isna()["community"] else f"{row.community}")])
    with right, panel("account_graph"):
        st.subheader("Прямые связи", anchor=False)
        legend()
        draw_neighborhood(result, account, steps=1, limit=40, minimum=0, key="account_graph", height=430)
        if st.button("Показать связи на два шага", icon=":material/hub:"):
            state.go("network", account=account)

    with panel("assistant"):
        st.subheader("ИИ-ассистент расследования", anchor=False)
        assistant(result, account)

    findings = result.findings_for(account)
    st.subheader("Обнаруженные схемы", anchor=False)
    if not findings:
        st.caption("Счёт не участвует ни в одной обнаруженной схеме.")
    finding_list(findings, "account", viewing=account)

    with panel("account_activity"):
        st.subheader("Операции по времени", anchor=False)
        st.caption("Закрашенные знаки — отправленные деньги, контурные — полученные")
        st.plotly_chart(transaction_map(history, direction_of=account, height=280), config=CONFIG, theme=None, key=f"activity_{account}")

    transactions, connected, trail = st.tabs([f"Транзакции ({len(history)})", f"Контрагенты ({row.counterparties})", "Движение денег"])
    with trail:
        money_trail(result, account)
    with transactions:
        transaction_table(history.sort_values("timestamp", ascending=False),
                          ["transaction_id", "timestamp", "direction", "counterparty", "amount", "channel", "city", "risk_score", "explanation"],
                          f"history_{account}", height=420)
    with connected:
        pairs = history.pivot_table(index="counterparty", columns="direction", values="amount", aggfunc="sum", fill_value=0)
        pairs = pairs.reindex(columns=["Получено", "Отправлено"], fill_value=0).join(history.groupby("counterparty").size().rename("transfers"))
        pairs = pairs.join(result.accounts[["risk_score", "risk_level"]]).sort_values("risk_score", ascending=False).reset_index()
        pairs["risk_level"] = pairs["risk_level"].map(LEVEL_LABELS)
        st.dataframe(pairs, hide_index=True, column_config={
            "counterparty": "Счёт", "Получено": st.column_config.NumberColumn("Получено от него, ₸", format="localized"),
            "Отправлено": st.column_config.NumberColumn("Отправлено ему, ₸", format="localized"), "transfers": "Переводы",
            "risk_score": "Оценка", "risk_level": "Риск"})
