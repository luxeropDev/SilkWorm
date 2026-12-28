from __future__ import annotations

import pandas as pd
import streamlit as st

from core.analytics.evidence import CHAIN, CIRCULAR, INDICATOR_LABELS, NEW_ACCOUNT
from core.analytics.pipeline import Analysis
from ui import state
from ui.charts.figures import CONFIG, indicator_bars, score_histogram, transaction_map
from ui.components.elements import compact, finding_card, header, no_data, strip

_SHOWN = 4


def _summary(result: Analysis) -> str:
    table = result.transactions
    high = table[table["risk_level"] == "High"]
    if high.empty:
        return "No transaction reached the high-risk band. Medium scores in Risk Intelligence are the next place to look."
    share, volume = len(high) / len(table), high["amount"].sum() / table["amount"].sum()
    text = f"{share:.0%} of transactions are high risk and they carry {volume:.0%} of the money moved."
    in_patterns = high["transaction_id"].isin({tx for finding in result.findings for tx in finding.transaction_ids}).mean()
    if in_patterns >= 0.5:
        text += (f" {in_patterns:.0%} of them belong to {len(result.findings)} detected patterns, so reviewing patterns is "
                 "quicker than reviewing single transfers.")
    return text


def render() -> None:
    result = state.analysis()
    if result is None:
        header("Overview", "Follow the money. Reveal the network. Protect the people.")
        return no_data()
    header("Overview", _summary(result))
    table, accounts = result.transactions, result.accounts
    flows = sum(finding.kind in (CHAIN, CIRCULAR) for finding in result.findings)
    strip([
        ("Transactions analysed", f"{len(table):,}", ""), ("Accounts", f"{len(accounts):,}", ""),
        ("Volume", compact(table["amount"].sum()), "KZT"),
        ("High-risk transactions", f"{(table['risk_level'] == 'High').sum():,}", ""),
        ("High-risk accounts", f"{(accounts['risk_level'] == 'High').sum():,}", ""),
        ("Intermediary flows", f"{flows:,}", "chains and loops"),
    ])
    st.subheader("Transactions by time and amount", anchor=False)
    st.plotly_chart(transaction_map(table), config=CONFIG, theme=None, key="overview_map")

    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("Patterns to review first", anchor=False)
        if not result.findings:
            st.info("No multi-transaction pattern was found in this dataset.")
        everything = st.session_state.get("overview_all", False)
        for finding in result.findings[: None if everything else _SHOWN]:
            finding_card(finding, "overview")
        if len(result.findings) > _SHOWN:
            st.toggle(f"Show all {len(result.findings)} patterns", key="overview_all")
    with right:
        st.subheader("Score distribution", anchor=False)
        st.caption("Transactions per score band, logarithmic height")
        st.plotly_chart(score_histogram(table["risk_score"]), config=CONFIG, theme=None, key="overview_scores")
        st.subheader("What triggered the scores", anchor=False)
        st.caption("Transactions on which each indicator was observed")
        counts = pd.Series({
            label: sum(name in risk.indicators for risk in result.transaction_risk.values())
            for name, label in INDICATOR_LABELS.items() if name != NEW_ACCOUNT})
        st.plotly_chart(indicator_bars(counts), config=CONFIG, theme=None, key="overview_indicators")
