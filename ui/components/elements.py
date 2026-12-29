"""Reusable pieces of the interface. All dataset text is escaped before it reaches HTML."""

from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st

from config.settings import LEVEL_LABELS
from core.analytics.evidence import CHAIN, CIRCULAR, INDICATOR_LABELS, Finding
from core.analytics.pipeline import Analysis
from core.analytics.preprocessing import format_amount
from core.analytics.risk_engine import RiskAssessment
from core.text import counted, day_time, number, transactions
from ui import state
from ui.theme import ACCENT, shape_html


CHANNEL_LABELS = {"card": "Карта", "web": "Веб", "mobile": "Мобильный", "atm": "Банкомат"}


def channel_label(channel: str) -> str:
    return CHANNEL_LABELS.get(channel, channel)


def header(title: str, lead: str, cover: bool = False) -> None:
    """Large title on the left, one paragraph on the right."""
    with st.container(key="sw_cover" if cover else "sw_header"):
        left, right = st.columns([1.25, 1], gap="large", vertical_alignment="bottom")
        left.title(title, anchor=False)
        right.html(f'<p class="sw-lead">{escape(lead)}</p>')


def panel(name: str):
    """Cream surface for charts, graphs and evidence."""
    return st.container(key=f"panel_{name}")


def prose(text: str) -> None:
    st.html(f'<p class="sw-prose">{escape(text)}</p>')


def compact(value: float) -> str:
    for limit, suffix in ((1e9, "млрд"), (1e6, "млн"), (1e3, "тыс.")):
        if abs(value) >= limit:
            return f"{number(value / limit, 1)}\u00a0{suffix}"
    return number(value)


def strip(items: list[tuple[str, str, str]]) -> None:
    """A row of figures: (label, value, note)."""
    cells = "".join(
        f"<div><dt>{escape(label)}</dt><dd>{escape(value)} <small>{escape(note)}</small></dd></div>"
        for label, value, note in items)
    st.html(f'<dl class="sw-strip">{cells}</dl>')


def facts(items: list[tuple[str, str]]) -> None:
    cells = "".join(f"<dt>{escape(name)}</dt><dd>{escape(str(value))}</dd>" for name, value in items)
    st.html(f'<dl class="sw-facts">{cells}</dl>')


def level_html(level: str) -> str:
    return f'<span class="sw-level">{shape_html(level)}{LEVEL_LABELS[level]} риск</span>'


def risk_panel(risk: RiskAssessment) -> None:
    """Score, level and how each piece of evidence contributed."""
    rows = "".join(
        f'<li><div class="head"><span>{escape(INDICATOR_LABELS[item.indicator])}</span>'
        f"<span>+{item.points:.0f}</span></div>"
        f'<div class="bar"><i style="width:{min(100, item.points):.0f}%"></i></div>'
        f"<p>{escape(item.text)}</p></li>"
        for item in risk.contributions)
    rows += "".join(
        f'<li><div class="head"><span>{escape(INDICATOR_LABELS[item.indicator])}</span>'
        f'<span class="note">не добавлено</span></div><p>{escape(item.text)}</p></li>'
        for item in risk.supporting)
    if not rows:
        rows = f"<li><p>{escape(risk.explanations[0])}</p></li>"
    st.html(f'<div class="sw-score"><b>{risk.score}</b><span class="of">из 100</span>{level_html(risk.level)}</div>'
            f'<ul class="sw-reasons">{rows}</ul>')
    if risk.supporting:
        st.caption("Признаки с пометкой «не добавлено» описывают то же событие, что и более сильный признак, поэтому не повышают оценку.")


def finding_card(finding: Finding, key: str, viewing: str | None = None) -> None:
    """One detected pattern with a way into the investigation. `viewing` is the account already open."""
    with st.container(border=True, key=f"finding_{key}_{finding.finding_id}"):
        st.html(
            f'<div class="sw-finding"><strong>{escape(finding.title)}</strong>'
            f'<div class="meta">{escape(INDICATOR_LABELS[finding.kind])}, {transactions(len(finding.transaction_ids))}, '
            f"{escape(format_amount(finding.amount))}, {day_time(finding.start)}</div>"
            f"<p>{escape(finding.summary)}</p></div>")
        with st.container(horizontal=True):
            if finding.kind in (CHAIN, CIRCULAR) and st.button(
                    "Проследить путь", key=f"trace_{key}_{finding.finding_id}", icon=":material/route:"):
                state.go("network", finding=finding.finding_id)
            if finding.accounts[0] != viewing and st.button(f"Открыть {finding.accounts[0]}", key=f"open_{key}_{finding.finding_id}", icon=":material/person_search:"):
                state.go("account", account=finding.accounts[0])


_FEW, _MANY = 4, 40


