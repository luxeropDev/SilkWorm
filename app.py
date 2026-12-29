"""SilkWorm: explainable transaction intelligence. Run with `streamlit run app.py`."""

from __future__ import annotations

import logging
from html import escape

import streamlit as st
from dotenv import load_dotenv

from config.settings import DISCLAIMER, PROJECT_ROOT
from core.text import transactions
from ui import state
from ui.theme import apply_theme
from ui.views import account, data_explorer, export, network, overview, quality, risk_intelligence

load_dotenv(PROJECT_ROOT / ".env")  # settings of the assistant; real environment variables win

st.set_page_config(page_title="SilkWorm", page_icon=str(PROJECT_ROOT / "static" / "icon.svg"), layout="wide",
                   initial_sidebar_state="collapsed")
apply_theme()
state.initialise()

pages = {
    "overview": st.Page(overview.render, title="Обзор", default=True),
    "data": st.Page(data_explorer.render, title="Анализ данных", url_path="data"),
    "risk": st.Page(risk_intelligence.render, title="Анализ рисков", url_path="risk"),
    "network": st.Page(network.render, title="Исследование связей", url_path="network"),
    "account": st.Page(account.render, title="Анализ счёта", url_path="account"),
    "quality": st.Page(quality.render, title="Качество", url_path="quality"),
    "export": st.Page(export.render, title="Экспорт и отчёты", url_path="export"),
}
st.session_state.pages = pages
page = st.navigation(list(pages.values()), position="hidden")


def _links(place: str, names: list[str]) -> None:
    for name in names:
        with st.container(key=f"sw_{place}_{name}" + ("_active" if pages[name] is page else "")):
            st.page_link(pages[name])


with st.container(key="sw_nav", horizontal=True):
    with st.container(key="sw_home"):
        st.page_link(pages["overview"], label="SilkWorm, на главную")
    with st.container(key="sw_links", horizontal=True):
        _links("link", [name for name in pages if name != "export"])
    with st.container(key="sw_export"):
        st.page_link(pages["export"], icon=":material/ios_share:")
    with st.container(key="sw_menu"), st.popover("Меню", key=f"menu_{page.url_path}"):  # a new key closes it after a jump
        with st.container(key="sw_panel_links"):
            _links("panel", list(pages))
        current = state.dataset()
        if current is not None:
            scoring = "стандартные" if state.is_default_config() else "изменены"
            st.html(f'<div class="sw-side">Набор данных<br><b>{escape(st.session_state.source_name)}</b><br>'
                    f"{transactions(len(current.valid))}<br>Параметры оценки: {scoring}</div>")
        else:
            st.html('<div class="sw-side">Набор данных не загружен</div>')

try:
    page.run()
except Exception:  # the last resort: an analyst must never see a traceback
    logging.getLogger("silkworm").exception("Page failed")
    st.error("Не удалось показать раздел. Обновите страницу или загрузите файл заново. Подробности записаны в терминале.",
             icon=":material/error:")

st.html(f'<footer class="sw-foot">{escape(DISCLAIMER)}</footer>')
