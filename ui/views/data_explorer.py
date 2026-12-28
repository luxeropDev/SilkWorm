from __future__ import annotations

import pandas as pd
import streamlit as st

from config.settings import ORGANIZER_DATASET, REQUIRED_COLUMNS
from core.export.results_exporter import table_csv
from core.ingestion.loader import DataFileError
from core.ingestion.statistics import describe
from core.ingestion.validator import Dataset
from ui import state
from ui.components.elements import compact, header, strip, transaction_detail, transaction_table

_TABLE = ["transaction_id", "timestamp", "sender_account", "receiver_account", "amount", "channel", "city",
          "sender_account_age_days", "risk_score"]


def _upload() -> None:
    file = st.file_uploader("Transaction CSV", type=["csv", "txt"],
                            help="Required columns, in any order: " + ", ".join(REQUIRED_COLUMNS))
    if file is not None:
        # Process an upload once; otherwise it would override a later switch to another dataset.
        if file.file_id != st.session_state.get("upload_id"):
            st.session_state.upload_id = file.file_id
            try:
                state.set_source(file.getvalue(), file.name)
                st.session_state.upload_error = None
            except DataFileError as error:
                st.session_state.upload_error = f"{file.name} was not loaded. {error}"
            st.rerun()
    else:
        st.session_state.upload_error = None
    if st.session_state.get("upload_error"):
        st.error(st.session_state.upload_error, icon=":material/error:")
        if state.dataset() is not None:
            st.caption(f"The previous dataset, {st.session_state.source_name}, is still in use.")
    if ORGANIZER_DATASET.is_file() and st.session_state.source_name != ORGANIZER_DATASET.name:
        if st.button("Use the organizer dataset", icon=":material/restart_alt:"):
            state.set_source(ORGANIZER_DATASET.read_bytes(), ORGANIZER_DATASET.name)
            st.session_state.upload_error = None
            st.rerun()


def _validation(data: Dataset) -> None:
    if data.invalid.empty:
        st.success(f"{data.total_rows:,} rows read, all valid.", icon=":material/check_circle:")
    else:
        problems = ", ".join(f"{name} ({count})" for name, count in data.problem_counts().items())
        st.warning(f"{len(data.invalid):,} of {data.total_rows:,} rows rejected and left out of scoring: {problems}. "
                   "See the Rejected rows tab.", icon=":material/warning:")
    for warning in data.warnings:
        st.info(warning, icon=":material/info:")


def _filters(table: pd.DataFrame) -> pd.DataFrame:
    first, last = table["timestamp"].min().date(), table["timestamp"].max().date()
    a, b, c, d = st.columns([2.2, 1.6, 1.3, 1.3])
    query = a.text_input("Search", key="filter_query", placeholder="Transaction or account ID")
    period = b.date_input("Period", (first, last), min_value=first, max_value=last, key="filter_period")
    channels = c.multiselect("Channel", sorted(table["channel"].unique()), key="filter_channel", placeholder="All")
    cities = d.multiselect("City", sorted(table["city"].unique()), key="filter_city", placeholder="All")
    keep = pd.Series(True, index=table.index)
    if query.strip():
        text = query.strip()
        keep &= (table[["transaction_id", "sender_account", "receiver_account"]]
                 .apply(lambda column: column.str.contains(text, case=False, regex=False)).any(axis=1))
    if len(period) == 2:
        keep &= table["timestamp"].dt.date.between(*period)
    if channels:
        keep &= table["channel"].isin(channels)
    if cities:
        keep &= table["city"].isin(cities)
    return table[keep]


def _statistics(table: pd.DataFrame) -> None:
    left, middle, right = st.columns(3, gap="large")
    quantiles = table["amount"].quantile([0, .25, .5, .75, .9, .99, 1])
    left.markdown("**Amount distribution**")
    left.dataframe(pd.DataFrame({"Level": ["Minimum", "25%", "Median", "75%", "90%", "99%", "Maximum"], "Amount, KZT": quantiles.round().astype(int).values}),
                   hide_index=True, column_config={"Amount, KZT": st.column_config.NumberColumn(format="localized")})
    for place, column, title in ((middle, "channel", "By channel"), (right, "city", "By city")):
        grouped = table.groupby(column)["amount"].agg(["size", "sum", "median"]).sort_values("size", ascending=False).reset_index()
        grouped.columns = [column.capitalize(), "Transactions", "Volume, KZT", "Median, KZT"]
        place.markdown(f"**{title}**")
        place.dataframe(grouped, hide_index=True, column_config={
            name: st.column_config.NumberColumn(format="localized") for name in grouped.columns[1:]})


def render() -> None:
    header("Data Explorer", "Load a transaction file, check its quality and look through the records.")
    _upload()
    data = state.dataset()
    if data is None:
        return
    _validation(data)
    stats = describe(data.valid)
    strip([
        ("Transactions", f"{stats.transactions:,}", ""), ("Accounts", f"{stats.accounts:,}", ""),
        ("Volume", compact(stats.volume), "KZT"), ("Average amount", f"{stats.mean_amount:,.0f}", "KZT"),
        ("Median amount", f"{stats.median_amount:,.0f}", "KZT"),
        ("Period", f"{stats.first:%d %b} – {stats.last:%d %b %Y}", ""),
    ])
    result = state.analysis()
    records, rejected, numbers = st.tabs(["Transactions", f"Rejected rows ({len(data.invalid)})", "Statistics"])
    with records:
        table = _filters(result.transactions)
        st.caption(f"{len(table):,} of {len(result.transactions):,} transactions. Click a column to sort, select a row for details.")
        if table.empty:
            st.info("Nothing matches these filters. Widen the period or clear the search.")
        else:
            selected = transaction_table(table, _TABLE, "data_table")
            if selected:
                transaction_detail(result, selected, "data")
    with rejected:
        if data.invalid.empty:
            st.info("Every row passed validation.")
        else:
            st.dataframe(data.invalid, hide_index=True)
            st.download_button("Download rejected rows", table_csv(data.invalid), "rejected_rows.csv", "text/csv", icon=":material/download:")
    with numbers:
        _statistics(result.transactions)
