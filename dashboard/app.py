"""Fare Watch dashboard entry point.

Run with: streamlit run dashboard/app.py

Every page reads the SQLite database the agent writes (data/analytics.sqlite, WAL mode,
read-only connection here); only Release/Reject writes, through agent/release.py. Nothing
here deletes or overrides agent data -- a person's Release/Reject decision is the only
write this app makes.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so `agent`/`dashboard` import when run directly

import streamlit as st  # noqa: E402

from dashboard.db import cloud_config  # noqa: E402
from dashboard.demo_panel import render_demo_panel  # noqa: E402
from dashboard.ui import inject_styles, render_brand_sidebar  # noqa: E402

st.set_page_config(page_title="Fare Watch", page_icon="✈️", layout="wide")
inject_styles()

PAGES_DIR = Path(__file__).resolve().parent / "pages"

pages = {
    "Traveler": [
        st.Page(str(PAGES_DIR / "fares.py"), title="Fares", icon="✈️", default=True),
        st.Page(str(PAGES_DIR / "auto_book.py"), title="Auto-book (simulated)", icon="🧳"),
    ],
    "Pipeline & AI": [
        st.Page(str(PAGES_DIR / "live_run.py"), title="Live run", icon="⚡"),
        st.Page(str(PAGES_DIR / "data_page.py"), title="Data", icon="🗂️"),
        st.Page(str(PAGES_DIR / "models_moe.py"), title="Models (MoE)", icon="🧠"),
        st.Page(str(PAGES_DIR / "pipeline_history.py"), title="Pipeline history", icon="📜"),
        st.Page(str(PAGES_DIR / "analytics_page.py"), title="Analytics", icon="📊"),
        st.Page(str(PAGES_DIR / "governance.py"), title="Governance", icon="🛡️"),
    ],
}

render_brand_sidebar("Cloud" if cloud_config() else "Local")
navigation = st.navigation(pages)
render_demo_panel()
navigation.run()
