"""Look and feel: a clean, light B2B style with one blue accent (layout ideas: a hero with a product
card, numbered steps, score reports with skill chips). System fonts only: the demo runs offline."""
from __future__ import annotations

from html import escape

import streamlit as st

BLUE, NAVY, MUTED = "#2457F5", "#0B1B3F", "#5B6B8C"

CSS = """
<style>
:root { --blue:#2457F5; --blue-50:#EEF3FF; --blue-100:#DCE6FF; --navy:#0B1B3F; --muted:#5B6B8C;
        --line:#E6EAF2; --ok:#12A150; --ok-50:#E8F7EE; --warn:#C27C0E; --warn-50:#FFF6E5;
        --bad:#D93D42; --bad-50:#FDECEC; --card:#FFFFFF; --bg:#F7F9FC; }
html, body, [class*="css"], .stMarkdown, .stButton button, input, textarea {
  font-family: "Inter", "Segoe UI", system-ui, -apple-system, Roboto, sans-serif; }
.stApp { background: var(--bg); }
[data-testid="stToolbar"] { visibility: hidden; }
.block-container { padding-top: 2.2rem; max-width: 1180px; }
h1, h2, h3 { color: var(--navy); letter-spacing: -0.02em; }
.stButton > button, .stDownloadButton > button, [data-testid="stPageLink"] a {
  border-radius: 10px; font-weight: 600; }
.stButton > button[kind="primary"] { background: var(--blue); border-color: var(--blue); }
[data-testid="stVerticalBlockBorderWrapper"] { border-radius: 16px; background: var(--card); border-color: var(--line) !important; }
[data-testid="stExpander"] details { border-radius: 14px; background: var(--card); border-color: var(--line); }
[data-testid="stMetric"] { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 14px 16px; }

.tm-hero { background: radial-gradient(1200px 400px at 10% -10%, #DCE6FF 0%, rgba(220,230,255,0) 60%),
           radial-gradient(800px 380px at 100% 0%, #E9F0FF 0%, rgba(233,240,255,0) 55%), #FFFFFF;
           border: 1px solid var(--line); border-radius: 24px; padding: 44px 44px 36px; margin-bottom: 8px; }
.tm-eyebrow { display:inline-block; background: var(--blue-50); color: var(--blue); font-weight: 700; font-size: .78rem;
              padding: 6px 12px; border-radius: 999px; letter-spacing: .02em; text-transform: uppercase; }
.tm-h1 { font-size: 2.75rem; line-height: 1.08; font-weight: 800; color: var(--navy); margin: 16px 0 12px; letter-spacing: -0.03em; }
.tm-h1 em { font-style: normal; color: var(--blue); }
.tm-sub { font-size: 1.08rem; color: var(--muted); line-height: 1.6; max-width: 560px; }
.tm-trust { color: var(--muted); font-size: .85rem; margin-top: 14px; }
.tm-trust b { color: var(--navy); }

.tm-card { background: var(--card); border: 1px solid var(--line); border-radius: 18px; padding: 20px 22px;
           box-shadow: 0 1px 2px rgba(16,24,40,.04), 0 10px 30px rgba(16,24,40,.06); }
.tm-card h4 { margin: 0 0 4px; color: var(--navy); font-size: 1.02rem; }
.tm-muted { color: var(--muted); font-size: .88rem; }
.tm-section { font-size: 1.6rem; font-weight: 800; color: var(--navy); margin: 34px 0 4px; letter-spacing: -0.02em; }
.tm-lead { color: var(--muted); margin-bottom: 16px; }

.tm-step { background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: 18px; height: 100%; }
.tm-step .n { font-size: 1.6rem; font-weight: 800; color: var(--blue); }
.tm-step .t { font-weight: 700; color: var(--navy); margin: 2px 0 4px; }
.tm-step .d { color: var(--muted); font-size: .88rem; line-height: 1.45; }
.tm-step .a { display:inline-block; margin-top:8px; font-size:.72rem; font-weight:700; color: var(--blue);
              background: var(--blue-50); border-radius: 6px; padding: 2px 8px; }

.tm-stepper { display:flex; gap:8px; margin: 4px 0 18px; flex-wrap: wrap; }
.tm-stepper .s { flex:1; min-width: 140px; border-radius: 12px; padding: 10px 12px; border:1px solid var(--line);
                 background: var(--card); color: var(--muted); font-size: .85rem; }
.tm-stepper .s b { display:block; color: var(--muted); font-size: .72rem; letter-spacing: .04em; }
.tm-stepper .s.on { border-color: var(--blue); box-shadow: 0 0 0 3px var(--blue-50); color: var(--navy); font-weight: 600; }
.tm-stepper .s.on b, .tm-stepper .s.done b { color: var(--blue); }
.tm-stepper .s.done { color: var(--navy); }

.chip { display:inline-block; border-radius: 999px; padding: 3px 10px; margin: 0 6px 6px 0; font-size: .8rem;
        border: 1px solid var(--line); background: #fff; color: var(--navy); }
.chip.ok { background: var(--ok-50); border-color: #BFE8CF; color: #0B6B37; }
.chip.miss { background: var(--bad-50); border-color: #F6C9CB; color: #9E2328; }
.chip.blue { background: var(--blue-50); border-color: var(--blue-100); color: var(--blue); }
.chip.warn { background: var(--warn-50); border-color: #F4DDAE; color: #8A5A06; }

.tm-badge { display:inline-flex; align-items:center; gap:6px; font-weight:600; font-size:.8rem; border-radius: 8px; padding: 4px 10px; }
.tm-badge.ok { background: var(--ok-50); color: #0B6B37; }
.tm-badge.bad { background: var(--bad-50); color: #9E2328; }
.tm-badge.warn { background: var(--warn-50); color: #8A5A06; }
.tm-badge.blue { background: var(--blue-50); color: var(--blue); }

.tm-bar { height: 8px; background: #EEF1F7; border-radius: 99px; overflow: hidden; margin: 4px 0 10px; }
.tm-bar > span { display:block; height:100%; background: var(--blue); border-radius: 99px; }
.tm-row { display:flex; justify-content: space-between; font-size: .86rem; color: var(--navy); }
.tm-row span:last-child { color: var(--muted); }

.tm-offer { display:flex; gap:16px; align-items:center; }
.tm-offer .meta { color: var(--muted); font-size: .85rem; }
.tm-offer .title { font-weight: 700; color: var(--navy); font-size: 1.02rem; }

.tm-unit { border-left: 3px solid var(--ok); padding: 6px 12px; margin: 6px 0; background: #fff; border-radius: 0 8px 8px 0; }
.tm-unit.bad { border-left-color: var(--bad); background: var(--bad-50); text-decoration: line-through; color: #9E2328; }
.tm-unit.fix { border-left-color: var(--warn); background: var(--warn-50); }
.tm-unit small { color: var(--muted); display:block; text-decoration: none; }
.tm-diff del { background: var(--bad-50); color: #9E2328; text-decoration: line-through; }
.tm-diff ins { background: var(--ok-50); color: #0B6B37; text-decoration: none; }
mark.g { background: var(--warn-50); color: #8A5A06; border-radius: 4px; padding: 0 3px; }

.tm-kpi { background: var(--card); border:1px solid var(--line); border-radius: 16px; padding: 16px 18px; height: 100%; }
.tm-kpi .v { font-size: 1.7rem; font-weight: 800; color: var(--navy); letter-spacing: -0.02em; }
.tm-kpi .l { color: var(--muted); font-size: .82rem; line-height: 1.4; }
.tm-kpi .agent { font-size: .72rem; font-weight: 700; color: var(--blue); letter-spacing: .04em; }

.tm-footer { color: var(--muted); font-size: .8rem; text-align: center; margin: 40px 0 10px; }
</style>
"""


