from __future__ import annotations

import streamlit as st

from config.settings import HIGH_THRESHOLD, ORGANIZER_DATASET, RESULTS_PATH
from core.export.report_generator import account_report, dataset_report
from core.export.results_exporter import build_results, results_csv, table_csv, write_results
from ui import state
from ui.components.elements import account_picker, header, no_data


def _results(result) -> None:
    content = results_csv(result.transactions)
    st.subheader("results.csv", anchor=False)
    st.write(f"{len(result.transactions):,} transactions with the same scores as in this interface. A score of "
             f"{HIGH_THRESHOLD} or more means suspicious: {(result.transactions['risk_score'] >= HIGH_THRESHOLD).sum():,} transactions.")
    if not state.is_default_config():
        st.warning("The scoring configuration was changed, so this file will differ from the default results.", icon=":material/tune:")
    if st.session_state.source_name != ORGANIZER_DATASET.name:
        st.warning(f"The loaded file is {st.session_state.source_name}, not the organizer dataset.", icon=":material/info:")
    current = RESULTS_PATH.read_bytes() if RESULTS_PATH.is_file() else None
    with st.container(horizontal=True):
        st.download_button("Download results.csv", content, "results.csv", "text/csv", type="primary", icon=":material/download:")
        if st.button("Save to project folder", icon=":material/save:", disabled=current == content,
                     help="Replaces results.csv in the project root."):
            try:
                write_results(result.transactions, RESULTS_PATH)
            except OSError as error:
                st.error(f"The file could not be saved: {error.strerror}. Download it instead.")
            else:
                st.rerun()
    st.caption("The copy in the project folder is up to date." if current == content
               else "There is no results.csv in the project folder yet." if current is None
               else "The copy in the project folder has different scores. Save to replace it.")
    with st.expander("Preview"):
        st.dataframe(build_results(result.transactions), hide_index=True, height=300, width=360)


def render() -> None:
    header("Export and Reports", "Take the scores and the reasoning out of SilkWorm.")
    result = state.analysis()
    if result is None:
        return no_data()
    left, right = st.columns(2, gap="large")
    with left:
        _results(result)
        st.subheader("Transactions with explanations", anchor=False)
        levels = st.segmented_control("Risk", ["High", "Medium", "Low"], selection_mode="multi", default=["High", "Medium"], key="export_levels")
        table = result.transactions[result.transactions["risk_level"].isin(levels)]
        st.download_button(f"Download {len(table):,} transactions", table_csv(table), "transactions_explained.csv", "text/csv",
                           disabled=table.empty, icon=":material/download:")
    with right:
        st.subheader("Analytical report", anchor=False)
        st.write("Dataset summary, every detected pattern, high-risk accounts and transactions with reasons.")
        st.download_button("Download report", dataset_report(result, st.session_state.source_name), "silkworm_report.md",
                           "text/markdown", icon=":material/download:")
        st.subheader("Account summary", anchor=False)
        account = account_picker(result, "export_picker")
        st.download_button(f"Download {account}", account_report(result, account), f"account_{account}.md".replace("/", "_"),
                           "text/markdown", icon=":material/download:")
        st.subheader("Account scores", anchor=False)
        st.download_button("Download all accounts", table_csv(result.accounts.reset_index()), "accounts.csv", "text/csv", icon=":material/download:")
