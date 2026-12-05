"""Live run page: visual pipeline stepper, Graphviz flow chart, step details, and hold/release review."""

from __future__ import annotations

import html
import json
import sys
import time
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from agent.release import DECISIONS, ReleaseError, list_held, resolve  # noqa: E402
from dashboard.cloud import REVIEW_WORKFLOW, passcode_ok, send_dispatch, workflow_dispatch_request  # noqa: E402
from dashboard.db import CloudConfig, cloud_config, get_connection, write_connection  # noqa: E402
from dashboard.flowchart import (  # noqa: E402
    REPLAY_STEP_SECONDS,
    STEP_LABELS,
    STEPS,
    build_flow_dot,
    current_step,
    replay_frame,
    step_seconds,
)
from dashboard.fmt import md  # noqa: E402
from dashboard.live_run import (  # noqa: E402
    decision_outcome_for_run,
    latest_run,
    model_calls_for_run,
    sql_log_for_run,
    stat_for_run,
    step_rows_for_run,
)
from dashboard.ui import badge_html, empty_state, fmt_ts, page_header  # noqa: E402

CLOUD = cloud_config()

STEP_SHORT = {
    "detect": "Detect",
    "land": "Land",
    "redact": "Redact",
    "classify": "Classify",
    "extract": "Extract",
    "validate": "Validate",
    "load": "Load",
    "decide": "Decide",
    "act": "Act",
}

STEP_DESCRIPTIONS = {
    "detect": "Hash the file and skip it if that content has already been seen.",
    "land": "Store every record exactly as it arrived in TinyDB.",
    "redact": "Mask personal data in free-text notes before any model sees a record.",
    "classify": "Route each note's category, urgency, and injection check through the MoE router.",
    "extract": "Pull structured fields out of each record, escalating to Sonnet on low confidence.",
    "validate": "Collect Classify/Extract outcomes; route failures to quarantine or review.",
    "load": "Insert clean, typed rows into SQLite and record one summary row for the import.",
    "decide": "Run the anomaly trigger: z-score against the rolling mean of published imports.",
    "act": "Publish the import, or hold it and open an incident for human review.",
}

STATUS_ICON = {
    "ok": "✅",
    "running": "⏳",
    "held": "⚠️",
    "warning": "⚠️",
    "failed": "❌",
    None: "○",
}

STATUS_TONE = {
    "ok": "success",
    "running": "info",
    "held": "warning",
    "warning": "warning",
    "failed": "error",
    None: "neutral",
}


def _render_stepper(chart_rows: dict[str, dict]) -> None:
    """Render a crisp 9-step horizontal pipeline status strip."""
    cards = []
    for idx, step in enumerate(STEPS, 1):
        row = chart_rows.get(step)
        status = row["status"] if row else None
        css_status = status if status in ("ok", "running", "held", "warning", "failed") else "pending"
        icon = STATUS_ICON.get(status, "○")
        if not row:
            stat = "Waiting"
        elif status == "running":
            stat = "Running…"
        else:
            sec = step_seconds(row)
            dur = "<1s" if sec == 0 else (f"{sec}s" if sec is not None else "")
            if row.get("rows_out") is not None:
                stat = f"{row['rows_out']} rows · {dur}".strip(" ·")
            else:
                stat = dur or status
        cards.append(
            f'<div class="fw-step fw-step-{css_status}">'
            f'  <div class="fw-step-num">{idx}. {icon}</div>'
            f'  <div class="fw-step-name">{html.escape(STEP_SHORT[step])}</div>'
            f'  <div class="fw-step-stat">{html.escape(stat)}</div>'
            '</div>'
        )
    st.html('<div class="fw-stepper">' + "".join(cards) + "</div>")


def _render_decide(stat: dict | None) -> None:
    """The z-score formula, then the same formula with this import's values plugged in."""
    if not stat:
        return
    inputs = json.loads(stat["inputs_json"])
    st.latex(stat["formula_latex"])
    st.latex(rf"z = \frac{{{inputs['x']} - {inputs['x̄']}}}{{{inputs['s']}}} = {stat['result']}")
    st.caption(
        md(f"Threshold: |z| > {stat['threshold']} (n = {inputs['n']} prior published imports). {stat['interpretation']}")
    )