def setup() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def html(s: str) -> None:
    st.markdown(s, unsafe_allow_html=True)


def e(s) -> str:
    return escape(str(s or ""))


def ring(pct: int, size: int = 88, label: str = "adéquation") -> str:
    r = 38
    c = 2 * 3.14159 * r
    col = "#12A150" if pct >= 60 else "#2457F5" if pct >= 35 else "#C27C0E"
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 100 100" style="flex:none">'
            f'<circle cx="50" cy="50" r="{r}" fill="none" stroke="#EEF1F7" stroke-width="9"/>'
            f'<circle cx="50" cy="50" r="{r}" fill="none" stroke="{col}" stroke-width="9" stroke-linecap="round" '
            f'stroke-dasharray="{c * pct / 100:.1f} {c:.1f}" transform="rotate(-90 50 50)"/>'
            f'<text x="50" y="52" text-anchor="middle" font-size="24" font-weight="800" fill="#0B1B3F">{pct}</text>'
            f'<text x="50" y="68" text-anchor="middle" font-size="9" fill="#5B6B8C">{label}</text></svg>')


def chips(items, kind: str = "") -> str:
    return "".join(f'<span class="chip {kind}">{e(x)}</span>' for x in items)


def bar(label: str, value: float, right: str) -> str:
    return (f'<div class="tm-row"><span>{e(label)}</span><span>{e(right)}</span></div>'
            f'<div class="tm-bar"><span style="width:{max(0, min(1, value)) * 100:.0f}%"></span></div>')


def badge(text: str, kind: str = "blue") -> str:
    return f'<span class="tm-badge {kind}">{e(text)}</span>'


def stepper(steps: list[str], current: int) -> None:
    cells = []
    for i, s in enumerate(steps):
        cls = "on" if i == current else "done" if i < current else ""
        cells.append(f'<div class="s {cls}"><b>{i + 1:02d}</b>{e(s)}</div>')
    html(f'<div class="tm-stepper">{"".join(cells)}</div>')


def section(title: str, lead: str = "") -> None:
    html(f'<div class="tm-section">{e(title)}</div>' + (f'<div class="tm-lead">{e(lead)}</div>' if lead else ""))


def footer() -> None:
    html('<div class="tm-footer">TalentMatch AI · projet de fin d\'études · tout tourne en local (Ollama, GPU) · '
         'CV de démonstration : personnes fictives</div>')
