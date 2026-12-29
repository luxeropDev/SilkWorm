"""Session state, cached analysis and navigation between views."""

from __future__ import annotations

import hashlib

import streamlit as st

from config.settings import DEFAULT_CONFIG, ORGANIZER_DATASET, ScoringConfig
from core.analytics.pipeline import Analysis, analyze
from core.ingestion.validator import Dataset, ingest

# Results are keyed by the content digest and the full configuration, so a new
# file or a changed weight can never show the previous result.


@st.cache_resource(max_entries=4, show_spinner="Проверяем файл")
def _ingest(digest: str, _content: bytes) -> Dataset:
    return ingest(_content)


@st.cache_resource(max_entries=8, show_spinner="Рассчитываем риск и прослеживаем движение средств")
def _analyze(digest: str, config: ScoringConfig, _dataset: Dataset) -> Analysis:
    return analyze(_dataset.valid, config)


def initialise() -> None:
    state = st.session_state
    state.setdefault("config", DEFAULT_CONFIG)
    if "content" not in state:
        state.content = state.digest = state.source_name = None
        if ORGANIZER_DATASET.is_file():
            set_source(ORGANIZER_DATASET.read_bytes(), ORGANIZER_DATASET.name)


def set_source(content: bytes, name: str) -> Dataset:
    """Validate first; the current dataset stays in place if the new file is unusable."""
    digest = hashlib.sha256(content).hexdigest()
    dataset = _ingest(digest, content)
    if digest != st.session_state.get("digest"):
        st.session_state.pop("account", None)
        st.session_state.pop("finding", None)
        for name in ("reviews", "briefing", "sensitivity"):  # they belong to the previous dataset
            st.session_state.pop(name, None)
        for key in [key for key in st.session_state if str(key).startswith("filter_")]:
            del st.session_state[key]
    st.session_state.update(content=content, digest=digest, source_name=name)
    return dataset


def dataset() -> Dataset | None:
    state = st.session_state
    return _ingest(state.digest, state.content) if state.get("content") else None


def analysis() -> Analysis | None:
    current = dataset()
    return _analyze(st.session_state.digest, st.session_state.config, current) if current else None


def is_organizer_dataset() -> bool:
    """Compared by content: another file may carry the same name."""
    return (ORGANIZER_DATASET.is_file()
            and hashlib.sha256(ORGANIZER_DATASET.read_bytes()).hexdigest() == st.session_state.get("digest"))


def is_default_config() -> bool:
    return st.session_state.config == DEFAULT_CONFIG


def current_account(result: Analysis) -> str:
    account = st.session_state.get("account")
    if account not in result.accounts.index:
        account = result.accounts.index[0]
        st.session_state.account = account
    return account


def go(page: str, *, account: str | None = None, finding: str | None = None) -> None:
    if account is not None:
        st.session_state.account = account
    if finding is not None:
        st.session_state.finding = finding
        st.session_state.network_mode = "flows"
    elif page == "network":
        st.session_state.network_mode = "neighborhood"
    st.switch_page(st.session_state.pages[page])