def _render_step_detail(
    step: str, row: dict, file_name: str, sql_log: list[dict], model_calls: list[dict], stat: dict | None,
) -> None:
    """What one step did: purpose, counts/timing, status message, SQL, and model calls."""
    status = row.get("status")
    st.html(
        '<div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:0.5rem;margin-bottom:0.5rem;">'
        f'  <span style="color:#475569;font-size:0.9rem;">{html.escape(STEP_DESCRIPTIONS.get(step, ""))}</span>'
        f'  {badge_html(status or "unknown", STATUS_TONE.get(status, "neutral"))}'
        '</div>'
    )
    seconds = step_seconds(row)
    c1, c2, c3, c4 = st.columns(4, gap="small")
    c1.metric("Rows in", row["rows_in"] if row["rows_in"] is not None else "—", border=True,
              help="Dash indicates an import-level step (not row-by-row).")
    c2.metric("Rows out", row["rows_out"] if row["rows_out"] is not None else "—", border=True)
    c3.metric("Rejected", row["rows_rejected"] or 0, border=True)
    c4.metric("Duration", "—" if seconds is None else (f"{seconds} s" if seconds else "<1 s"), border=True)

    if row.get("message"):
        st.info(md(row["message"]))

    if step == "decide" and stat:
        _render_decide(stat)

    step_sql = [r for r in sql_log if r["step"] == step]
    step_calls = [r for r in model_calls if r["step"] == step]

    if step_sql or step_calls:
        tabs_labels = []
        if step_sql:
            tabs_labels.append(f"SQL ({len(step_sql)})")
        if step_calls:
            tabs_labels.append(f"Model calls ({len(step_calls)})")
        inner_tabs = st.tabs(tabs_labels)
        tab_idx = 0

        if step_sql:
            with inner_tabs[tab_idx]:
                for r in step_sql:
                    st.code(r["sql_text"], language="sql")
                    st.caption(md(f"params: {r['params_json']}  ·  {r['rows_affected']} row(s)  ·  {r['duration_ms']} ms"))
            tab_idx += 1

        if step_calls:
            with inner_tabs[tab_idx]:
                calls_df = pd.DataFrame([
                    {
                        "Task": r["task"],
                        "Expert": r["expert"],
                        "Route reason": r["route_reason"],
                        "Confidence": r["confidence"],
                        "Tokens": (r["input_tokens"] or 0) + (r["output_tokens"] or 0),
                        "Est. cost": r["estimated_cost_usd"],
                        "Outcome": r["outcome"],
                    }
                    for r in step_calls
                ])
                st.dataframe(
                    calls_df,
                    hide_index=True,
                    use_container_width=True,
                    column_config={
                        "Confidence": st.column_config.NumberColumn(format="%.2f"),
                        "Tokens": st.column_config.NumberColumn(format="%d"),
                        "Est. cost": st.column_config.NumberColumn(format="$%.5f"),
                    },
                )
                if step == "classify":
                    st.latex(r"\mathrm{confidence} = \frac{p_{\max} - 1/n}{1 - 1/n}")


