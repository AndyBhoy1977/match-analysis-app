"""Colours and page styling. Neutral by default; the private settings file supplies the team's own."""

from __future__ import annotations

import html

import streamlit as st

NEUTRAL = {"bg": "#12151A", "panel": "#1C2129", "ink": "#F2F4F7", "muted": "#AEB6C2", "grid": "#333B47",
           "accent": "#F2A33A", "one": "#F2A33A", "two": "#6FA8DC"}
_now = dict(NEUTRAL)


def use(colours: dict | None):
    _now.clear()
    _now.update(NEUTRAL | {k: v for k, v in (colours or {}).items() if k in NEUTRAL})


def T(key: str) -> str:
    return _now[key]


def css():
    c = _now
    st.markdown(f"""<style>
[data-testid="stApp"],[data-testid="stHeader"]{{background:{c['bg']}}}
[data-testid="stSidebar"]{{background:{c['panel']}}}
h1,h2,h3,[data-testid="stMetricValue"]{{color:{c['ink']}}}
[data-testid="stWidgetLabel"] p,[data-testid="stCaptionContainer"]{{color:{c['muted']}}}
button[data-testid="stBaseButton-primary"],button[data-testid="stBaseButton-primaryFormSubmit"]{{background:{c['accent']};
border-color:{c['accent']};color:{c['bg']};font-weight:600}}
</style>""", unsafe_allow_html=True)


def banner(text: str):
    st.markdown(f"<div style='border-top:4px solid {T('accent')};border-bottom:4px solid {T('accent')};padding:12px;"
                f"text-align:center;font-weight:800;letter-spacing:5px;font-size:18px;color:{T('ink')};"
                f"margin-bottom:10px'>{html.escape(text)}</div>", unsafe_allow_html=True)
