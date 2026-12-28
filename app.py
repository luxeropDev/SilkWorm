"""SilkWorm: explainable transaction intelligence. Run with `streamlit run app.py`."""

from __future__ import annotations

from html import escape

import streamlit as st

from config.settings import DISCLAIMER, PROJECT_ROOT
from ui import state
from ui.theme import apply_theme
from ui.views import account, data_explorer, export, network, overview, risk_intelligence

st.set_page_config(page_title="SilkWorm", page_icon=str(PROJECT_ROOT / "static" / "mark.svg"), layout="wide")
apply_theme()
state.initialise()

pages = {
    "overview": st.Page(overview.render, title="Overview", icon=":material/dashboard:", default=True),
    "data": st.Page(data_explorer.render, title="Data Explorer", icon=":material/table_view:", url_path="data"),
    "risk": st.Page(risk_intelligence.render, title="Risk Intelligence", icon=":material/policy:", url_path="risk"),
    "network": st.Page(network.render, title="Network Investigation", icon=":material/hub:", url_path="network"),
    "account": st.Page(account.render, title="Account Investigation", icon=":material/person_search:", url_path="account"),
    "export": st.Page(export.render, title="Export and Reports", icon=":material/ios_share:", url_path="export"),
}
st.session_state.pages = pages
page = st.navigation(list(pages.values()))
st.logo(str(PROJECT_ROOT / "static" / "logo.svg"), size="large", icon_image=str(PROJECT_ROOT / "static" / "mark.svg"))

page.run()

with st.sidebar:
    current = state.dataset()
    if current is not None:
        scoring = "default scoring" if state.is_default_config() else "custom scoring"
        st.html(f'<div class="sw-side">Dataset<br><b>{escape(st.session_state.source_name)}</b><br>'
                f"{len(current.valid):,} transactions, {scoring}</div>")
    st.html(f'<div class="sw-side">{escape(DISCLAIMER)}</div>')
