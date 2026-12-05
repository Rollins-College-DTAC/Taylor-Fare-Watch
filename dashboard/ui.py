"""Shared visual styling, formatting helpers, and UI components for Fare Watch."""

from __future__ import annotations

import html
from datetime import date, datetime

import streamlit as st

PALETTE = {
    "primary": "#0284C7",
    "primary_dark": "#0369A1",
    "teal": "#0D9488",
    "emerald": "#059669",
    "amber": "#D97706",
    "rose": "#DC2626",
    "slate": "#475569",
    "muted": "#64748B",
    "ink": "#0F172A",
    "border": "#E2E8F0",
    "surface": "#FFFFFF",
    "bg": "#F8FAFC",
}

_CSS = """
<style>
/* Tighten main container vertical rhythm */
.block-container {
    padding-top: 1.5rem;
    padding-bottom: 2.5rem;
    max-width: 1280px;
}

/* Crisp sidebar styling */
section[data-testid="stSidebar"] {
    border-right: 1px solid #E2E8F0;
}
section[data-testid="stSidebar"] .block-container {
    padding-top: 1rem;
}

/* Sidebar brand block */
.fw-brand {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding: 0.5rem 0.25rem 0.9rem 0.25rem;
    margin-bottom: 0.25rem;
    border-bottom: 1px solid #E2E8F0;
}
.fw-brand-icon {
    width: 36px;
    height: 36px;
    border-radius: 10px;
    background: linear-gradient(135deg, #0284C7 0%, #0D9488 100%);
    color: #FFFFFF;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 1.15rem;
    flex-shrink: 0;
    box-shadow: 0 2px 6px rgba(2, 132, 199, 0.22);
}
.fw-brand-title {
    font-size: 1.05rem;
    font-weight: 700;
    color: #0F172A;
    line-height: 1.15;
    letter-spacing: -0.01em;
}
.fw-brand-sub {
    font-size: 0.74rem;
    color: #64748B;
    margin-top: 2px;
    display: flex;
    align-items: center;
    gap: 0.35rem;
}

/* Page header */
.fw-header {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.5rem 1rem;
    margin-bottom: 1rem;
    padding-bottom: 0.75rem;
    border-bottom: 1px solid #E2E8F0;
}
.fw-header h1 {
    margin: 0;
    font-size: 1.75rem;
    font-weight: 750;
    color: #0F172A;
    letter-spacing: -0.02em;
    line-height: 1.2;
}
.fw-header-sub {
    margin: 0.25rem 0 0 0;
    font-size: 0.92rem;
    color: #475569;
    line-height: 1.45;
}

/* Semantic pills */
.fw-badge {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    padding: 0.18rem 0.6rem;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 600;
    line-height: 1.3;
    white-space: nowrap;
}
.fw-badge-success { background: #ECFDF5; color: #047857; border: 1px solid #A7F3D0; }
.fw-badge-warning { background: #FFFBEB; color: #B45309; border: 1px solid #FDE68A; }
.fw-badge-error   { background: #FEF2F2; color: #B91C1C; border: 1px solid #FECACA; }
.fw-badge-info    { background: #F0F9FF; color: #0369A1; border: 1px solid #BAE6FD; }
.fw-badge-neutral { background: #F1F5F9; color: #475569; border: 1px solid #CBD5E1; }

/* Metric polish: avoid aggressive truncation */
[data-testid="stMetric"] {
    background-color: #FFFFFF;
}
[data-testid="stMetricLabel"] p {
    font-size: 0.8rem !important;
    font-weight: 600 !important;
    color: #475569 !important;
    white-space: normal !important;
    line-height: 1.25 !important;
}
[data-testid="stMetricValue"] {
    font-size: 1.55rem !important;
    font-weight: 700 !important;
    color: #0F172A !important;
    letter-spacing: -0.02em;
}

/* Best Fare hero card */
.fw-hero {
    background: linear-gradient(135deg, #FFFFFF 0%, #F0F9FF 100%);
    border: 1px solid #BAE6FD;
    border-radius: 14px;
    padding: 1.25rem 1.4rem;
    height: 100%;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
}
.fw-hero-eyebrow {
    font-size: 0.75rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #0369A1;
    margin-bottom: 0.35rem;
}
.fw-hero-price {
    font-size: 2.5rem;
    font-weight: 800;
    color: #0F172A;
    letter-spacing: -0.03em;
    line-height: 1.1;
    margin: 0.1rem 0 0.55rem 0;
}
.fw-hero-meta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.45rem 0.65rem;
    font-size: 0.92rem;
    color: #334155;
    margin-bottom: 0.6rem;
}
.fw-hero-note {
    font-size: 0.82rem;
    color: #475569;
    margin-top: 0.4rem;
    line-height: 1.4;
}

/* News card */
.fw-news-card {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    padding: 0.75rem 0.95rem;
    margin-bottom: 0.55rem;
    transition: border-color 0.15s ease;
}
.fw-news-card:hover {
    border-color: #94A3B8;
}
.fw-news-top {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 0.6rem;
}
.fw-news-title {
    font-size: 0.9rem;
    font-weight: 600;
    color: #0F172A;
    text-decoration: none;
    line-height: 1.35;
}
.fw-news-title:hover {
    color: #0284C7;
    text-decoration: underline;
}
.fw-news-num {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 22px;
    height: 22px;
    padding: 0 5px;
    border-radius: 6px;
    background: #FFF7ED;
    color: #C2410C;
    border: 1px solid #FED7AA;
    font-size: 0.74rem;
    font-weight: 700;
    margin-right: 0.4rem;
    flex-shrink: 0;
}
.fw-news-meta {
    font-size: 0.78rem;
    color: #64748B;
    margin-top: 0.3rem;
}

/* Pipeline horizontal stepper */
.fw-stepper {
    display: grid;
    grid-template-columns: repeat(9, minmax(0, 1fr));
    gap: 0.35rem;
    margin: 0.5rem 0 1rem 0;
}
@media (max-width: 900px) {
    .fw-stepper { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
.fw-step {
    border-radius: 10px;
    padding: 0.55rem 0.5rem;
    border: 1px solid #E2E8F0;
    background: #FFFFFF;
    text-align: center;
}
.fw-step-ok      { background: #ECFDF5; border-color: #A7F3D0; }
.fw-step-running { background: #EFF6FF; border-color: #93C5FD; box-shadow: 0 0 0 2px rgba(2, 132, 199, 0.15); }
.fw-step-held, .fw-step-warning { background: #FFFBEB; border-color: #FCD34D; }
.fw-step-failed  { background: #FEF2F2; border-color: #FCA5A5; }
.fw-step-pending { background: #F8FAFC; border-color: #E2E8F0; opacity: 0.75; }
.fw-step-num {
    font-size: 0.68rem;
    font-weight: 700;
    color: #64748B;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}
.fw-step-name {
    font-size: 0.82rem;
    font-weight: 700;
    color: #0F172A;
    margin: 0.1rem 0;
}
.fw-step-stat {
    font-size: 0.7rem;
    color: #475569;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

/* Empty state card */
.fw-empty {
    background: #FFFFFF;
    border: 1px dashed #CBD5E1;
    border-radius: 12px;
    padding: 1.15rem 1.25rem;
    display: flex;
    align-items: center;
    gap: 0.85rem;
    margin: 0.25rem 0 0.75rem 0;
}
.fw-empty-ok {
    background: #F0FDF4;
    border: 1px solid #BBF7D0;
}
.fw-empty-icon {
    font-size: 1.35rem;
    line-height: 1;
}
.fw-empty-title {
    font-size: 0.92rem;
    font-weight: 650;
    color: #0F172A;
}
.fw-empty-body {
    font-size: 0.82rem;
    color: #475569;
    margin-top: 0.15rem;
}

/* Tabs refinement */
.stTabs [data-baseweb="tab-list"] {
    gap: 0.25rem;
    border-bottom: 1px solid #E2E8F0;
}
.stTabs [data-baseweb="tab"] {
    font-weight: 600;
    font-size: 0.9rem;
    padding: 0.55rem 1rem;
}

/* Make Graphviz flow chart readable instead of shrinking text to microscopic size */
[data-testid="stGraphVizChart"] {
    overflow-x: auto;
    padding-bottom: 0.25rem;
}
[data-testid="stGraphVizChart"] svg {
    min-width: 960px;
    height: auto !important;
}

/* Trip score breakdown rows */
.fw-score-grid {
    display: flex;
    align-items: center;
    gap: 1.15rem;
    flex-wrap: wrap;
}
.fw-score-gauge {
    flex: 0 0 190px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
}
.fw-score-list {
    flex: 1 1 240px;
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
}
.fw-score-row {
    display: flex;
    flex-direction: column;
    gap: 0.16rem;
}
.fw-score-row-top {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 0.5rem;
    font-size: 0.82rem;
}
.fw-score-name {
    font-weight: 650;
    color: #0F172A;
}
.fw-score-pts {
    font-variant-numeric: tabular-nums;
    font-weight: 600;
    color: #334155;
    white-space: nowrap;
}
.fw-score-detail {
    font-size: 0.75rem;
    color: #64748B;
}
.fw-score-track {
    height: 5px;
    border-radius: 999px;
    background: #E2E8F0;
    overflow: hidden;
}
.fw-score-fill {
    height: 100%;
    border-radius: 999px;
}

/* Filename chip without mid-word breaks */
.fw-file-chip {
    display: inline-block;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 0.8rem;
    background: #F1F5F9;
    color: #0F172A;
    border: 1px solid #E2E8F0;
    padding: 0.15rem 0.5rem;
    border-radius: 6px;
    word-break: break-all;
}
</style>
"""