def finding_list(findings: list[Finding], key: str, viewing: str | None = None) -> None:
    """Strongest patterns first; dense data can hold thousands, so the page never draws them all."""
    everything = st.session_state.get(f"{key}_all", False)
    for finding in findings[: _MANY if everything else _FEW]:
        finding_card(finding, key, viewing)
    if len(findings) > _FEW:
        shown = min(_MANY, len(findings))
        st.toggle(f"Показать все схемы ({len(findings)})" if shown == len(findings)
                  else f"Показать первые {shown} из {number(len(findings))}; полный список есть в отчёте", key=f"{key}_all")


def account_picker(result: Analysis, key: str) -> str:
    """Account selector shared by views; the choice follows the analyst between them."""
    accounts = result.accounts
    st.session_state[key] = state.current_account(result)

    def remember() -> None:
        st.session_state.account = st.session_state[key]

    labels = {name: f"{name}  ·  {score}, {LEVEL_LABELS[level].lower()} риск" for name, score, level in
              zip(accounts.index, accounts["risk_score"], accounts["risk_level"], strict=True)}
    return st.selectbox("Счёт", accounts.index.tolist(), key=key, on_change=remember, format_func=labels.get,
                        help="Счета отсортированы по риску. Начните вводить номер, чтобы найти нужный.")


_COLUMNS = {
    "risk_score": st.column_config.ProgressColumn("Оценка", min_value=0, max_value=100, format="%d", width="small", color=ACCENT),
    "risk_level": st.column_config.TextColumn("Риск", width="small"),
    "transaction_id": st.column_config.TextColumn("ID", width="small"),
    "timestamp": st.column_config.DatetimeColumn("Время", format="DD.MM.YYYY HH:mm"),
    "sender_account": st.column_config.TextColumn("Отправитель", width="small"),
    "receiver_account": st.column_config.TextColumn("Получатель", width="small"),
    "amount": st.column_config.NumberColumn("Сумма, ₸", format="localized"),
    "channel": st.column_config.TextColumn("Канал", width="small"),
    "city": st.column_config.TextColumn("Город", width="small"),
    "sender_account_age_days": st.column_config.NumberColumn("Возраст счёта, дней"),
    "indicators": st.column_config.TextColumn("Индикаторы", width="medium"),
    "explanation": st.column_config.TextColumn("Объяснение", width="large"),
    "ml_percentile": st.column_config.NumberColumn("Необычность", format="%d", width="small",
                                                   help="Модель считает операцию необычнее такого процента операций набора. На оценку это не влияет."),
    "direction": st.column_config.TextColumn("Направление", width="small"),
    "counterparty": st.column_config.TextColumn("Контрагент"),
}


def transaction_table(table: pd.DataFrame, columns: list[str], key: str, height: int = 430) -> str | None:
    """Virtualised, sortable table. Returns the selected transaction id."""
    shown = table[columns].reset_index(drop=True)
    if "risk_level" in shown:
        shown["risk_level"] = shown["risk_level"].map(LEVEL_LABELS)
    if "channel" in shown:
        shown["channel"] = shown["channel"].map(channel_label)
    event = st.dataframe(shown, hide_index=True, height=height if len(shown) > 10 else "content", column_config=_COLUMNS, key=key,
                         on_select="rerun", selection_mode="single-row")
    rows = event.selection.rows
    return shown.at[rows[0], "transaction_id"] if rows and rows[0] < len(shown) else None


def transaction_detail(result: Analysis, transaction_id: str, key: str) -> None:
    row = result.transactions.set_index("transaction_id").loc[transaction_id]
    with panel(f"detail_{key}"):
        st.subheader(f"Транзакция {transaction_id}", anchor=False)
        left, right = st.columns([1, 1.7], gap="large")
    with left:
        age = "не указан" if pd.isna(row.sender_account_age_days) else counted(int(row.sender_account_age_days), "день", "дня", "дней")
        facts([("Сумма", format_amount(row.amount)), ("Время", f"{row.timestamp:%d.%m.%Y %H:%M:%S}"),
               ("Направление", f"{row.sender_account} → {row.receiver_account}"),
               ("Канал, город", f"{channel_label(row.channel)}, {row.city}"), ("Возраст счёта отправителя", age)])
        with st.container(horizontal=True):
            for account in dict.fromkeys([row.sender_account, row.receiver_account]):
                if st.button(f"Открыть {account}", key=f"{key}_{account}", icon=":material/person_search:"):
                    state.go("account", account=account)
    with right:
        risk_panel(result.transaction_risk[transaction_id])
        model_opinion(row)


def model_opinion(row: pd.Series) -> None:
    """The second opinion is kept visually apart from the score."""
    if pd.isna(row.ml_percentile):
        return
    text = f"Второе мнение, модель Isolation Forest: необычнее {int(row.ml_percentile)} % операций набора."
    if row.ml_percentile >= 90 and row.ml_reasons:
        text += f" Сильнее всего отличаются: {row.ml_reasons}."
    st.caption(text)


def no_data() -> None:
    st.info("Набор данных ещё не загружен. Загрузите CSV с транзакциями, чтобы начать анализ.", icon=":material/upload_file:")
    if st.button("Загрузить данные", type="primary"):
        state.go("data")
