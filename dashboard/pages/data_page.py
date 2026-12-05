"""Data page: clean gold quotes with horizontal filters, data-quality metrics, and import cadence."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from dashboard.data_page import carriers, data_quality_metrics, fetch_gold_quotes, imports_per_minute  # noqa: E402
from dashboard.db import get_connection  # noqa: E402
from dashboard.ui import PALETTE, empty_state, fmt_date, fmt_ts, page_header  # noqa: E402

page_header(
    "Data Explorer",
    "Published (gold) fare quotes, ingestion volume, and field-level data quality metrics.",
)

conn = get_connection()
if conn is None:
    empty_state("No database yet", "Run the agent or start a local demo from the sidebar to populate data.", icon="🗂️")
    st.stop()

metrics = data_quality_metrics(conn)
carrier_list = carriers(conn)

c1, c2, c3, c4 = st.columns(4, gap="small")
c1.metric("Clean rows (quotes)", f"{metrics['total_clean_rows']:,}", delta="Published gold", delta_color="off", delta_arrow="off", border=True)
c2.metric("Quarantined rows", f"{metrics['total_quarantined_rows']:,}", delta="Filtered at validate", delta_color="off", delta_arrow="off", border=True)
c3.metric(
    "Quarantine rate",
    f"{metrics['quarantine_rate']:.1%}",
    delta="Healthy" if metrics["quarantine_rate"] < 0.05 else "Elevated",
    delta_color="normal" if metrics["quarantine_rate"] < 0.05 else "inverse",
    delta_arrow="off",
    border=True,
)
c4.metric("Carriers tracked", len(carrier_list), delta="Distinct airlines", delta_color="off", delta_arrow="off", border=True)

st.write("")

# --- Quality & Ingestion Overview ---
q_left, q_right = st.columns([1.35, 1], gap="medium")

with q_left:
    st.markdown("##### Imports by minute")
    per_minute = imports_per_minute(conn)
    if per_minute:
        pm_df = pd.DataFrame(per_minute)
        pm_df["label"] = pm_df["minute"].map(lambda m: fmt_ts(m + ":00+00:00").replace(" UTC", ""))
        chart = (
            alt.Chart(pm_df)
            .mark_bar(color=PALETTE["primary"], cornerRadiusTopLeft=5, cornerRadiusTopRight=5, size=28)
            .encode(
                x=alt.X("label:N", sort=None, title="Minute (UTC)", axis=alt.Axis(labelAngle=-25)),
                y=alt.Y("imports:Q", title="Imports", axis=alt.Axis(tickMinStep=1, format="d")),
                tooltip=[
                    alt.Tooltip("label:N", title="Minute (UTC)"),
                    alt.Tooltip("imports:Q", title="Imports", format="d"),
                ],
            )
            .properties(height=230)
            .configure_view(stroke=None)
        )
        st.altair_chart(chart, use_container_width=True)
    else:
        empty_state("No imports yet", "Ingestion volume per minute will appear once files are processed.")

with q_right:
    st.markdown("##### Field completeness")
    null_rows = [
        {"Field": field.replace("_", " ").capitalize(), "Completeness": (1.0 - rate) * 100.0, "Null rate": rate * 100.0}
        for field, rate in metrics["null_rates"].items()
    ]
    st.dataframe(
        pd.DataFrame(null_rows),
        hide_index=True,
        use_container_width=True,
        height=230,
        column_config={
            "Completeness": st.column_config.ProgressColumn("Complete", min_value=0, max_value=100, format="%.1f%%"),
            "Null rate": st.column_config.NumberColumn("Null %", format="%.1f%%"),
        },
    )

st.divider()
st.markdown("##### Published quotes (gold)")

# --- Compact Horizontal Filter Bar ---
f1, f2, f3, f4 = st.columns([1.2, 1.5, 1, 1], vertical_alignment="bottom", gap="small")
carrier = f1.selectbox("Carrier", ["All"] + carrier_list)
search = f2.text_input("Search flight, origin, or cabin", placeholder="e.g. F944, ORD, economy")
nonstop_only = f3.toggle("Nonstop only", value=False)
show_internal = f4.toggle("Internal IDs", value=False, help="Show run_id, file_name, quote_id, and row_index columns.")

quotes = fetch_gold_quotes(conn, carrier=None if carrier == "All" else carrier, nonstop_only=nonstop_only)
df = pd.DataFrame(quotes)

if not df.empty and search.strip():
    needle = search.strip().lower()
    mask = pd.Series(False, index=df.index)
    for col in ("flight_number", "carrier_code", "origin", "destination", "cabin", "category", "quote_id"):
        if col in df.columns:
            mask |= df[col].fillna("").astype(str).str.lower().str.contains(needle, regex=False)
    df = df[mask]

bar_l, bar_r = st.columns([3, 1], vertical_alignment="center")
bar_l.caption(f"Showing **{len(df):,}** published quote(s).")

if df.empty:
    empty_state("No matching quotes", "Adjust the carrier, search term, or nonstop filter to see published quotes.", icon="🔍")
else:
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    bar_r.download_button("Download CSV", data=csv_bytes, file_name="fare_watch_gold_quotes.csv", mime="text/csv", use_container_width=True)

    view = df.copy()
    if "depart_date" in view.columns:
        view["depart_date"] = view["depart_date"].map(fmt_date)
    if "loaded_at" in view.columns:
        view["loaded_at"] = view["loaded_at"].map(fmt_ts)
    if "nonstop" in view.columns:
        view["nonstop"] = view["nonstop"].map(lambda v: bool(v) if pd.notna(v) else None)

    primary_cols = [
        c for c in (
            "depart_date", "carrier_code", "flight_number", "origin", "destination",
            "fare_amount_usd", "cabin", "nonstop", "seats_left", "category", "loaded_at",
        )
        if c in view.columns
    ]
    internal_cols = [c for c in view.columns if c not in primary_cols]
    cols_to_show = primary_cols + internal_cols if show_internal else primary_cols

    st.dataframe(
        view[cols_to_show],
        hide_index=True,
        use_container_width=True,
        height=420,
        column_config={
            "depart_date": st.column_config.TextColumn("Departure"),
            "carrier_code": st.column_config.TextColumn("Carrier"),
            "flight_number": st.column_config.TextColumn("Flight"),
            "origin": st.column_config.TextColumn("Origin"),
            "destination": st.column_config.TextColumn("Dest."),
            "fare_amount_usd": st.column_config.NumberColumn("Fare (USD)", format="$%.2f"),
            "cabin": st.column_config.TextColumn("Cabin"),
            "nonstop": st.column_config.CheckboxColumn("Nonstop"),
            "seats_left": st.column_config.NumberColumn("Seats", format="%d"),
            "category": st.column_config.TextColumn("Category"),
            "loaded_at": st.column_config.TextColumn("Loaded"),
        },
    )
