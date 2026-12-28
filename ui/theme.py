"""Design tokens and global CSS. Charts and components take colours only from here.

The visual language follows the Basker Brews reference: a peach field, dark-brown
type, translucent white surfaces with a hairline border, and terracotta kept for
actions. Lengths of the navigation are the reference values in units of ``--u``.
"""

from __future__ import annotations

import streamlit as st

from config.settings import PROJECT_ROOT

PEACH = "#f7bd92"  # page
CREAM = "#fff6ea"  # surface for data: tables, charts, graphs
SAND = "#fdebd8"  # inputs, table headers
LINE = "#e3bfa3"
TEXT = "#32100a"
MUTED = "#6b3324"
ACCENT = "#7a3b22"  # neutral marks in charts; must not read as a risk level
TERRACOTTA = "#d45022"  # reference colour, for marks without text
ACTION = "#c2461b"  # the same hue, dark enough for cream text (4.5:1)
ACTION_HOVER = "#a83a13"
ON_ACTION = "#fff1de"

LEVEL_COLORS = {"Low": "#3f7d55", "Medium": "#bd6f00", "High": "#b5122b"}
LEVEL_SYMBOLS = {"Low": "circle", "Medium": "diamond", "High": "square"}
FONT = "Montserrat, system-ui, sans-serif"
FIGURES = "Lexend, Montserrat, sans-serif"

_EASE = "cubic-bezier(.2,.7,.2,1)"

