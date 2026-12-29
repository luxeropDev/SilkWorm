"""What the analyst does with a case: mark it for review, trace its money, ask for a draft."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.analytics.pipeline import Analysis
from core.assistant.briefing import DRAFT_NOTICE, SECTIONS, write_briefing
from core.assistant.client import KEY, MODEL, URL, AssistantError, load_settings
from core.assistant.evidence import build_evidence
from core.network.flow_allocation import MATCH, allocate_account
from core.text import number
from ui.components.elements import prose, strip

ACCOUNT, TRANSACTION = "Счёт", "Транзакция"


def reviews() -> dict[tuple[str, str], str]:
    """(kind, identifier) -> note. Kept for the session only; the journal is saved by downloading it."""
    return st.session_state.setdefault("reviews", {})


def review_control(kind: str, identifier: str, key: str) -> None:
    marked = reviews()
    item = (kind, identifier)
    if item not in marked:
        if st.button("Отметить для проверки", key=f"mark_{key}_{identifier}", icon=":material/flag:"):
            marked[item] = ""
            st.rerun()
        return
    with st.container(horizontal=True, vertical_alignment="bottom"):
        marked[item] = st.text_input("Отмечено для проверки. Заметка", value=marked[item], key=f"note_{key}_{identifier}", max_chars=300,
                                     placeholder="Что проверить")
        if st.button("Снять отметку", key=f"unmark_{key}_{identifier}"):
            del marked[item]
            st.rerun()


def review_table(result: Analysis) -> pd.DataFrame:
    rows = []
    for (kind, identifier), note in reviews().items():
        risk = (result.account_risk if kind == ACCOUNT else result.transaction_risk).get(identifier)
        if risk is not None:
            rows.append({"Что": kind, "Номер": identifier, "Оценка": risk.score, "Причины": " ".join(risk.explanations), "Заметка": note})
    return pd.DataFrame(rows, columns=["Что", "Номер", "Оценка", "Причины", "Заметка"])


def money_trail(result: Analysis, account: str) -> None:
    flow = allocate_account(result.transactions, account, result.links, result.config)
    if not flow.allocations:
        st.caption("Счёт ничего не отправлял в течение 48 часов после поступлений, поэтому сопоставлять нечего.")
        return
    strip([("Получено", number(flow.received), "₸ за весь период"), ("Отправлено", number(flow.sent), "₸ за весь период"),
           ("Из недавних поступлений", number(flow.explained), "₸ отправлено по модели"),
           ("Из других средств", number(sum(flow.unexplained.values())), "₸ источник не виден")])
    table = result.transactions
    st.dataframe(pd.DataFrame([{
        "in": table.at[item.source, "transaction_id"], "from": table.at[item.source, "sender_account"],
        "out": table.at[item.target, "transaction_id"], "to": table.at[item.target, "receiver_account"], "amount": round(item.amount),
        "range": f"{number(item.low)} – {number(item.high)}",
        "gap": (table.at[item.target, "timestamp"] - table.at[item.source, "timestamp"]).total_seconds() / 3600,
        "basis": "сумма и время совпали" if item.basis == MATCH else "пропорционально остатку"} for item in flow.allocations]),
        hide_index=True, column_config={
            "in": "Поступление", "from": "От кого", "out": "Отправка", "to": "Кому", "amount": st.column_config.NumberColumn("Отнесено, ₸", format="localized"),
            "range": "Возможный диапазон, ₸", "gap": st.column_config.NumberColumn("Через, ч", format="%.1f"), "basis": "Основание"})
    st.caption("Деньги на счёте неразличимы, поэтому это модель, а не доказательство. Сначала связываются переводы с похожей суммой, остаток делится "
               "пропорционально поступлениям за 48 часов. Одно поступление не расходуется дважды. Широкий диапазон означает, что источник неоднозначен.")


def assistant(result: Analysis, account: str) -> None:
    try:
        settings = load_settings()
    except AssistantError as error:
        st.info(f"ИИ-ассистент не подключён. {error} Остальные функции работают без него.", icon=":material/smart_toy:")
        prose(f"Чтобы подключить: скопируйте .env.example в .env, укажите {URL}, {MODEL} и {KEY}, затем перезапустите приложение. "
              "Подойдёт любой сервис с форматом OpenAI, в том числе локальная модель без ключа.")
        settings = None
    key = (st.session_state.digest, result.config, account)
    if settings is not None:
        prose(f"Ассистент напишет черновик по рассчитанным признакам. Данные уйдут на {settings.host}, модель {settings.model}. "
              "Номера счетов и транзакций заменены условными обозначениями.")
        if st.button("Составить черновик справки", type="primary", icon=":material/smart_toy:", key=f"ask_{account}"):
            with st.spinner("Модель готовит черновик, это может занять до пяти минут"):
                try:
                    st.session_state.briefing = (key, write_briefing(result, account, settings))
                except AssistantError as error:
                    st.session_state.pop("briefing", None)
                    st.error(str(error), icon=":material/error:")
    saved = st.session_state.get("briefing")
    if saved is not None and saved[0] == key:
        briefing = saved[1]
        st.warning(DRAFT_NOTICE, icon=":material/edit_note:")
        for name, title in SECTIONS.items():
            if briefing.sections[name]:
                st.markdown(f"**{title}**")
                for statement in briefing.sections[name]:
                    source = f" [{', '.join(statement.references)}]" if statement.references else ""
                    prose(statement.text + source)
        note = "Ссылки, крупные суммы и формулировки сверены с расчётом. Смысл предложений автоматически не проверяется."
        if briefing.rejected:
            note += f" Убрано утверждений без подтверждения: {briefing.rejected}."
        st.caption(note)
    with st.expander("Что именно получает модель", icon=":material/visibility:"):
        st.caption("Полный текст запроса с данными. Имена, города, номера счетов и транзакций не передаются.")
        st.code(build_evidence(result, account).to_json(), language="json", height=320)
