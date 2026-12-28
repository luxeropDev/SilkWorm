from __future__ import annotations

from dataclasses import replace

import streamlit as st

from config.settings import DEFAULT_CONFIG
from core.analytics.evidence import INDICATOR_LABELS, NEW_ACCOUNT
from core.export.results_exporter import table_csv
from ui import state
from ui.components.elements import header, no_data, transaction_detail, transaction_table

_TABLE = ["risk_score", "risk_level", "transaction_id", "sender_account", "receiver_account", "amount", "timestamp", "explanation"]
_WEIGHTS = {
    "weight_amount": "Unusual amount", "weight_night": "Night activity", "weight_burst": "Rapid sequence",
    "weight_pass_through": "Rapid pass-through", "weight_chain": "Intermediary chain", "weight_circular": "Circular flow",
    "weight_fan_in": "Many-source concentration", "weight_structuring": "Just-below-limit series",
    "weight_new_account": "New account (context)",
}


def _configuration() -> None:
    config = st.session_state.config
    title = "Scoring configuration" + ("" if state.is_default_config() else " (changed)")
    with st.expander(title, icon=":material/tune:"):
        st.caption("A weight is the score an indicator gives alone at full strength. Applying a change rescores every "
                   "transaction, account and export.")
        with st.form("scoring", border=False):
            columns, values = st.columns(3, gap="large"), {}
            for position, (name, label) in enumerate(_WEIGHTS.items()):
                values[name] = columns[position % 3].slider(label, 0, 99, round(getattr(config, name) * 100)) / 100
            night = st.slider("Night window, hours", 0, 12, (config.night_start_hour, config.night_end_hour))
            apply = st.form_submit_button("Apply and rescore", type="primary")
        if apply:
            st.session_state.config = replace(config, **values, night_start_hour=night[0], night_end_hour=night[1])
            st.rerun()
        if not state.is_default_config() and st.button("Restore defaults"):
            st.session_state.config = DEFAULT_CONFIG
            st.rerun()


def render() -> None:
    header("Risk Intelligence", "Transactions ordered by risk, with the evidence behind every score.")
    result = state.analysis()
    if result is None:
        return no_data()
    table = result.transactions.sort_values(["risk_score", "amount", "transaction_id"], ascending=[False, False, True])
    counts = table["risk_level"].value_counts()

    a, b, c = st.columns([1.5, 2, 1.4], vertical_alignment="bottom")
    st.session_state.setdefault("filter_levels", ["High"])
    levels = a.segmented_control("Risk", ["High", "Medium", "Low"], selection_mode="multi", key="filter_levels",
                                 format_func=lambda level: f"{level} {counts.get(level, 0):,}")
    kinds = b.multiselect("Indicator", [k for k in INDICATOR_LABELS if k != NEW_ACCOUNT], key="filter_kinds",
                          format_func=INDICATOR_LABELS.get, placeholder="Any")
    query = c.text_input("Search", key="filter_risk_query", placeholder="Transaction or account ID").strip()

    if levels:
        table = table[table["risk_level"].isin(levels)]
    if kinds:
        table = table[[any(kind in result.transaction_risk[tx].indicators for kind in kinds) for tx in table["transaction_id"]]]
    if query:
        table = table[table[["transaction_id", "sender_account", "receiver_account"]]
                      .apply(lambda column: column.str.contains(query, case=False, regex=False)).any(axis=1)]
    if table.empty:
        st.info("No transaction matches these filters. Add another risk level or clear the indicator filter.")
    else:
        selected = transaction_table(table, _TABLE, "risk_table", height=400)
        with st.container(horizontal=True, vertical_alignment="center"):
            st.download_button("Download this list", table_csv(table), "filtered_transactions.csv", "text/csv", icon=":material/download:")
            st.caption(f"{len(table):,} transactions, {table['amount'].sum():,.0f} KZT. Select a row to see its evidence; "
                       "the first one is shown by default.")
        transaction_detail(result, selected or table["transaction_id"].iloc[0], "risk")
    _configuration()
