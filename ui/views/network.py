from __future__ import annotations

from html import escape

import streamlit as st

from core.analytics.evidence import CHAIN, CIRCULAR
from core.analytics.pipeline import Analysis
from core.network.network_analysis import explore, network_facts
from ui import state
from ui.charts.figures import CONFIG
from ui.charts.network_view import EDGE_STYLE, flow_figure, neighborhood_figure
from ui.components.elements import account_picker, header, no_data, risk_panel, transaction_table
from ui.theme import shape_html

_MODES = ["Neighbourhood", "Detected flows", "Communities"]


def legend() -> None:
    nodes = "".join(f"<span>{shape_html(level)}{level} risk account</span>" for level in ("High", "Medium", "Low"))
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
    steps = b.segmented_control("Distance", [1, 2], default=2, required=True, key="network_steps",
                                format_func=lambda n: f"{n} step{'s' if n > 1 else ''}")
    limit = c.slider("Accounts shown", 10, 80, 40, 5, key="network_limit")
    minimum = d.slider("Minimum transfer score", 0, 100, 0, 5, key="network_minimum",
                       help="Hide connections whose transfers all score below this value.")
    left, right = st.columns([2.6, 1], gap="large")
    with left:
        legend()
        area = draw_neighborhood(result, account, steps=steps, limit=limit, minimum=minimum, key="graph")
        note = f"{len(area.distance)} accounts, {area.graph.number_of_edges()} transfers. Click an account to centre on it."
        if steps == 2:
            note += " Ordinary transfers between outer accounts are left out for clarity."
        if area.hidden:
            note += f" {area.hidden} lower-risk accounts within reach are not drawn; raise the limit to see more."
        if len(area.distance) == 1:
            note = "No connection passes the current filter. Lower the minimum transfer score."
        st.caption(note)
    with right:
        st.subheader(account, anchor=False)
        risk_panel(result.account_risk[account])
        if st.button("Open account profile", type="primary", icon=":material/person_search:"):
            state.go("account", account=account)


def _flows(result: Analysis) -> None:
    flows = {finding.finding_id: finding for finding in result.findings if finding.kind in (CIRCULAR, CHAIN)}
    if not flows:
        st.info("No intermediary chain or circular flow was found. The detector needs at least three transfers in time "
                "order that keep most of the amount.")
        return
    if st.session_state.get("finding") not in flows:
        st.session_state.finding = next(iter(flows))
    st.session_state.flow_picker = st.session_state.finding

    def remember() -> None:
        st.session_state.finding = st.session_state.flow_picker

    chosen = st.selectbox("Detected flow", list(flows), key="flow_picker", on_change=remember,
                          format_func=lambda key: ("Circular: " if flows[key].kind == CIRCULAR else "Chain: ") + flows[key].title)
    finding = flows[chosen]
    steps = result.transactions[result.transactions["transaction_id"].isin(finding.transaction_ids)]
    st.plotly_chart(flow_figure(steps, result.accounts), config=CONFIG, theme=None, key=f"flow_{chosen}")
    left, right = st.columns([1, 1.6], gap="large")
    with left:
        st.subheader("Why this is worth a look", anchor=False)
        st.write(finding.summary)
        if finding.kind == CIRCULAR:
            st.write("The money left an account, passed through others in time order and came back almost whole. Ordinary "
                     "payments rarely do this; it can indicate turnover created for show.")
        else:
            st.write("Each account passed nearly everything on soon after receiving it. Intermediaries that keep nothing "
                     "can be a way to distance money from its origin.")
        st.caption("The first account may be a victim, and legitimate settlements between related companies can look similar.")
        with st.container(horizontal=True):
            for account in finding.accounts:
                if st.button(account, key=f"flow_{chosen}_{account}"):
                    state.go("account", account=account)
    with right:
        transaction_table(steps, ["transaction_id", "timestamp", "sender_account", "receiver_account", "amount", "channel", "risk_score"],
                          f"flow_table_{chosen}")


def _communities(result: Analysis) -> None:
    facts = network_facts(result.graph)
    st.write(f"{facts['accounts']:,} accounts and {facts['transfers']:,} transfers form {facts['components']} separate "
             "part" + ("s" if facts["components"] > 1 else "") + " of the network. Louvain clustering groups accounts that "
             "mostly deal with each other. A community is context, not a risk signal.")
    accounts = result.accounts.dropna(subset=["community"]).reset_index()
    table = accounts.groupby("community").agg(
        accounts=("account", "size"), high=("risk_level", lambda levels: int((levels == "High").sum())),
        average=("risk_score", "mean"), top=("account", lambda names: ", ".join(names.head(5)))).reset_index()
    table = table.sort_values(["high", "average"], ascending=False).reset_index(drop=True)
    event = st.dataframe(table, hide_index=True, on_select="rerun", selection_mode="single-row", key="community_table", column_config={
        "community": "Community", "accounts": "Accounts", "high": "High-risk accounts",
        "average": st.column_config.NumberColumn("Average score", format="%.0f"),
        "top": st.column_config.TextColumn("Riskiest members", width="large")})
    if event.selection.rows and event.selection.rows[0] < len(table):
        number = table.at[event.selection.rows[0], "community"]
        st.subheader(f"Members of community {number}", anchor=False)
        members = accounts[accounts["community"] == number]
        st.dataframe(members[["account", "risk_score", "risk_level", "indicators", "incoming_volume", "outgoing_volume"]], hide_index=True,
                     column_config={"account": "Account", "risk_score": "Score", "risk_level": "Risk", "indicators": "Indicators",
                                    "incoming_volume": st.column_config.NumberColumn("Received, KZT", format="localized"),
                                    "outgoing_volume": st.column_config.NumberColumn("Sent, KZT", format="localized")})
    else:
        st.caption("Select a community to list its members.")


def render() -> None:
    header("Network Investigation", "See who an account deals with, and follow money that moves through intermediaries.")
    result = state.analysis()
    if result is None:
        return no_data()
    st.session_state.setdefault("network_mode", _MODES[0])
    st.session_state.network_view = st.session_state.network_mode

    def remember() -> None:
        st.session_state.network_mode = st.session_state.network_view

    mode = st.segmented_control("View", _MODES, key="network_view", required=True, on_change=remember, label_visibility="collapsed")
    {"Neighbourhood": _neighborhood, "Detected flows": _flows, "Communities": _communities}[mode](result)
