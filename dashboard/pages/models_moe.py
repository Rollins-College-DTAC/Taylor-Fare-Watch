"""Models (MoE) page: which expert handled what and when, with clean visual encodings."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from dashboard.db import get_connection  # noqa: E402
from dashboard.moe import model_calls, per_expert_summary, task_expert_flow  # noqa: E402
from dashboard.ui import empty_state, fmt_duration, fmt_ts, page_header  # noqa: E402

page_header(
    "Models (Mixture of Experts)",
    "How the application-level router dispatches classification, extraction, escalation, and news-tone tasks across experts.",
)

conn = get_connection()
if conn is None:
    empty_state("No database yet", "Run the agent or start a local demo from the sidebar to see model routing.", icon="🧠")
    st.stop()

calls = model_calls(conn)
if not calls:
    empty_state("No model calls logged yet", "Once the agent processes an import or rates headlines, routing metrics appear here.", icon="🧠")
    st.stop()

summary = per_expert_summary(conn)
total_calls = sum(r["calls"] for r in summary)
total_tokens = sum(r["total_tokens"] or 0 for r in summary)
total_cost = sum(r["total_cost_usd"] or 0.0 for r in summary)

k1, k2, k3, k4 = st.columns(4, gap="small")
k1.metric("Total model calls", f"{total_calls:,}", border=True)
k2.metric("Active experts", len(summary), border=True)
k3.metric("Total tokens", f"{total_tokens:,}", border=True)
k4.metric("Estimated cost", f"${total_cost:.4f}", border=True)

st.write("")

# --- Charts ---
df = pd.DataFrame(calls)
df["called_at_dt"] = pd.to_datetime(df["called_at"], utc=True)
df["tokens"] = df["input_tokens"].fillna(0) + df["output_tokens"].fillna(0)
df["conf_plot"] = df["confidence"].fillna(0.5)

c_left, c_right = st.columns([1.35, 1], gap="medium")

with c_left:
    st.markdown("##### Expert activity timeline")
    swimlane = (
        alt.Chart(df)
        .mark_circle(opacity=0.72, stroke="#FFFFFF", strokeWidth=0.6)
        .encode(
            x=alt.X(
                "called_at_dt:T",
                title="Time (UTC)",
                scale=alt.Scale(padding=18),
                axis=alt.Axis(format="%b %d %H:%M", labelAngle=-20, tickCount=6),
            ),
            y=alt.Y("expert:N", title="Expert", axis=alt.Axis(labelLimit=180)),
            color=alt.Color("task:N", title="Task", legend=alt.Legend(orient="top", columns=4, title=None)),
            size=alt.Size(
                "conf_plot:Q",
                title="Confidence",
                scale=alt.Scale(domain=[0, 1], range=[40, 160]),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("called_at_dt:T", title="Time (UTC)", format="%b %d, %H:%M:%S"),
                alt.Tooltip("expert:N", title="Expert"),
                alt.Tooltip("task:N", title="Task"),
                alt.Tooltip("route_reason:N", title="Route reason"),
                alt.Tooltip("confidence:Q", title="Confidence", format=".2f"),
                alt.Tooltip("latency_ms:Q", title="Latency (ms)", format=",.0f"),
                alt.Tooltip("tokens:Q", title="Tokens", format=",.0f"),
                alt.Tooltip("outcome:N", title="Outcome"),
            ],
        )
        .properties(height=300)
        .configure_view(stroke=None)
    )
    st.altair_chart(swimlane, use_container_width=True)

with c_right:
    st.markdown("##### Calls by task & expert")
    flow = pd.DataFrame(task_expert_flow(conn))
    flow["task_label"] = flow["task"].str.replace("_", " ").str.capitalize()
    bar = (
        alt.Chart(flow)
        .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
        .encode(
            y=alt.Y("task_label:N", title="Task", sort="-x", axis=alt.Axis(labelLimit=160)),
            x=alt.X("calls:Q", title="Calls", axis=alt.Axis(format=",d")),
            color=alt.Color(
                "expert:N",
                title="Expert",
                legend=alt.Legend(orient="top", direction="vertical", columns=1, title=None, rowPadding=2),
            ),
            tooltip=[
                alt.Tooltip("task_label:N", title="Task"),
                alt.Tooltip("expert:N", title="Expert"),
                alt.Tooltip("calls:Q", title="Calls", format=",d"),
            ],
        )
        .properties(height=300)
        .configure_view(stroke=None)
    )
    st.altair_chart(bar, use_container_width=True)

# --- Per-expert summary table ---
st.markdown("##### Per-expert performance")
summary_df = pd.DataFrame([
    {
        "Expert": r["expert"],
        "Calls": r["calls"],
        "Avg latency": fmt_duration(r["avg_latency_ms"]),
        "Avg confidence": f"{r['avg_confidence']:.1%}" if r["avg_confidence"] is not None else "—",
        "Total tokens": r["total_tokens"] or 0,
        "Est. cost": r["total_cost_usd"] or 0.0,
    }
    for r in summary
])
st.dataframe(
    summary_df,
    hide_index=True,
    use_container_width=True,
    column_config={
        "Calls": st.column_config.NumberColumn(format="localized"),
        "Total tokens": st.column_config.NumberColumn(format="localized"),
        "Est. cost": st.column_config.NumberColumn(format="$%.4f"),
    },
)

with st.expander(f"Raw model_usage_log (most recent {len(df):,} calls)"):
    raw_view = df.drop(columns=["called_at_dt", "conf_plot"]).copy()
    raw_view["called_at"] = raw_view["called_at"].map(fmt_ts)
    st.dataframe(
        raw_view,
        hide_index=True,
        use_container_width=True,
        column_config={
            "estimated_cost_usd": st.column_config.NumberColumn("Cost (USD)", format="$%.5f"),
            "confidence": st.column_config.NumberColumn("Confidence", format="%.2f"),
            "latency_ms": st.column_config.NumberColumn("Latency (ms)", format="%.0f"),
        },
    )
