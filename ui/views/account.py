from __future__ import annotations

import streamlit as st

from core.analytics.preprocessing import format_amount
from core.export.report_generator import account_report
from ui import state
from ui.charts.figures import CONFIG, transaction_map
from ui.components.elements import account_picker, compact, facts, finding_card, header, no_data, risk_panel, strip, transaction_table
from ui.views.network import draw_neighborhood, legend


def render() -> None:
    header("Account Investigation", "Everything known about one account: risk, activity, counterparties and patterns.")
    result = state.analysis()
    if result is None:
        return no_data()
    top, action = st.columns([3, 1], vertical_alignment="bottom")
    with top:
        account = account_picker(result, "account_picker")
    action.download_button("Download summary", account_report(result, account), f"account_{account}.md".replace("/", "_"),
                           "text/markdown", icon=":material/download:", width="stretch")
    row = result.accounts.loc[account]
    table = result.transactions
    history = table[(table["sender_account"] == account) | (table["receiver_account"] == account)].copy()
    outgoing = history["sender_account"] == account
    history["direction"] = outgoing.map({True: "Sent", False: "Received"})
    history["counterparty"] = history["receiver_account"].where(outgoing, history["sender_account"])

    strip([
        ("Received", compact(row.incoming_volume), f"KZT, {row.incoming_count} transfers"),
        ("Sent", compact(row.outgoing_volume), f"KZT, {row.outgoing_count} transfers"),
        ("Counterparties", f"{row.counterparties}", ""),
        ("Transfers per day", f"{row.transactions_per_day:.1f}", ""),
        ("Active", f"{row.first_seen:%d %b} – {row.last_seen:%d %b}", ""),
    ])

    left, right = st.columns([1, 1.7], gap="large")
    with left:
        st.subheader("Risk", anchor=False)
        risk_panel(result.account_risk[account])
        flow = "not applicable" if not row.incoming_volume else f"{row.outgoing_volume / row.incoming_volume:.0%}"
        facts([("Sent as share of received", flow),
               ("Largest transfer", format_amount(history["amount"].max())),
               ("Age at last transfer", "unknown" if row.isna()["account_age_days"] else f"{row.account_age_days:.0f} days"),
               ("Community", "none" if row.isna()["community"] else f"{row.community}")])
    with right:
        st.subheader("Direct connections", anchor=False)
        legend()
        draw_neighborhood(result, account, steps=1, limit=40, minimum=0, key="account_graph", height=430)
        if st.button("Explore two steps out", icon=":material/hub:"):
            state.go("network", account=account)

    findings = result.findings_for(account)
    st.subheader("Detected patterns", anchor=False)
    if not findings:
        st.caption("This account does not take part in any detected pattern.")
    for finding in findings:
        finding_card(finding, "account", viewing=account)

    st.subheader("Activity", anchor=False)
    st.caption("Filled marks are money sent, outlined marks are money received")
    st.plotly_chart(transaction_map(history, direction_of=account, height=280), config=CONFIG, theme=None, key=f"activity_{account}")

    transactions, connected = st.tabs([f"Transactions ({len(history)})", f"Connected accounts ({row.counterparties})"])
    with transactions:
        transaction_table(history.sort_values("timestamp", ascending=False),
                          ["transaction_id", "timestamp", "direction", "counterparty", "amount", "channel", "city", "risk_score", "explanation"],
                          f"history_{account}", height=420)
    with connected:
        pairs = history.pivot_table(index="counterparty", columns="direction", values="amount", aggfunc="sum", fill_value=0)
        pairs = pairs.reindex(columns=["Received", "Sent"], fill_value=0).join(history.groupby("counterparty").size().rename("transfers"))
        pairs = pairs.join(result.accounts[["risk_score", "risk_level"]]).sort_values("risk_score", ascending=False).reset_index()
        st.dataframe(pairs, hide_index=True, column_config={
            "counterparty": "Account", "Received": st.column_config.NumberColumn("Received from, KZT", format="localized"),
            "Sent": st.column_config.NumberColumn("Sent to, KZT", format="localized"), "transfers": "Transfers",
            "risk_score": "Score", "risk_level": "Risk"})