def inject_styles() -> None:
    """Inject shared Fare Watch CSS once per render."""
    st.html(_CSS)


def badge_html(label: str, tone: str = "neutral") -> str:
    """Return a styled pill badge span (tone: success, warning, error, info, neutral)."""
    safe_tone = tone if tone in ("success", "warning", "error", "info", "neutral") else "neutral"
    return f'<span class="fw-badge fw-badge-{safe_tone}">{html.escape(label)}</span>'


def render_brand_sidebar(mode_label: str) -> None:
    """Render the brand header at the top of the sidebar."""
    tone = "info" if mode_label == "Cloud" else "neutral"
    st.sidebar.html(
        '<div class="fw-brand">'
        '  <div class="fw-brand-icon">✈</div>'
        '  <div>'
        '    <div class="fw-brand-title">Fare Watch</div>'
        f'   <div class="fw-brand-sub">ORD / MDW → CUN {badge_html(mode_label, tone)}</div>'
        '  </div>'
        '</div>'
    )


def page_header(title: str, subtitle: str = "", badge: tuple[str, str] | None = None) -> None:
    """Consistent page title, subtitle, and optional status badge."""
    badge_str = badge_html(badge[0], badge[1]) if badge else ""
    sub_str = f'<p class="fw-header-sub">{html.escape(subtitle)}</p>' if subtitle else ""
    st.html(
        '<div class="fw-header">'
        f'  <div><h1>{html.escape(title)}</h1>{sub_str}</div>'
        f'  <div>{badge_str}</div>'
        '</div>'
    )


