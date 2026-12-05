"""The sidebar's "Run 30-minute demo" control, tucked into a clean expander on every page.

- Local: starts the generator and agent on this machine (dashboard/demo.py).
- Cloud: starts the pipeline workflow with minutes=30. It needs the reviewer passcode,
  because anyone can open the public app and a run with models on spends class credits.
"""

from __future__ import annotations

import json
import urllib.error

import streamlit as st

from dashboard.cloud import (
    PIPELINE_WORKFLOW,
    active_run,
    fetch_bytes,
    passcode_ok,
    recent_runs_request,
    send_dispatch,
    workflow_dispatch_request,
)
from dashboard.db import CloudConfig, cloud_config
from dashboard.demo import DEMO_MINUTES, LocalDemo, start_local_demo

COST_NOTE = (f"Models on: ~\\$0.25 per {DEMO_MINUTES}-min run. Turn on the kill switch for a free rules-only demo.")


@st.cache_resource
def _local_demos() -> dict[str, LocalDemo]:
    """One shared slot for the whole server, so two browser tabs can't start two demos."""
    return {}


@st.cache_data(ttl=15, show_spinner=False)
def _active_cloud_run(repo: str, token: str) -> dict | None:
    body = fetch_bytes(recent_runs_request(repo, token))
    return active_run(body) if body else None


def render_demo_panel() -> None:
    with st.sidebar:
        cloud = cloud_config()
        if cloud:
            _cloud_panel(cloud)
        else:
            _local_panel()


def _local_panel() -> None:
    demos = _local_demos()
    demo = demos.get("demo")
    is_running = bool(demo and demo.running())
    label = "Demo runner (running)" if is_running else "Demo runner"
    with st.expander(label, expanded=is_running):
        if is_running and demo is not None:
            mode = "rules only" if demo.kill_switch else "models on"
            st.info(f"Running until ~{demo.ends_at:%H:%M} ({mode}).")
            st.caption("Logs: `data/demo_*.log`")
            if st.button("Stop demo", use_container_width=True):
                demo.stop()
                st.rerun()
            return
        kill_switch = st.toggle("Free mode (rules only)", value=False, key="demo_kill_switch",
                                help="Skip paid AI calls by enabling the rules-only kill switch.")
        st.caption(COST_NOTE)
        if st.button(f"Start {DEMO_MINUTES}-min demo", type="primary", use_container_width=True):
            demos["demo"] = start_local_demo(DEMO_MINUTES, kill_switch)
            st.rerun()
        st.caption("Avoid running `agent.main` in a separate terminal at the same time.")


def _cloud_panel(cloud: CloudConfig) -> None:
    if not (cloud.actions_token and cloud.reviewer_passcode):
        with st.expander("Demo runner", expanded=False):
            st.caption("Demo controls require `GH_ACTIONS_TOKEN` and `REVIEWER_PASSCODE` in Streamlit secrets.")
        return
    try:
        running = _active_cloud_run(cloud.repo, cloud.actions_token)
    except (urllib.error.URLError, json.JSONDecodeError) as exc:
        with st.expander("Demo runner", expanded=False):
            st.caption(f"Couldn't check pipeline status: {exc}")
        return

    is_running = bool(running)
    with st.expander("Demo runner (running)" if is_running else "Demo runner", expanded=is_running):
        if running:
            st.info(f"Pipeline is {running['status'].replace('_', ' ')} (started {running['created_at']}).")
            st.link_button("View run on GitHub", running["html_url"], use_container_width=True)
            return

        kill_switch = st.toggle("Free mode (rules only)", value=False, key="demo_kill_switch")
        passcode = st.text_input("Reviewer passcode", type="password", key="demo_passcode",
                                 placeholder="Required to start cloud run")
        st.caption(COST_NOTE)
        if st.button(f"Start {DEMO_MINUTES}-min demo", type="primary", use_container_width=True):
            if not passcode_ok(passcode, cloud.reviewer_passcode):
                st.error("Wrong passcode; nothing was started.")
                return
            try:
                send_dispatch(workflow_dispatch_request(
                    cloud.repo, cloud.actions_token, PIPELINE_WORKFLOW,
                    {"minutes": str(DEMO_MINUTES), "kill_switch": "true" if kill_switch else "false"},
                ))
            except (urllib.error.URLError, RuntimeError) as exc:
                st.error(f"Couldn't start the pipeline: {exc}")
                return
            _active_cloud_run.clear()
            st.success("Started! First import lands in about a minute.")
