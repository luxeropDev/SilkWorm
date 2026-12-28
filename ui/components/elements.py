"""Reusable pieces of the interface. All dataset text is escaped before it reaches HTML."""

from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st

from core.analytics.evidence import CHAIN, CIRCULAR, INDICATOR_LABELS, Finding
from core.analytics.pipeline import Analysis
from core.analytics.preprocessing import format_amount
from core.analytics.risk_engine import RiskAssessment
from ui import state
from ui.theme import shape_html


def header(title: str, lead: str) -> None:
    st.title(title, anchor=False)
    st.html(f'<p class="sw-lead">{escape(lead)}</p>')


def compact(value: float) -> str:
    for limit, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(value) >= limit:
            return f"{value / limit:,.1f}{suffix}"
    return f"{value:,.0f}"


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
    return f'<span class="sw-level">{shape_html(level)}{escape(level)} risk</span>'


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
        f'<span class="note">not added</span></div><p>{escape(item.text)}</p></li>'
        for item in risk.supporting)
    if not rows:
        rows = f"<li><p>{escape(risk.explanations[0])}</p></li>"
    st.html(f'<div class="sw-score"><b>{risk.score}</b><span class="of">of 100</span>{level_html(risk.level)}</div>'
            f'<ul class="sw-reasons">{rows}</ul>')
    if risk.supporting:
        st.caption("Signals marked “not added” describe the same event as a stronger one, so they do not raise the score.")


def finding_card(finding: Finding, key: str, viewing: str | None = None) -> None:
    """One detected pattern with a way into the investigation. `viewing` is the account already open."""
    with st.container(border=True, key=f"finding_{key}_{finding.finding_id}"):
        st.html(
            f'<div class="sw-finding"><strong>{escape(finding.title)}</strong>'
            f'<div class="meta">{escape(INDICATOR_LABELS[finding.kind])}, {len(finding.transaction_ids)} transactions, '
            f"{escape(format_amount(finding.amount))}, {finding.start:%d %b %H:%M}</div>"
            f"<p>{escape(finding.summary)}</p></div>")
        with st.container(horizontal=True):
            if finding.kind in (CHAIN, CIRCULAR) and st.button(
                    "Trace the flow", key=f"trace_{key}_{finding.finding_id}", icon=":material/route:"):
                state.go("network", finding=finding.finding_id)
            if finding.accounts[0] != viewing and st.button(f"Open {finding.accounts[0]}", key=f"open_{key}_{finding.finding_id}", icon=":material/person_search:"):
                state.go("account", account=finding.accounts[0])


def account_picker(result: Analysis, key: str) -> str:
    """Account selector shared by views; the choice follows the analyst between them."""
    accounts = result.accounts
    st.session_state[key] = state.current_account(result)

    def remember() -> None:
        st.session_state.account = st.session_state[key]

    labels = {name: f"{name}  ·  {score} {level}" for name, score, level in
              zip(accounts.index, accounts["risk_score"], accounts["risk_level"], strict=True)}
    return st.selectbox("Account", accounts.index.tolist(), key=key, on_change=remember, format_func=labels.get,
                        help="Sorted by risk. Type to search.")


_COLUMNS = {
    "risk_score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%d", width="small"),
    "risk_level": st.column_config.TextColumn("Risk", width="small"),
    "transaction_id": st.column_config.TextColumn("ID", width="small"),
    "timestamp": st.column_config.DatetimeColumn("Time", format="YYYY-MM-DD HH:mm"),
    "sender_account": st.column_config.TextColumn("Sender", width="small"),
    "receiver_account": st.column_config.TextColumn("Receiver", width="small"),
    "amount": st.column_config.NumberColumn("Amount, KZT", format="localized"),
    "channel": st.column_config.TextColumn("Channel", width="small"),
    "city": st.column_config.TextColumn("City", width="small"),
    "sender_account_age_days": st.column_config.NumberColumn("Sender age, days"),
    "indicators": st.column_config.TextColumn("Indicators", width="medium"),
    "explanation": st.column_config.TextColumn("Why", width="large"),
    "direction": st.column_config.TextColumn("Direction", width="small"),
    "counterparty": st.column_config.TextColumn("Counterparty"),
}


def transaction_table(table: pd.DataFrame, columns: list[str], key: str, height: int = 430) -> str | None:
    """Virtualised, sortable table. Returns the selected transaction id."""
    shown = table[columns].reset_index(drop=True)
    event = st.dataframe(shown, hide_index=True, height=height if len(shown) > 10 else "content", column_config=_COLUMNS, key=key,
                         on_select="rerun", selection_mode="single-row")
    rows = event.selection.rows
    return shown.at[rows[0], "transaction_id"] if rows and rows[0] < len(shown) else None


def transaction_detail(result: Analysis, transaction_id: str, key: str) -> None:
    row = result.transactions.set_index("transaction_id").loc[transaction_id]
    st.subheader(f"Transaction {transaction_id}", anchor=False)
    left, right = st.columns([1, 1.7], gap="large")
    with left:
        age = "unknown" if pd.isna(row.sender_account_age_days) else f"{row.sender_account_age_days:.0f} days"
        facts([("Amount", format_amount(row.amount)), ("Time", f"{row.timestamp:%Y-%m-%d %H:%M:%S}"),
               ("Route", f"{row.sender_account} → {row.receiver_account}"),
               ("Channel, city", f"{row.channel}, {row.city}"), ("Sender account age", age)])
        with st.container(horizontal=True):
            for account in dict.fromkeys([row.sender_account, row.receiver_account]):
                if st.button(f"Open {account}", key=f"{key}_{account}", icon=":material/person_search:"):
                    state.go("account", account=account)
    with right:
        risk_panel(result.transaction_risk[transaction_id])


def no_data() -> None:
    st.info("No dataset is loaded yet. Upload a transaction CSV to start the analysis.", icon=":material/upload_file:")
    if st.button("Go to Data Explorer", type="primary"):
        state.go("data")