def empty_state(title: str, message: str, icon: str = "ℹ️", ok: bool = False) -> None:
    """Render a clean bordered empty or all-clear state card."""
    cls = "fw-empty fw-empty-ok" if ok else "fw-empty"
    st.html(
        f'<div class="{cls}">'
        f'  <div class="fw-empty-icon">{icon}</div>'
        '  <div>'
        f'    <div class="fw-empty-title">{html.escape(title)}</div>'
        f'    <div class="fw-empty-body">{html.escape(message)}</div>'
        '  </div>'
        '</div>'
    )


def fmt_ts(ts: str | None) -> str:
    """Format an ISO timestamp string as 'Dec 2, 23:24 UTC'."""
    if not ts:
        return "—"
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return f"{dt:%b} {dt.day}, {dt:%H:%M} UTC"
    except ValueError:
        return ts


def fmt_date(d: str | None) -> str:
    """Format an ISO date 'YYYY-MM-DD' as 'Tue, Dec 8'."""
    if not d:
        return "—"
    try:
        parsed = date.fromisoformat(d[:10])
        return f"{parsed:%a, %b} {parsed.day}"
    except ValueError:
        return d


def fmt_duration(ms: float | int | None) -> str:
    """Format milliseconds concisely as '<1 ms', '330 ms', or '1.4 s'."""
    if ms is None:
        return "—"
    if ms < 1:
        return "<1 ms"
    if ms < 1000:
        return f"{ms:.0f} ms"
    return f"{ms / 1000:.1f} s"
