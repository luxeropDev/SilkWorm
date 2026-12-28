"""Design tokens and global CSS. Charts and components take colours only from here."""

from __future__ import annotations

import streamlit as st

BACKGROUND = "#0f1317"
SURFACE = "#171d23"
LINE = "#2a323b"
TEXT = "#e3e8ec"
MUTED = "#9aa6b1"
ACCENT = "#7fb0dd"

LEVEL_COLORS = {"Low": "#7d8b97", "Medium": "#d99a2b", "High": "#e0565b"}
LEVEL_SYMBOLS = {"Low": "circle", "Medium": "diamond", "High": "square"}
FONT = "Golos Text, system-ui, sans-serif"

_CSS = f"""
<style>
.stApp {{ font-variant-numeric: tabular-nums; }}
.stMainBlockContainer {{ padding: 2.6rem 2.4rem 4rem; max-width: 1500px; }}
::selection {{ background: {ACCENT}55; }}
:focus-visible {{ outline: 2px solid {ACCENT}; outline-offset: 2px; }}
h1 {{ letter-spacing: -0.015em; padding-bottom: 0.1rem !important; }}
h2, h3 {{ letter-spacing: -0.005em; }}
.sw-lead {{ color: {MUTED}; max-width: 72ch; margin: 0 0 0.6rem; }}

.sw-strip {{ display: flex; flex-wrap: wrap; margin: 0.2rem 0 0.8rem; padding: 0;
  border-top: 1px solid {LINE}; border-bottom: 1px solid {LINE}; }}
.sw-strip > div {{ flex: 1 1 130px; padding: 0.75rem 1rem 0.7rem 0; }}
.sw-strip dt {{ color: {MUTED}; font-size: 0.82rem; font-weight: 400; margin: 0; }}
.sw-strip dd {{ margin: 0.1rem 0 0; font-size: 1.32rem; font-weight: 600; font-variant-numeric: normal; white-space: nowrap; }}
.sw-strip small {{ color: {MUTED}; font-size: 0.8rem; font-weight: 400; }}

.sw-level {{ display: inline-flex; align-items: center; gap: 0.4rem; font-weight: 600; white-space: nowrap; }}
.sw-strip, .sw-facts, .sw-reasons {{ padding-left: 0 !important; margin-left: 0 !important; }}
.sw-strip dt, .sw-strip dd, .sw-facts dt, .sw-facts dd, .sw-reasons li {{ margin-left: 0 !important; padding-left: 0; }}
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {{ color: {BACKGROUND} !important; font-weight: 600; }}
.sw-shape {{ display: inline-block; flex: none; width: 10px; height: 10px; }}
.sw-shape.low {{ border-radius: 50%; background: {LEVEL_COLORS["Low"]}; }}
.sw-shape.medium {{ width: 9px; height: 9px; transform: rotate(45deg); background: {LEVEL_COLORS["Medium"]}; }}
.sw-shape.high {{ border-radius: 1px; background: {LEVEL_COLORS["High"]}; }}
.sw-edge {{ display: inline-block; flex: none; width: 22px; }}
.sw-score {{ display: flex; align-items: baseline; gap: 0.7rem; margin-bottom: 0.5rem; }}
.sw-score b {{ font-size: 2.3rem; line-height: 1; font-weight: 600; font-variant-numeric: normal; }}
.sw-score span.of {{ color: {MUTED}; }}

.sw-reasons {{ list-style: none; margin: 0 0 0.6rem; padding: 0; }}
.sw-reasons li {{ margin: 0; padding: 0.55rem 0; border-top: 1px solid {LINE}; font-size: 0.93rem; }}
.sw-reasons .head {{ display: flex; justify-content: space-between; gap: 1rem; font-weight: 600; }}
.sw-reasons .bar {{ height: 4px; background: {LINE}; border-radius: 2px; margin: 0.35rem 0 0.4rem; }}
.sw-reasons .bar i {{ display: block; height: 4px; border-radius: 2px; background: {ACCENT}; }}
.sw-reasons p {{ margin: 0; color: #c3ccd4; }}
.sw-reasons .note {{ color: {MUTED}; font-weight: 400; }}

.sw-facts {{ display: grid; grid-template-columns: max-content 1fr; gap: 0.3rem 1.2rem; margin: 0 0 0.8rem; font-size: 0.93rem; }}
.sw-facts dt {{ color: {MUTED}; font-weight: 400; margin: 0; }}
.sw-facts dd {{ margin: 0; overflow-wrap: anywhere; }}

.sw-finding {{ font-size: 0.93rem; }}
.sw-finding strong {{ font-size: 0.98rem; font-weight: 600; }}
.sw-finding .meta {{ color: {MUTED}; font-size: 0.85rem; margin: 0.05rem 0 0.25rem; }}
.sw-finding p {{ margin: 0; color: #c3ccd4; overflow-wrap: anywhere; }}

.sw-key {{ display: flex; flex-wrap: wrap; gap: 0.35rem 1.3rem; color: {MUTED}; font-size: 0.86rem; margin: 0 0 0.3rem; }}
.sw-key span {{ display: inline-flex; align-items: center; gap: 0.45rem; }}
.sw-side {{ color: {MUTED}; font-size: 0.86rem; line-height: 1.45; }}
.sw-side b {{ color: {TEXT}; font-weight: 600; overflow-wrap: anywhere; }}
@media (max-width: 760px) {{ .stMainBlockContainer {{ padding: 3.2rem 1rem 3rem; }} }}
</style>
"""


def apply_theme() -> None:
    st.html(_CSS)


def shape_html(level: str) -> str:
    """Risk is always shown by shape and word as well as by colour. (st.html removes inline SVG.)"""
    return f'<span class="sw-shape {level.lower()}" aria-hidden="true"></span>'
