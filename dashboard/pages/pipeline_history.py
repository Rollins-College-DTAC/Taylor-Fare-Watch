"""Pipeline history page: run summaries, step durations in pipeline order, and per-run drill-down."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from dashboard.db import get_connection  # noqa: E402
from dashboard.flowchart import STEP_LABELS, STEPS, step_seconds  # noqa: E402
from dashboard.fmt import md  # noqa: E402
from dashboard.live_run import sql_log_for_run, step_rows_for_run  # noqa: E402
from dashboard.pipeline_history import recent_run_ids, run_summaries, step_durations  # noqa: E402
from dashboard.ui import empty_state, fmt_ts, page_header  # noqa: E402

page_header(
    "Pipeline History",
    "Execution history, step durations, and SQL audit trail across the most recent pipeline runs.",
)

conn = get_connection()
if conn is None:
    empty_state("No database yet", "Run the agent or start a local demo from the sidebar to see pipeline history.", icon="📜")
    st.stop()

run_ids = recent_run_ids(conn, limit=30)
if not run_ids:
    empty_state("No runs logged yet", "Each processed file creates a run record here.", icon="📜")
    st.stop()

raw_summaries = {r["run_id"]: r for r in run_summaries(conn, run_ids)}
ordered_summaries = [raw_summaries[rid] for rid in run_ids if rid in raw_summaries]

n_runs = len(ordered_summaries)
n_failed = sum(1 for r in ordered_summaries if r["had_failure"])
n_held = sum(1 for r in ordered_summaries if r["was_held"])
n_ok = n_runs - n_failed - n_held

k1, k2, k3, k4 = st.columns(4, gap="small")
k1.metric("Runs shown", n_runs, border=True)
k2.metric("Published / OK", n_ok, border=True)
k3.metric("Held for review", n_held, border=True)
k4.metric("Failed", n_failed, border=True)

st.write("")

# Build short human labels (#1 · Dec 2 22:48) for chart and selector
run_labels: dict[str, str] = {}
run_select_labels: dict[str, str] = {}
table_rows = []
for idx, r in enumerate(ordered_summaries, 1):
    rid = r["run_id"]
    ts_short = fmt_ts(r["started_at"]).replace(" UTC", "")
    status = "❌ Failed" if r["had_failure"] else ("⚠️ Held" if r["was_held"] else "✅ OK")
    run_labels[rid] = f"#{idx} · {ts_short}"
    run_select_labels[rid] = f"#{idx} · {ts_short} UTC — {r['file_name']} ({status})"
    table_rows.append({
        "Run": f"#{idx}",
        "Started (UTC)": fmt_ts(r["started_at"]),
        "File": r["file_name"],
        "Status": status,
        "Step rows in": r["rows_in"] or 0,
        "Step rows out": r["rows_out"] or 0,
        "Rejected": r["rows_rejected"] or 0,
    })

st.markdown(f"##### Last {n_runs} run(s)")
st.dataframe(
    pd.DataFrame(table_rows),
    hide_index=True,
    use_container_width=True,
    column_config={
        "Step rows in": st.column_config.NumberColumn(format="%d", help="Cumulative rows entering all steps of the run."),
        "Step rows out": st.column_config.NumberColumn(format="%d", help="Cumulative rows exiting all steps of the run."),
        "Rejected": st.column_config.NumberColumn(format="%d"),
    },
)

st.markdown("##### Step durations by run")
durations = pd.DataFrame(step_durations(conn, run_ids))
if not durations.empty:
    durations["run_label"] = durations["run_id"].map(run_labels)
    durations["step_order"] = durations["step"].map(lambda s: STEPS.index(s) if s in STEPS else 99)
    durations["step_label"] = durations["step"].map(lambda s: STEP_LABELS.get(s, s.capitalize()))
    order_domain = [STEP_LABELS[s] for s in STEPS]
    run_order = [run_labels[rid] for rid in run_ids if rid in run_labels]

    if durations["duration_ms"].sum() == 0:
        st.caption("All recorded steps finished in under 1 second (timestamps are stored at 1-second resolution).")
    else:
        dur_chart = (
            alt.Chart(durations)
            .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3, size=34)
            .encode(
                x=alt.X("run_label:N", sort=run_order, title="Run (UTC)", axis=alt.Axis(labelAngle=-20)),
                y=alt.Y("sum(duration_ms):Q", title="Duration (ms)", axis=alt.Axis(format=",d")),
                color=alt.Color("step_label:N", title="Step", sort=order_domain, legend=alt.Legend(orient="bottom")),
                order=alt.Order("step_order:Q", sort="ascending"),
                tooltip=[
                    alt.Tooltip("run_label:N", title="Run"),
                    alt.Tooltip("step_label:N", title="Step"),
                    alt.Tooltip("duration_ms:Q", title="Duration (ms)", format=",d"),
                ],
            )
            .properties(height=280)
            .configure_view(stroke=None)
        )
        st.altair_chart(dur_chart, use_container_width=True)
        st.caption("Steps are stacked in pipeline execution order (Detect → Act). Timestamps have 1-second precision, so sub-second steps show 0 ms.")

st.divider()
st.markdown("##### Inspect a run")
selected = st.selectbox(
    "Select run",
    options=list(reversed(run_ids)),
    format_func=lambda rid: run_select_labels.get(rid, rid),
    label_visibility="collapsed",
)

steps = step_rows_for_run(conn, selected)
step_table = []
for step in STEPS:
    row = steps.get(step)
    if not row:
        continue
    sec = step_seconds(row)
    step_table.append({
        "Step": STEP_LABELS.get(step, step.capitalize()),
        "Status": row["status"],
        "Rows in": row["rows_in"] if row["rows_in"] is not None else "—",
        "Rows out": row["rows_out"] if row["rows_out"] is not None else "—",
        "Rejected": row["rows_rejected"] or 0,
        "Duration": "—" if sec is None else (f"{sec} s" if sec else "<1 s"),
        "Message": row["message"] or "",
    })

st.dataframe(pd.DataFrame(step_table), hide_index=True, use_container_width=True)

sql_rows = sql_log_for_run(conn, selected)
with st.expander(f"SQL log for this run ({len(sql_rows)} statements)"):
    if not sql_rows:
        st.caption("No SQL statements logged for this run.")
    for r in sql_rows:
        st.code(r["sql_text"], language="sql")
        st.caption(md(f"{r['step']}  ·  params: {r['params_json']}  ·  {r['rows_affected']} row(s)  ·  {r['duration_ms']} ms"))