def _review_controls(incident_id: str) -> None:
    """Release/Reject controls for one held import."""
    sent = st.session_state.setdefault("sent_reviews", {})
    if incident_id in sent:
        st.info(
            f"{sent[incident_id]} — sent to GitHub Actions. Updates appear here once the review workflow applies it."
        )
        return
    if CLOUD and not (CLOUD.actions_token and CLOUD.reviewer_passcode):
        st.caption("Review controls are disabled: `GH_ACTIONS_TOKEN` and `REVIEWER_PASSCODE` aren't configured.")
        return

    cols = st.columns([2.5, 2, 1, 1] if CLOUD else [3, 1, 1], gap="small")
    name = cols[0].text_input(
        "Your name",
        key=f"name-{incident_id}",
        label_visibility="collapsed",
        placeholder="Reviewer name (required)",
    )
    passcode = (
        cols[1].text_input(
            "Reviewer passcode",
            key=f"code-{incident_id}",
            type="password",
            label_visibility="collapsed",
            placeholder="Reviewer passcode",
        )
        if CLOUD
        else ""
    )
    release_col, reject_col = cols[-2], cols[-1]
    if release_col.button("Release", key=f"{DECISIONS[0]}-{incident_id}", type="primary",
                          disabled=not name.strip(), use_container_width=True):
        if CLOUD:
            _dispatch(CLOUD, incident_id, DECISIONS[0], name.strip(), passcode)
        else:
            _resolve(incident_id, DECISIONS[0], name.strip())
    if reject_col.button("Reject", key=f"{DECISIONS[1]}-{incident_id}",
                         disabled=not name.strip(), use_container_width=True):
        if CLOUD:
            _dispatch(CLOUD, incident_id, DECISIONS[1], name.strip(), passcode)
        else:
            _resolve(incident_id, DECISIONS[1], name.strip())


def _dispatch(cloud: CloudConfig, incident_id: str, decision: str, reviewer: str, passcode: str) -> None:
    if not passcode_ok(passcode, cloud.reviewer_passcode):
        st.session_state["flash"] = ("error", "Wrong reviewer passcode; nothing was sent.")
        st.rerun()
    try:
        send_dispatch(workflow_dispatch_request(
            cloud.repo, cloud.actions_token, REVIEW_WORKFLOW,
            {"incident_id": incident_id, "decision": decision, "reviewer": reviewer},
        ))
    except (urllib.error.URLError, RuntimeError) as exc:
        st.session_state["flash"] = ("error", f"Couldn't start the review workflow: {exc}")
        st.rerun()
    st.session_state["sent_reviews"][incident_id] = f"{decision.capitalize()} by {reviewer}"
    st.session_state["flash"] = ("success", f"{incident_id}: {decision} by {reviewer}, sent.")
    st.rerun()


def _resolve(incident_id: str, decision: str, decided_by: str) -> None:
    wconn = write_connection()
    try:
        resolve(wconn, incident_id, decision, decided_by)
        st.session_state["flash"] = ("success", f"{incident_id} {decision} by {decided_by}.")
    except ReleaseError as exc:
        st.session_state["flash"] = ("error", str(exc))
    finally:
        wconn.close()
    st.rerun()


