"""Governance page: safety switches, daily budget, gold-set accuracy, review queue, incidents, and docs."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from agent.config import PROJECT_ROOT, load_settings  # noqa: E402
from dashboard.db import get_connection  # noqa: E402
from dashboard.governance import budget_status, gold_set_scores, open_review_queue, recent_incidents  # noqa: E402
from dashboard.ui import empty_state, fmt_ts, page_header  # noqa: E402

settings = load_settings()
page_header(
    "Governance & Safety",
    "Model guardrails, daily token budget, gold-set evaluation accuracy, human review queue, and incident log.",
    badge=("Kill switch ON", "warning") if settings.kill_switch else ("Guardrails active", "success"),
)

conn = get_connection()
if conn is None:
    empty_state("No database yet", "Run the agent or start a local demo from the sidebar to view governance telemetry.", icon="🛡️")
    st.stop()

# --- Guardrail Controls Overview ---
c1, c2, c3, c4 = st.columns(4, gap="small")
c1.metric(
    "Kill switch",
    "ON" if settings.kill_switch else "Off",
    delta="Rules only (free)" if settings.kill_switch else "AI experts active",
    delta_color="off",
    delta_arrow="off",
    border=True,
)
c2.metric(
    "Classifier (Jev)",
    "Enabled" if settings.jev_enabled else "Fallback",
    delta=settings.jev_model if settings.jev_enabled else "Claude stand-in",
    delta_color="off",
    delta_arrow="off",
    border=True,
)
c3.metric(
    "Extractor (Clairic)",
    "Enabled" if settings.clairic_enabled else "Off",
    delta="Workers AI first pass" if settings.clairic_enabled else settings.extract_model,
    delta_color="off",
    delta_arrow="off",
    border=True,
)
c4.metric(
    "Extract prompt",
    Path(settings.extract_prompt).name,
    delta=f"Min conf: {settings.category_confidence_min:.0%}",
    delta_color="off",
    delta_arrow="off",
    border=True,
)

st.write("")

# --- Daily Token Budget ---
with st.container(border=True):
    st.markdown("##### Daily token budget (UTC)")
    budget = budget_status(conn, settings.max_tokens_per_day)
    pct = min(budget["fraction"], 1.0)
    remaining = max(budget["max_tokens"] - budget["tokens_used"], 0)

    b1, b2, b3 = st.columns(3, gap="small")
    b1.metric("Tokens used today", f"{budget['tokens_used']:,}", delta=f"{pct:.1%} of daily cap", delta_color="off", delta_arrow="off")
    b2.metric("Remaining today", f"{remaining:,}", delta=f"Cap: {budget['max_tokens']:,}", delta_color="off", delta_arrow="off")
    b3.metric("Estimated spend today", f"${budget['cost_usd']:.4f}")

    st.progress(pct)
    st.caption(
        "Rules-only calls, cached replies, and Jev calls logged at \\$0 show \\$0.0000 spend. "
        "Gold-set evaluation runs use a separate SQLite database so they never consume the production daily cap."
    )

# --- Gold-Set Evaluation ---
st.markdown("##### Gold-set evaluation scores")
scores = gold_set_scores(conn)
if not scores:
    empty_state(
        "No gold-set evaluations recorded in this database",
        "Score experts against the 50-record gold set via the gold-set workflow or scripts/evaluate_gold_set.py.",
        icon="🏅",
    )
else:
    gs_df = pd.DataFrame([
        {
            "Expert": expert,
            "Field accuracy": s["field_accuracy"],
            "Category accuracy": s["category_accuracy"],
            "Injection detection": s["injection_accuracy"],
            "Brier score": s.get("brier"),
            "Invented values": s.get("invented"),
            "Records (n)": s["n"],
            "Scored at": fmt_ts(s["computed_at"]),
        }
        for expert, s in scores.items()
    ])
    st.dataframe(
        gs_df,
        hide_index=True,
        use_container_width=True,
        column_config={
            "Field accuracy": st.column_config.NumberColumn(format="%.1%"),
            "Category accuracy": st.column_config.NumberColumn(format="%.1%"),
            "Injection detection": st.column_config.NumberColumn(format="%.1%"),
            "Brier score": st.column_config.NumberColumn(format="%.4f", help="0.0000 = perfectly calibrated probabilities."),
            "Invented values": st.column_config.NumberColumn(format="%d"),
            "Records (n)": st.column_config.NumberColumn(format="%d"),
        },
    )
    with st.expander("Calibration formula (Brier score)"):
        st.latex(r"\mathrm{BS} = \frac{1}{N}\sum_{i=1}^{N} (p_i - o_i)^2")
        st.caption("0 = perfect calibration. Only the summary Brier score is persisted in stats_log.")

# --- Review Queue & Incidents ---
r_col, i_col = st.columns(2, gap="medium")

with r_col:
    st.markdown("##### Open review queue")
    queue = open_review_queue(conn)
    if queue:
        q_df = pd.DataFrame(queue)
        if "opened_at" in q_df.columns:
            q_df["opened_at"] = q_df["opened_at"].map(fmt_ts)
        st.dataframe(
            q_df,
            hide_index=True,
            use_container_width=True,
            column_config={
                "confidence": st.column_config.NumberColumn("Confidence", format="%.2f"),
            },
        )
    else:
        empty_state(
            "Review queue is clear",
            "No low-confidence classification records are waiting for human review.",
            icon="✅",
            ok=True,
        )

with i_col:
    st.markdown("##### Recent incidents (last 50)")
    incidents = recent_incidents(conn)
    if incidents:
        inc_df = pd.DataFrame(incidents)
        for col in ("opened_at", "closed_at"):
            if col in inc_df.columns:
                inc_df[col] = inc_df[col].map(fmt_ts)
        st.dataframe(inc_df, hide_index=True, use_container_width=True)
    else:
        empty_state(
            "No incidents recorded",
            "No anomaly holds, prompt-injection quarantines, budget caps, or failures have triggered.",
            icon="✅",
            ok=True,
        )

# --- Interactive Project Docs ---
st.divider()
st.markdown("##### Project documentation")
doc_files = [
    ("Project guide & architecture (`CLAUDE.md`)", PROJECT_ROOT / "CLAUDE.md"),
    ("Cloud deployment setup (`docs/cloud-setup.md`)", PROJECT_ROOT / "docs" / "cloud-setup.md"),
    ("Daily report routine (`docs/routine.md`)", PROJECT_ROOT / "docs" / "routine.md"),
]
for label, path in doc_files:
    if path.exists():
        with st.expander(label, expanded=False):
            st.markdown(path.read_text(encoding="utf-8"))
