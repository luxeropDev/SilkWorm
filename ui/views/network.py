from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st

from config.settings import LEVEL_LABELS
from core.analytics.evidence import CHAIN, CIRCULAR
from core.analytics.pipeline import Analysis
from core.network.network_analysis import describe_communities, explore, network_facts
from core.text import counted, number, plural, transfers
from ui import state
from ui.charts.figures import CONFIG
from ui.charts.network_view import EDGE_STYLE, community_figure, flow_figure, neighborhood_figure
from ui.components.elements import account_picker, header, no_data, panel, prose, risk_panel, transaction_table
from ui.theme import shape_html
from ui.views.crypto import render_bridge

_MODES = {"neighborhood": "Окружение счёта", "flows": "Цепочки и циклы", "communities": "Сообщества", "bridge": "Банк и кошельки"}
_MAX_MEMBERS = 45


def legend() -> None:
    nodes = "".join(f"<span>{shape_html(level)}{LEVEL_LABELS[level]} риск счёта</span>" for level in ("High", "Medium", "Low"))
    edges = "".join(
        f'<span><i class="sw-edge" style="border-top:{width * 1.5:.0f}px solid {color}"></i>{escape(kind)}</span>' for kind, (color, width) in EDGE_STYLE.items())
    st.html(f'<div class="sw-key">{nodes}{edges}</div>')


def draw_neighborhood(result: Analysis, account: str, *, steps: int, limit: int, minimum: int, key: str, height: int = 620):
    """Draw the graph; clicking an account makes it the new centre."""
    area = explore(result.graph, account, steps=steps, max_nodes=limit, min_score=minimum)
    patterns = {tx for finding in result.findings for tx in finding.transaction_ids}
    event = st.plotly_chart(neighborhood_figure(area, result.accounts, patterns, height), config=CONFIG, theme=None,
                            key=f"{key}_{account}_{steps}_{limit}_{minimum}", on_select="rerun", selection_mode="points")
    for point in event.selection.points:
        target = point.get("customdata")
        target = target[0] if isinstance(target, list) else target
        if target in result.accounts.index and target != account:
            st.session_state.account = target
            st.rerun()
    return area


def _neighborhood(result: Analysis) -> None:
    a, b, c, d = st.columns([1.6, 1, 1.4, 1.4], gap="large", vertical_alignment="bottom")
    with a:
        account = account_picker(result, "network_picker")
    steps = b.segmented_control("Глубина", [1, 2], default=2, required=True, key="network_steps",
                                format_func=lambda n: counted(n, "шаг", "шага", "шагов"))
    limit = c.slider("Счетов на графе", 10, 80, 40, 5, key="network_limit")
    minimum = d.slider("Минимальная оценка перевода", 0, 100, 0, 5, key="network_minimum",
                       help="Скрывает связи, в которых все переводы оценены ниже этого значения.")
    left, right = st.columns([2.6, 1], gap="medium")
    with left, panel("graph"):
        legend()
        area = draw_neighborhood(result, account, steps=steps, limit=limit, minimum=minimum, key="graph")
        note = f"{counted(len(area.distance), 'счёт', 'счёта', 'счетов')}, {transfers(area.graph.number_of_edges())}. Нажмите на счёт, чтобы поставить его в центр."
        if steps == 2:
            note += " Обычные переводы между внешними счетами скрыты, чтобы не мешать чтению."
        if area.hidden:
            note += f" Не показано счетов с меньшим риском: {number(area.hidden)}. Увеличьте предел, чтобы увидеть больше."
        if len(area.distance) == 1:
            note = "Ни одна связь не проходит фильтр. Уменьшите минимальную оценку перевода."
        st.caption(note)
    with right, panel("graph_account"):
        st.subheader(account, anchor=False)
        risk_panel(result.account_risk[account])
        if st.button("Открыть профиль счёта", type="primary", icon=":material/person_search:"):
            state.go("account", account=account)


def _flows(result: Analysis) -> None:
    flows = {finding.finding_id: finding for finding in result.findings if finding.kind in (CIRCULAR, CHAIN)}
    if not flows:
        st.info("Цепочек посредников и циклов не найдено. Нужны хотя бы три последовательных перевода, "
                "которые сохраняют большую часть суммы.")
        return
    if st.session_state.get("finding") not in flows:
        st.session_state.finding = next(iter(flows))
    st.session_state.flow_picker = st.session_state.finding

    def remember() -> None:
        st.session_state.finding = st.session_state.flow_picker

    chosen = st.selectbox("Обнаруженный поток", list(flows), key="flow_picker", on_change=remember,
                          format_func=lambda key: ("Цикл: " if flows[key].kind == CIRCULAR else "Цепочка: ") + flows[key].title)
    finding = flows[chosen]
    steps = result.transactions[result.transactions["transaction_id"].isin(finding.transaction_ids)]
    with panel("flow"):
        st.plotly_chart(flow_figure(steps, result.accounts), config=CONFIG, theme=None, key=f"flow_{chosen}")
    left, right = st.columns([1, 1.6], gap="medium")
    with left, panel("flow_reason"):
        st.subheader("Почему это стоит проверить", anchor=False)
        prose(finding.summary)
        if finding.kind == CIRCULAR:
            prose("Деньги ушли со счёта, по очереди прошли через другие и вернулись почти целиком. Обычные платежи так "
                  "устроены редко; это может указывать на искусственный оборот.")
        else:
            prose("Каждый счёт вскоре после получения отправил почти всё дальше. Посредники, которые почти ничего не оставляют "
                  "себе, могут скрывать происхождение денег.")
        st.caption("Первый счёт может принадлежать пострадавшему. Похоже выглядят и законные расчёты между связанными компаниями.")
        with st.container(horizontal=True):
            for account in finding.accounts:
                if st.button(account, key=f"flow_{chosen}_{account}"):
                    state.go("account", account=account)
    with right:
        transaction_table(steps, ["transaction_id", "timestamp", "sender_account", "receiver_account", "amount", "channel", "risk_score"],
                          f"flow_table_{chosen}")