def _render_live_body() -> None:
    conn = get_connection()
    if conn is None:
        empty_state(
            "No pipeline runs yet",
            "Start the agent locally or use the Demo runner in the sidebar to watch imports flow through the pipeline.",
            icon="⚡",
        )
        return
    run = latest_run(conn)
    if run is None:
        empty_state("No imports processed yet", "Waiting for the first file to land in inbox/.", icon="📥")
        return

    run_id, file_name = run["run_id"], run["file_name"]
    step_rows = step_rows_for_run(conn, run_id)
    outcome = decision_outcome_for_run(conn, run_id)

    # --- Open holds (always pinned at top) ---
    held_list = list_held(conn)
    for held in held_list:
        with st.container(border=True):
            st.warning(
                f"**Held for human review:** `{held['file_name']}` "
                + md(f"(cheapest nonstop ${held['cheapest_nonstop_usd']:.2f}) — {held['detail']}"),
                icon="⚠️",
            )
            _review_controls(held["incident_id"])
            with st.expander(f"Why `{held['file_name']}` was held (z-score formula & SQL)"):
                held_sql = sql_log_for_run(conn, held["run_id"])
                _render_decide(stat_for_run(conn, held["run_id"]))
                for r in held_sql:
                    if r["step"] in ("decide", "act"):
                        st.code(r["sql_text"], language="sql")
                        st.caption(md(f"{r['step']}  ·  params: {r['params_json']}  ·  {r['rows_affected']} row(s)"))

    # --- Latest import header ---
    outcome_badge = (
        badge_html("Published", "success") if outcome == "publish"
        else badge_html("Held for review", "warning") if outcome == "hold_and_alert"
        else badge_html("In progress", "info")
    )
    finished = max((r["finished_at"] for r in step_rows.values() if r.get("finished_at")), default=None)
    finished_txt = f"Finished {fmt_ts(finished)}" if finished else "Running"

    st.html(
        '<div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:0.5rem;margin:0.25rem 0 0.5rem 0;">'
        '  <div style="display:flex;flex-wrap:wrap;align-items:center;gap:0.5rem;">'
        '    <span style="font-size:0.95rem;font-weight:700;color:#0F172A;">Latest import</span>'
        f'    <span class="fw-file-chip">{html.escape(file_name)}</span>'
        f'    {outcome_badge}'
        '  </div>'
        f'  <span style="font-size:0.82rem;color:#64748B;">{html.escape(finished_txt)}</span>'
        '</div>'
    )

    if CLOUD:
        if finished:
            ago = int((datetime.now(timezone.utc) - datetime.fromisoformat(finished)).total_seconds())
            st.caption(f"Cloud replay mode ({REPLAY_STEP_SECONDS}s per step) · completed {ago}s ago.")
        chart_rows, chart_outcome = replay_frame(step_rows, outcome, int(time.time() // REPLAY_STEP_SECONDS))
    else:
        chart_rows, chart_outcome = step_rows, outcome

    # 1) Crisp 9-step visual stepper
    _render_stepper(chart_rows)

    # 2) Full Graphviz flow diagram inside a neat card
    with st.expander("Pipeline flow diagram (Graphviz)", expanded=True):
        st.graphviz_chart(build_flow_dot(chart_rows, chart_outcome), use_container_width=True)

    sql_log = sql_log_for_run(conn, run_id)
    model_calls = model_calls_for_run(conn, run_id)
    stat = stat_for_run(conn, run_id)

    # 3) Active / Current step spotlight
    now = current_step(chart_rows)
    if now:
        present = [s for s in STEPS if s in step_rows]
        heading = f"Now showing: {STEP_LABELS[now]} (step {present.index(now) + 1} of {len(present)})"
        if CLOUD:
            heading += f" · next step in {REPLAY_STEP_SECONDS - int(time.time() % REPLAY_STEP_SECONDS)}s"
        with st.container(border=True):
            st.markdown(f"##### {heading}")
            _render_step_detail(now, step_rows[now], file_name, sql_log, model_calls, stat)

    # 4) Every step expandable audit trail
    st.markdown("##### Step-by-step audit trail")
    for step in STEPS:
        row = step_rows.get(step)
        if row is None:
            continue
        icon = STATUS_ICON.get(row["status"], "○")
        sec = step_seconds(row)
        dur = "<1s" if sec == 0 else (f"{sec}s" if sec is not None else "")
        msg = (row["message"] or "").strip()
        summary = f"{icon} **{STEP_LABELS[step]}**"
        if dur:
            summary += f" · {dur}"
        if msg:
            summary += f" — {msg}"
        with st.expander(md(summary)):
            _render_step_detail(step, row, file_name, sql_log, model_calls, stat)


# ---------------------------------------------------------------------------
# Page shell
# ---------------------------------------------------------------------------

mode_subtitle = (
    "Cloud mode replays the latest GitHub Actions run step by step (new data arrives about once per minute)."
    if CLOUD
    else "Live local view of every pipeline step, SQL query, model call, and anomaly check."
)

head_left, head_right = st.columns([4, 1.2], vertical_alignment="center")
with head_left:
    page_header(
        "Live Run",
        mode_subtitle,
        badge=("Cloud replay", "info") if CLOUD else ("Live local", "success"),
    )
with head_right:
    auto_refresh = st.toggle("Auto-refresh (5s)", value=True, help="Pause to inspect SQL or model logs without reloading.")

flash = st.session_state.pop("flash", None)
if flash:
    kind, message = flash
    (st.success if kind == "success" else st.error)(message)

@st.fragment(run_every=5)
def _live_auto() -> None:
    _render_live_body()


if auto_refresh:
    _live_auto()
else:
    _render_live_body()
