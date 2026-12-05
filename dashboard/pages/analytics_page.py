"""Analytics page: grouped statistical methods, pipeline forecast & backtest, and trigger evaluation.

Locally `python scripts/run_analytics.py` (re)computes everything shown here; in the cloud
the pipeline updates it every minute.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from dashboard.analytics_page import (  # noqa: E402
    latest_analytics_run_id,
    sql_for_run,
    stats_for_run,
    trigger_precision_recall,
)
from dashboard.db import data_file, get_connection  # noqa: E402
from dashboard.fmt import md  # noqa: E402
from dashboard.ui import empty_state, page_header  # noqa: E402

METHOD_META = {
    "descriptive-ci": (
        "Descriptive Statistics (95% Confidence Intervals)",
        "Mean nonstop fare and 95% t-distribution confidence intervals across carriers and departure weeks.",
        ["fare_by_carrier.png", "fare_by_week.png"],
    ),
    "welch-t-test": (
        "Weekend vs. Midweek Fares (Welch's t-test)",
        "Two-sample Welch t-test checking whether weekend departures cost significantly more than midweek flights.",
        ["weekend_vs_midweek.png"],
    ),
    "correlation-regression": (
        "Correlation & Linear Regression",
        "Pearson correlation (r) and ordinary least-squares trend against booking lead time and remaining seats.",
        ["fare_vs_seats_left.png", "fare_vs_days_to_departure.png"],
    ),
}

conn = get_connection()
if conn is None:
    page_header("Analytics", "Statistical tests, time-series forecast, and anomaly trigger evaluation.")
    empty_state("No database yet", "Run the agent or start a local demo from the sidebar to generate analytics.", icon="📊")
    st.stop()

run_id = latest_analytics_run_id(conn)
page_header(
    "Analytics",
    "Statistical tests over published (gold) fares, pipeline import forecast, and anomaly trigger precision/recall.",
    badge=(f"Run {run_id.removeprefix('run-analytics-')}", "info") if run_id else None,
)

if run_id is None:
    empty_state(
        "No analytics batch logged yet",
        "Run `python scripts/run_analytics.py` locally to compute statistics and charts.",
        icon="📊",
    )
    st.stop()

stats = stats_for_run(conn, run_id)
sql_rows = sql_for_run(conn, run_id)

grouped: dict[str, list[dict]] = defaultdict(list)
method_order: list[str] = []
for s in stats:
    m = s["method"]
    if m not in grouped:
        method_order.append(m)
    grouped[m].append(s)

tab_stats, tab_forecast, tab_trigger = st.tabs([
    "📐 Statistical tests",
    "📈 Pipeline forecast",
    "🎯 Trigger evaluation",
])

with tab_stats:
    for method in method_order:
        rows = grouped[method]
        title, desc, chart_names = METHOD_META.get(
            method, (method.replace("-", " ").title(), "", [])
        )
        with st.container(border=True):
            st.markdown(f"#### {title}")
            if desc:
                st.caption(desc)
            st.latex(rows[0]["formula_latex"])

            if method == "descriptive-ci":
                summary_rows = []
                for r in rows:
                    inp = json.loads(r["inputs_json"])
                    group_label = r["interpretation"].split(":", 1)[0].strip()
                    summary_rows.append({
                        "Group": group_label,
                        "Mean fare": inp.get("x̄", r["result"]),
                        "Std dev": inp.get("s"),
                        "95% CI low": inp.get("lower"),
                        "95% CI high": inp.get("upper"),
                        "Margin (±)": inp.get("margin"),
                        "Quotes (n)": inp.get("n"),
                    })
                st.dataframe(
                    pd.DataFrame(summary_rows),
                    hide_index=True,
                    use_container_width=True,
                    column_config={
                        "Mean fare": st.column_config.NumberColumn(format="$%.2f"),
                        "Std dev": st.column_config.NumberColumn(format="$%.2f"),
                        "95% CI low": st.column_config.NumberColumn(format="$%.2f"),
                        "95% CI high": st.column_config.NumberColumn(format="$%.2f"),
                        "Margin (±)": st.column_config.NumberColumn(format="$%.2f"),
                        "Quotes (n)": st.column_config.NumberColumn(format="%d"),
                    },
                )
            else:
                for r in rows:
                    inp = json.loads(r["inputs_json"])
                    p_val = inp.get("p")
                    if p_val is not None and p_val < 0.05:
                        st.success(md(r["interpretation"]))
                    else:
                        st.info(md(r["interpretation"]))

            charts = [data_file(f"exports/images/{name}") for name in chart_names]
            charts = [p for p in charts if p]
            if len(charts) == 1:
                c_img, _ = st.columns([1.15, 0.85])
                c_img.image(str(charts[0]), use_container_width=True)
            elif len(charts) > 1:
                cols = st.columns(len(charts), gap="medium")
                for col, chart_path in zip(cols, charts):
                    col.image(str(chart_path), use_container_width=True)

            with st.expander("Calculation inputs & SQL"):
                for r in rows:
                    label = r["interpretation"].split(":", 1)[0].strip()
                    st.caption(f"**{label}** (result = `{r['result']}`"
                               + (f", threshold = `{r['threshold']}`" if r["threshold"] is not None else "") + ")")
                    st.json(json.loads(r["inputs_json"]))
                if sql_rows:
                    st.markdown("**SQL queries**")
                    for sr in sql_rows:
                        st.code(sr["sql_text"], language="sql")

with tab_forecast:
    forecast_path = data_file("exports/images/forecast.png")
    if forecast_path:
        with st.container(border=True):
            st.markdown("#### Holt-Winters Import Forecast (95% prediction interval)")
            st.image(str(forecast_path), use_container_width=True)
            f1, f2 = st.columns(2)
            with f1:
                st.latex(r"\hat{y}_{t+h} \pm 1.96\,\hat{\sigma}_h")
            with f2:
                st.latex(
                    r"\mathrm{MAE} = \frac{1}{n}\sum_t |y_t - \hat{y}_t|, \qquad "
                    r"\mathrm{MAPE} = \frac{100}{n}\sum_t \left|\frac{y_t - \hat{y}_t}{y_t}\right|"
                )
    else:
        empty_state(
            "Pipeline import forecast needs 21+ published imports",
            "This forecast models cheapest fares across pipeline imports (distinct from Google Flights' 60-day fare outlook on the Fares page). "
            "Run a 30-minute demo from the sidebar to accumulate enough imports.",
            icon="📈",
        )

with tab_trigger:
    pr = trigger_precision_recall(conn, data_file("generator_log.csv"))
    if pr is None:
        empty_state(
            "No ground-truth trigger evaluation available",
            "Trigger precision and recall require simulated imports recorded in generator_log.csv matched against anomaly decisions.",
            icon="🎯",
        )
    else:
        c1, c2, c3 = st.columns(3, gap="small")
        c1.metric("Precision", f"{pr['precision']:.1%}" if pr["precision"] is not None else "n/a", border=True)
        c2.metric("Recall", f"{pr['recall']:.1%}" if pr["recall"] is not None else "n/a", border=True)
        c3.metric("Matched imports", pr["matched"], border=True)

        st.markdown("##### Confusion matrix")
        cm = pd.DataFrame(
            [
                {"Actual": "Seeded anomaly", "Held (predicted anomaly)": pr["tp"], "Published (predicted normal)": pr["fn"]},
                {"Actual": "Normal import", "Held (predicted anomaly)": pr["fp"], "Published (predicted normal)": pr["tn"]},
            ]
        )
        st.dataframe(cm, hide_index=True, use_container_width=True)
        st.latex(r"\mathrm{precision} = \frac{TP}{TP + FP}, \qquad \mathrm{recall} = \frac{TP}{TP + FN}")