def _communities(result: Analysis) -> None:
    facts = network_facts(result.graph)
    parts = facts["components"]
    shape = "все счета связаны между собой" if parts == 1 else (
        f"сеть распадается на {number(parts)} {plural(parts, 'отдельную часть', 'отдельные части', 'отдельных частей')}")
    prose(f"В сети {counted(facts['accounts'], 'счёт', 'счёта', 'счетов')} и {transfers(facts['transfers'])}, {shape}. Алгоритм Louvain объединяет "
          "счета, которые чаще работают друг с другом. Сообщество — это контекст: принадлежность к нему не признак нарушения и не меняет оценку.")
    groups = describe_communities(result.transactions, result.accounts)
    if not groups:
        st.info("Сообществ нет: в наборе нет переводов между разными счетами.")
        return
    table = pd.DataFrame([{"number": item.number, "accounts": len(item.accounts), "high": item.high, "average": item.average, "share": 100 * item.share,
                           "internal": item.internal, "external": item.external, "volume": item.volume, "top": ", ".join(item.accounts[:5])} for item in groups])
    event = st.dataframe(table, hide_index=True, on_select="rerun", selection_mode="single-row", key="community_table", height=300, column_config={
        "number": "№", "accounts": "Счета", "high": "С высоким риском", "average": st.column_config.NumberColumn("Средняя оценка", format="%.0f"),
        "share": st.column_config.NumberColumn("Рискованный объём", format="%.0f %%", help="Доля внутреннего объёма в транзакциях с высоким риском"),
        "internal": "Внутренние переводы", "external": "Внешние переводы", "volume": st.column_config.NumberColumn("Внутренний объём, ₸", format="localized"),
        "top": st.column_config.TextColumn("Счета с наибольшей оценкой", width="large")})
    rows = event.selection.rows
    chosen = groups[rows[0] if rows and rows[0] < len(groups) else 0]
    if not rows:
        st.caption("Показано сообщество с наибольшим числом рискованных счетов. Выберите строку, чтобы открыть другое.")
    members = list(chosen.accounts[:_MAX_MEMBERS])
    left, right = st.columns([1.5, 1], gap="medium")
    with left, panel("community"):
        st.subheader(f"Сообщество {chosen.number}", anchor=False)
        legend()
        patterns = {tx for finding in result.findings for tx in finding.transaction_ids}
        st.plotly_chart(community_figure(result.graph, members, result.accounts, patterns), config=CONFIG, theme=None, key=f"community_{chosen.number}")
        if len(chosen.accounts) > len(members):
            st.caption(f"Показаны {len(members)} счетов с наибольшей оценкой из {len(chosen.accounts)}.")
    with right:
        shown = result.accounts.loc[list(chosen.accounts), ["risk_score", "risk_level", "indicators", "incoming_volume", "outgoing_volume"]].reset_index()
        shown["risk_level"] = shown["risk_level"].map(LEVEL_LABELS)
        picked = st.dataframe(shown, hide_index=True, height=480, on_select="rerun", selection_mode="single-row", key=f"members_{chosen.number}", column_config={
            "account": "Счёт", "risk_score": "Оценка", "risk_level": "Риск", "indicators": "Индикаторы",
            "incoming_volume": st.column_config.NumberColumn("Получено, ₸", format="localized"),
            "outgoing_volume": st.column_config.NumberColumn("Отправлено, ₸", format="localized")})
        if picked.selection.rows and picked.selection.rows[0] < len(shown):
            state.go("account", account=shown.at[picked.selection.rows[0], "account"])
        st.caption("Выберите счёт, чтобы открыть его профиль.")


def render() -> None:
    header("Исследование связей", "С кем работает счёт и как деньги движутся через посредников.")
    result = state.analysis()
    if result is None:
        return no_data()
    st.session_state.setdefault("network_mode", "neighborhood")
    st.session_state.network_view = st.session_state.network_mode

    def remember() -> None:
        st.session_state.network_mode = st.session_state.network_view

    mode = st.segmented_control("Режим", list(_MODES), format_func=_MODES.get, key="network_view", required=True, on_change=remember, label_visibility="collapsed")
    {"neighborhood": _neighborhood, "flows": _flows, "communities": _communities, "bridge": render_bridge}[mode](result)