_CSS = f"""
<style>
:root {{ --u: min(1px, calc(100vw / 1440)); }}
.stApp {{ background: linear-gradient(135deg, rgba(60,20,0,.09), rgba(255,255,255,0) 45%, rgba(255,255,255,.13)) fixed, {PEACH};
  font-variant-numeric: tabular-nums; }}
[data-testid="stHeader"], [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"] {{ display: none; }}
.stMainBlockContainer {{ padding: calc(72 * var(--u) + 28px) calc(53 * var(--u)) 2.5rem; max-width: 1560px; }}
::selection {{ background: {TEXT}; color: {ON_ACTION}; }}
:focus-visible {{ outline: 2px solid {TEXT} !important; outline-offset: 3px; }}
* {{ scrollbar-color: #b9805c transparent; }}

/* ---- Navigation: a 72px pill, 38/28px from the sides and 20px from the top ---- */
.st-key-sw_nav {{ position: fixed; z-index: 1000; left: calc(38 * var(--u)); right: calc(28 * var(--u)); top: calc(20 * var(--u));
  width: auto !important; max-width: 1494px; margin: 0 auto; height: max(52px, calc(72 * var(--u))); border-radius: 36px;
  background: rgba(255,255,255,.13); border: 1px solid rgba(255,255,255,.22);
  -webkit-backdrop-filter: blur(18px) saturate(1.1); backdrop-filter: blur(18px) saturate(1.1);
  padding: 0 calc(32 * var(--u)) 0 calc(35 * var(--u)); flex-wrap: nowrap !important; align-items: center; gap: 0 !important; }}
.st-key-sw_nav > div {{ width: auto !important; flex: none; }}
.st-key-sw_nav a[data-testid="stPageLink-NavLink"] {{ position: relative; padding: 0; background: none !important; border-radius: 4px; }}
.st-key-sw_nav a p {{ font-size: max(13px, calc(18 * var(--u))) !important; font-weight: 600; letter-spacing: -.03em; line-height: 1.25;
  color: {TEXT}; white-space: nowrap; }}
.st-key-sw_links {{ flex-wrap: nowrap !important; gap: calc(44 * var(--u)) !important; }}
.st-key-sw_links > div {{ width: auto !important; flex: none; }}
.st-key-sw_links a::after {{ content: ""; position: absolute; left: 0; right: 0; bottom: -4px; height: 2px; background: {TEXT};
  transform: scaleX(0); transform-origin: 0 50%; transition: transform .35s {_EASE}; }}
.st-key-sw_links a:hover::after, .st-key-sw_links [class*="_active"] a::after {{ transform: scaleX(1); }}
.st-key-sw_nav .st-key-sw_home {{ margin-right: calc(40 * var(--u)); }}
.st-key-sw_nav .st-key-sw_home a[data-testid] {{ display: block; width: max(52px, calc(73 * var(--u))); height: max(26px, calc(37 * var(--u)));
  background: url("app/static/mark.svg") center / contain no-repeat !important; }}
.st-key-sw_home a > * {{ position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }}
.st-key-sw_nav > div:has(> .st-key-sw_export) {{ margin-left: auto; }}
.st-key-sw_nav .st-key-sw_export a[data-testid] {{ height: max(36px, calc(51 * var(--u))); padding: 0 calc(26 * var(--u)) !important; border-radius: calc(17 * var(--u)) !important;
  background: {ACTION} !important; display: flex; align-items: center; gap: calc(12 * var(--u)); transition: background .25s, transform .25s; }}
.st-key-sw_nav .st-key-sw_export a[data-testid]:hover {{ background: {ACTION_HOVER} !important; }}
.st-key-sw_export a:active {{ transform: scale(.97); }}
.st-key-sw_export a p, .st-key-sw_export a span {{ color: {ON_ACTION} !important; }}
.st-key-sw_export [data-testid="stIconMaterial"] {{ font-size: calc(23 * var(--u)) !important; width: auto; height: auto; }}
.st-key-sw_menu {{ margin-left: calc(26 * var(--u)); transform: translateY(3px); }}
.st-key-sw_menu button {{ position: relative; width: 48px; min-width: 0; height: 44px; min-height: 0; padding: 0; border: 0 !important; background: none !important; }}
.st-key-sw_menu button > * {{ position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }}
.st-key-sw_menu button::before, .st-key-sw_menu button::after {{ content: ""; position: absolute; left: 6px; top: 20.5px; width: 36px; height: 3px;
  border-radius: 3px; background: {TEXT}; transition: transform .35s {_EASE}; }}
.st-key-sw_menu button::before {{ transform: translateY(-8px); }}
.st-key-sw_menu button::after {{ transform: translateY(8px); }}
.st-key-sw_menu button[aria-expanded="true"]::before {{ transform: rotate(45deg); }}
.st-key-sw_menu button[aria-expanded="true"]::after {{ transform: rotate(-45deg); }}
[data-testid="stPopoverBody"] {{ border-radius: 20px; border: 0; background: {CREAM}; padding: 18px 22px; min-width: 250px; }}
div:has(> .st-key-sw_panel_links) {{ display: none; }}
.st-key-sw_panel_links {{ gap: 0 !important; }}
.st-key-sw_panel_links a {{ padding: 10px 0; background: none !important; }}
.st-key-sw_panel_links a p {{ font-size: 1.05rem !important; font-weight: 600; letter-spacing: -.02em; }}
.st-key-sw_panel_links [class*="_active"] a p {{ text-decoration: underline; text-decoration-thickness: 2px; text-underline-offset: 5px; }}
.sw-side {{ color: {MUTED}; font-size: .88rem; line-height: 1.5; }}
.sw-side b {{ color: {TEXT}; font-weight: 700; overflow-wrap: anywhere; }}

/* ---- Type ---- */
h1 {{ letter-spacing: -.035em !important; line-height: .98 !important; padding: 0 !important; text-wrap: balance; }}
h2, h3 {{ letter-spacing: -.02em !important; line-height: 1.15 !important; }}
.stMain h3 {{ padding: .9rem 0 .55rem !important; }}
.st-key-sw_cover h1 {{ font-family: {FIGURES}; font-size: max(3.4rem, calc(112 * var(--u))) !important; line-height: .86 !important; }}
.st-key-sw_header, .st-key-sw_cover {{ margin-bottom: 1.1rem; }}
.sw-lead {{ color: {TEXT}; max-width: 62ch; margin: 0; padding-bottom: .2rem; font-size: 1.06rem; line-height: 1.5; }}
.sw-prose {{ max-width: 70ch; margin: 0 0 .4rem; line-height: 1.55; overflow-wrap: anywhere; }}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{ color: {MUTED} !important; opacity: 1; }}

/* ---- Surfaces: glass for summaries, cream for data ---- */
.sw-strip {{ display: flex; flex-wrap: wrap; margin: 0 0 .5rem; padding: .35rem 1.7rem !important; border-radius: 28px;
  background: rgba(255,255,255,.15); border: 1px solid rgba(255,255,255,.22); }}
.sw-strip > div {{ flex: 1 1 145px; padding: .85rem 1rem .8rem 0; }}
.sw-strip dt {{ color: {MUTED}; font-size: .84rem; font-weight: 500; margin: 0 !important; }}
.sw-strip dd {{ margin: .15rem 0 0 !important; font-family: {FIGURES}; font-size: 1.62rem; font-weight: 700; letter-spacing: -.03em; white-space: nowrap; }}
.sw-strip small {{ display: block; font-family: {FONT}; color: {MUTED}; font-size: .8rem; font-weight: 500; letter-spacing: 0; white-space: normal; min-height: 1.1em; }}
[class*="st-key-panel_"], [class*="st-key-finding_"] {{ background: {CREAM}; border: 0 !important; border-radius: 24px; padding: 1.15rem 1.4rem 1.2rem !important; }}
[class*="st-key-panel_"] h3:first-child, [class*="st-key-panel_"] > div:first-child h3 {{ padding-top: 0 !important; }}
[class*="st-key-finding_"] {{ border-radius: 20px; }}
[data-testid="stDataFrame"] {{ border-radius: 16px; background: {CREAM}; }}
[data-testid="stExpander"] details {{ background: {CREAM}; border: 0; border-radius: 20px; }}
[data-testid="stExpander"] summary {{ font-weight: 600; }}
[data-testid="stFileUploaderDropzone"] {{ background: rgba(255,255,255,.22); border: 1.5px dashed {MUTED}; border-radius: 20px; }}
[data-testid="stAlertContainer"] {{ background: {CREAM}; color: {TEXT}; border-radius: 16px; }}
[data-testid="stAlertContainer"] p {{ color: {TEXT}; }}

/* ---- Controls ---- */
[data-testid="stBaseButton-secondary"] {{ background: transparent; border: 1.5px solid {TEXT}; color: {TEXT}; font-weight: 600; transition: background .25s, color .25s; }}
[data-testid="stBaseButton-secondary"]:hover:not(:disabled) {{ background: {TEXT}; border-color: {TEXT}; color: {ON_ACTION}; }}
[data-testid="stBaseButton-secondary"]:disabled {{ border-color: #a8765a; color: {MUTED}; }}
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {{ background: {ACTION}; border-color: {ACTION}; color: {ON_ACTION} !important; font-weight: 600; transition: background .25s, transform .25s; }}
[data-testid="stBaseButton-primary"]:hover, [data-testid="stBaseButton-primaryFormSubmit"]:hover {{ background: {ACTION_HOVER}; border-color: {ACTION_HOVER}; }}
[data-testid="stBaseButton-primary"]:active, [data-testid="stBaseButton-secondary"]:active {{ transform: scale(.98); }}
[data-testid="stWidgetLabel"] p {{ font-weight: 600; color: {TEXT}; }}
button[data-variant="segmented_control"] {{ background: {CREAM}; border-color: {LINE}; color: {TEXT}; }}
button[data-variant="segmented_control"] p, [data-testid^="stBaseButton"] p, [data-testid="stExpander"] summary p {{ font-weight: 600; }}
button[data-variant="segmented_control"][data-selected] {{ background: {TEXT} !important; border-color: {TEXT} !important; }}
button[data-variant="segmented_control"][data-selected] p {{ color: {ON_ACTION} !important; }}
[data-testid="stTab"] p {{ font-weight: 600; font-size: 1rem; color: {TEXT}; }}

/* ---- Risk ---- */
.sw-level {{ display: inline-flex; align-items: center; gap: .45rem; font-weight: 700; white-space: nowrap; }}
.sw-shape {{ display: inline-block; flex: none; width: 11px; height: 11px; }}
.sw-shape.low {{ border-radius: 50%; background: {LEVEL_COLORS["Low"]}; }}
.sw-shape.medium {{ width: 10px; height: 10px; transform: rotate(45deg); background: {LEVEL_COLORS["Medium"]}; }}
.sw-shape.high {{ border-radius: 1px; background: {LEVEL_COLORS["High"]}; }}
.sw-edge {{ display: inline-block; flex: none; width: 22px; }}
.sw-score {{ display: flex; align-items: baseline; gap: .7rem; margin-bottom: .6rem; }}
.sw-score b {{ font-family: {FIGURES}; font-size: 3.6rem; line-height: .9; font-weight: 800; letter-spacing: -.04em; }}
.sw-score span.of {{ color: {MUTED}; }}
.sw-reasons {{ list-style: none; margin: 0 !important; padding: 0 !important; }}
.sw-reasons li {{ margin: 0 !important; padding: .65rem 0; border-top: 1px solid {LINE}; font-size: .95rem; }}
.sw-reasons .head {{ display: flex; justify-content: space-between; gap: 1rem; font-weight: 700; }}
.sw-reasons .head span:last-child {{ font-family: {FIGURES}; white-space: nowrap; }}
.sw-reasons .bar {{ height: 5px; background: {SAND}; border-radius: 3px; margin: .4rem 0 .45rem; }}
.sw-reasons .bar i {{ display: block; height: 5px; border-radius: 3px; background: {ACCENT}; }}
.sw-reasons p {{ margin: 0; line-height: 1.5; overflow-wrap: anywhere; }}
.sw-reasons .head span.note {{ font-family: {FONT}; color: {MUTED}; font-weight: 500; }}
.sw-facts {{ display: grid; grid-template-columns: max-content 1fr; gap: .4rem 1.2rem; margin: 0 !important; padding: 0 !important; font-size: .95rem; }}
.sw-facts dt {{ color: {MUTED}; font-weight: 500; margin: 0 !important; }}
.sw-facts dd {{ margin: 0 !important; font-weight: 600; overflow-wrap: anywhere; }}
.sw-finding {{ font-size: .95rem; }}
.sw-finding strong {{ font-size: 1.08rem; font-weight: 700; letter-spacing: -.015em; }}
.sw-finding .meta {{ color: {MUTED}; font-size: .87rem; margin: .15rem 0 .35rem; }}
.sw-finding p {{ margin: 0; line-height: 1.5; overflow-wrap: anywhere; }}
.sw-key {{ display: flex; flex-wrap: wrap; gap: .4rem 1.3rem; color: {TEXT}; font-size: .87rem; font-weight: 500; }}
.sw-key span {{ display: inline-flex; align-items: center; gap: .45rem; }}
.sw-foot {{ margin-top: 2rem; padding-top: 1rem; border-top: 1px solid rgba(50,16,10,.28); max-width: 100%; color: {TEXT}; font-size: .9rem; line-height: 1.5; }}

/* ---- Narrow screens: links move into the menu, as in the reference ---- */
@media (max-width: 1099px) {{
  :root {{ --u: 1px; }}
  .stMainBlockContainer {{ padding: 100px 28px 2.5rem; }}
  .st-key-sw_nav {{ left: 12px; right: 12px; top: 12px; height: 60px; border-radius: 30px; padding: 0 13px 0 20px; }}
  .st-key-sw_links {{ display: none !important; }}
  div:has(> .st-key-sw_panel_links) {{ display: flex; }}
  .st-key-sw_cover h1 {{ font-size: 6rem !important; }}
  .st-key-sw_nav .st-key-sw_home a[data-testid] {{ width: 55px; height: 28px; }}
  .st-key-sw_nav .st-key-sw_export a[data-testid] {{ height: 40px; padding: 0 16px !important; border-radius: 14px !important; }}
  .st-key-sw_export a p {{ font-size: 15px !important; }}
  .st-key-sw_menu {{ margin-left: 8px; }}
}}
@media (max-width: 1023px) {{
  .stMain [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]) {{ flex-wrap: wrap; gap: 1rem 1.5rem !important; }}
  [data-testid="stColumn"] {{ min-width: calc(50% - .75rem) !important; }}
  [data-testid="stColumn"]:has([class*="st-key-panel_"], [class*="st-key-finding_"], .sw-reasons, [data-testid="stDataFrame"], h1, .sw-lead) {{ min-width: 100% !important; }}
}}
@media (max-width: 640px) {{
  [data-testid="stColumn"] {{ min-width: 100% !important; }}
  .stMain [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]) {{ row-gap: .9rem !important; }}
  /* The graph keeps a readable size and scrolls sideways inside its panel. */
  .st-key-panel_graph, .st-key-panel_account_graph, .st-key-panel_flow {{ overflow-x: auto !important; }}
  .st-key-panel_graph > div:has([data-testid="stPlotlyChart"]), .st-key-panel_account_graph > div:has([data-testid="stPlotlyChart"]),
  .st-key-panel_flow > div:has([data-testid="stPlotlyChart"]) {{ min-width: 720px !important; }}
  .stMainBlockContainer {{ padding: 92px 15px 2rem; }}
  .st-key-sw_nav {{ height: 54px; border-radius: 27px; padding: 0 12px 0 18px; }}
  .st-key-sw_nav .st-key-sw_export a[data-testid] {{ height: 36px; padding: 0 14px !important; }}
  .st-key-sw_export a p {{ font-size: 14px !important; }}
  h1 {{ font-size: 2.35rem !important; margin-bottom: .6rem !important; }}
  .st-key-sw_cover h1 {{ font-size: 4rem !important; }}
  .sw-strip {{ padding: .3rem 1.1rem !important; border-radius: 24px; }}
  .sw-strip > div {{ flex-basis: 42%; }}
  .sw-strip dd {{ font-size: 1.35rem; }}
  [class*="st-key-panel_"], [class*="st-key-finding_"] {{ padding: 1rem !important; }}
}}
@media (prefers-reduced-motion: reduce) {{ *, *::before, *::after {{ transition: none !important; animation-duration: .01ms !important; }} }}
</style>
"""


def apply_theme() -> None:
    st.html(_CSS)
    script = (PROJECT_ROOT / "static" / "ru.js").read_text(encoding="utf-8")
    st.html(f"<script>{script}</script>", unsafe_allow_javascript=True)


def shape_html(level: str) -> str:
    """Risk is always shown by shape and word as well as by colour. (st.html removes inline SVG.)"""
    return f'<span class="sw-shape {level.lower()}" aria-hidden="true"></span>'
