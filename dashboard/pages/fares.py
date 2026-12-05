"""Fares page: best fare hero, Trip Score gauge, travel indicators, departure calendar,
price history with news & exchange rate, and fare outlook / tone correlation.

Everything here is read from the database. The SerpApi fetch saves fares and indicators;
`scripts/collect_indicators.py` refreshes the indicators alone without using search credits.
"""

from __future__ import annotations

import html
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from agent.indicators import in_hurricane_season  # noqa: E402
from dashboard.db import get_connection  # noqa: E402
from dashboard.fares import (  # noqa: E402
    best_fare, cheapest_over_time, daily_fares, holidays_by_day, jet_fuel, latest_insights, latest_row,
    past_lowest_fares, stored_news, stored_rates,
)
from dashboard.outlook import LAG_DAYS, daily_tone, fare_outlook, tone_by_link, tone_vs_fares  # noqa: E402
from dashboard.trip_score import (  # noqa: E402
    BANDS, advisory_part, band, exchange_part, fare_part, fuel_part, storms_part, trip_score,
)
from dashboard.ui import PALETTE, badge_html, empty_state, fmt_date, page_header  # noqa: E402


@st.cache_data(ttl=3600, show_spinner=False)
def cached_outlook(fares: tuple) -> dict | None:
    return fare_outlook([{"date": d, "usd": u} for d, u in fares])


DAYS_BACK = 60
BAND_COLORS = (PALETTE["rose"], PALETTE["amber"], PALETTE["emerald"])  # Wait, Fair, Good time to book


def money(usd: float) -> str:
    return "\\$" + f"{usd:,.0f}"


def _tone_badge(score: float | None) -> str:
    if score is None:
        return badge_html("Unrated", "neutral")
    if score >= 3.5:
        return badge_html(f"{score:.1f}/5 · Positive", "success")
    if score <= 2.5:
        return badge_html(f"{score:.1f}/5 · Negative", "error")
    return badge_html(f"{score:.1f}/5 · Neutral", "neutral")


def _stagger_news_by_day(stories: list[dict]) -> list[dict]:
    """Group stories published on the same calendar day into one chart marker and stagger
    marker heights cleanly so labels never overlap even when headlines cluster."""
    by_day: dict[str, list[tuple[int, dict]]] = {}
    for i, s in enumerate(stories, 1):
        if not s.get("published"):
            continue
        day_key = s["published"].strftime("%Y-%m-%d")
        by_day.setdefault(day_key, []).append((i, s))

    grouped = []
    for day_key in sorted(by_day):
        items = by_day[day_key]
        nums = [str(n) for n, _ in items]
        label = nums[0] if len(nums) == 1 else f"{nums[0]}–{nums[-1]}" if len(nums) > 2 else ",".join(nums)
        # Build clean multi-story summary for tooltip
        headlines = " · ".join(f"#{n} {s['title']}" for n, s in items)
        sources = ", ".join(dict.fromkeys(s["source"] for _, s in items))
        tones = [s["tone"] for _, s in items if s.get("tone") is not None]
        avg_tone = round(sum(tones) / len(tones), 1) if tones else None
        grouped.append({
            "n": label,
            "time": items[0][1]["published"],
            "title": headlines,
            "source": sources,
            "link": items[0][1]["link"],
            "tone": avg_tone,
            "count": len(items),
        })

    # Stagger markers that sit within 5.5 days of each other across 5 vertical rows
    slots_last_ts: list[float] = []
    min_gap_days = 5.5
    out = []
    for item in grouped:
        ts = item["time"].timestamp() / 86400.0
        slot = None
        for idx, last_ts in enumerate(slots_last_ts):
            if ts - last_ts >= min_gap_days:
                slot = idx
                slots_last_ts[idx] = ts
                break
        if slot is None:
            slot = len(slots_last_ts)
            slots_last_ts.append(ts)
        row = slot % 5
        out.append({**item, "label_y": 14 + row * 19})
    return out


def overlay(fares: list[dict], stories: list[dict], rates: list[dict]) -> alt.LayerChart | None:
    """Past cheapest nonstop fare (left axis), USD to MXN rate (right axis), and day-grouped,
    staggered news markers."""
    layers = []
    date_axis = alt.Axis(format="%b %d", labelAngle=0, title="Date", tickCount=8)

    if fares:
        df = pd.DataFrame(fares).assign(time=lambda d: pd.to_datetime(d["time"], utc=True))
        layers.append(
            alt.Chart(df).mark_line(color=PALETTE["primary"], strokeWidth=2.5, point=len(df) < 15).encode(
                x=alt.X("time:T", axis=date_axis),
                y=alt.Y(
                    "usd:Q",
                    title="Cheapest nonstop (USD)",
                    scale=alt.Scale(zero=False, padding=15),
                    axis=alt.Axis(format="$,.0f", titleColor=PALETTE["primary"]),
                ),
                tooltip=[
                    alt.Tooltip("time:T", title="Date", format="%b %d, %Y"),
                    alt.Tooltip("usd:Q", title="Cheapest fare", format="$,.2f"),
                ],
            )
        )
    if rates:
        fx = pd.DataFrame(rates).assign(time=lambda d: pd.to_datetime(d["date"], utc=True))
        layers.append(
            alt.Chart(fx).mark_line(color=PALETTE["emerald"], strokeWidth=2, opacity=0.85).encode(
                x=alt.X("time:T", axis=date_axis),
                y=alt.Y(
                    "mxn_per_usd:Q",
                    title="MXN per USD",
                    scale=alt.Scale(zero=False, padding=15),
                    axis=alt.Axis(orient="right", format=".2f", titleColor=PALETTE["emerald"]),
                ),
                tooltip=[
                    alt.Tooltip("time:T", title="Date", format="%b %d, %Y"),
                    alt.Tooltip("mxn_per_usd:Q", title="MXN per USD", format=".4f"),
                ],
            )
        )
    dated = _stagger_news_by_day(stories)
    if dated:
        news_df = pd.DataFrame(dated)
        news_df["time"] = pd.to_datetime(news_df["time"], utc=True)
        news_base = alt.Chart(news_df).encode(
            x=alt.X("time:T", axis=date_axis),
            href="link:N",
            tooltip=[
                alt.Tooltip("n:N", title="Story #"),
                alt.Tooltip("count:Q", title="Stories that day"),
                alt.Tooltip("title:N", title="Headlines"),
                alt.Tooltip("source:N", title="Sources"),
                alt.Tooltip("tone:Q", title="Avg tone (1–5)", format=".1f"),
                alt.Tooltip("time:T", title="Date", format="%b %d, %Y"),
            ],
        )
        layers += [
            news_base.mark_rule(color=PALETTE["amber"], strokeDash=[4, 4], strokeWidth=1.4, opacity=0.55),
            news_base.mark_rect(
                width=24, height=16, cornerRadius=5,
                color="#FFF7ED", stroke=PALETTE["amber"], strokeWidth=1.2,
            ).encode(
                y=alt.Y("label_y:Q", axis=None, scale=alt.Scale(domain=[0, 340], reverse=True)),
            ),
            news_base.mark_text(color="#B45309", fontSize=9.5, fontWeight="bold").encode(
                text="n:N",
                y=alt.Y("label_y:Q", axis=None, scale=alt.Scale(domain=[0, 340], reverse=True)),
            ),
        ]
    if not layers:
        return None
    return (
        alt.layer(*layers)
        .resolve_scale(y="independent")
        .properties(height=360)
        .configure_view(stroke=None)
    )


def _css_gauge(score: float) -> str:
    """Pure CSS conic-gradient half-circle gauge (immune to SVG sanitization, crisp at all DPIs)."""
    label = band(score)
    color = BAND_COLORS[[lbl for _, _, lbl in BANDS].index(label)]
    clamped = min(max(score, 0.0), 100.0)
    deg = clamped * 1.8  # 0..100 -> 0..180 degrees clockwise from left (9 o'clock)
    return (
        '<div style="width:184px;display:flex;flex-direction:column;align-items:center;">'
        '  <div style="position:relative;width:184px;height:96px;overflow:hidden;">'
        f'    <div style="width:184px;height:184px;border-radius:50%;'
        f'background:conic-gradient(from -90deg, {color} 0deg {deg:.1f}deg, #E2E8F0 {deg:.1f}deg 180deg, transparent 180deg 360deg);"></div>'
        '    <div style="position:absolute;top:18px;left:18px;width:148px;height:148px;border-radius:50%;background:#FFFFFF;"></div>'
        '    <div style="position:absolute;left:0;right:0;bottom:4px;text-align:center;">'
        f'      <div style="font-size:2.1rem;font-weight:800;color:#0F172A;line-height:1.05;letter-spacing:-0.03em;">{score:.0f}</div>'
        f'      <div style="font-size:0.78rem;font-weight:700;color:{color};margin-top:2px;">{html.escape(label)}</div>'
        '    </div>'
        '  </div>'
        '  <div style="width:184px;display:flex;justify-content:space-between;padding:2px 4px 0 4px;font-size:0.7rem;color:#64748B;">'
        '    <span>0</span><span>100</span>'
        '  </div>'
        '</div>'
    )


def _trip_score_card_html(score: float, parts: list) -> str:
    """Responsive Trip Score card combining the CSS gauge and full untruncated factor bars."""
    rows_html = []
    for p in parts:
        if p.points is None:
            pct = 0.0
            pts_txt = "No data"
            bar_color = "#CBD5E1"
        else:
            pct = min(max(p.points / p.weight * 100.0, 0.0), 100.0) if p.weight else 0.0
            pts_txt = f"{p.points:.1f} / {p.weight:.0f}"
            bar_color = PALETTE["emerald"] if pct >= 75 else (PALETTE["amber"] if pct >= 45 else PALETTE["rose"])
        rows_html.append(
            '<div class="fw-score-row">'
            '  <div class="fw-score-row-top">'
            f'    <span class="fw-score-name">{html.escape(p.name)}</span>'
            f'    <span class="fw-score-pts">{html.escape(pts_txt)}</span>'
            '  </div>'
            f'  <div class="fw-score-track"><div class="fw-score-fill" style="width:{pct:.1f}%;background:{bar_color};"></div></div>'
            f'  <div class="fw-score-detail">{html.escape(p.detail)}</div>'
            '</div>'
        )
    return (
        '<div class="fw-score-grid">'
        f'  <div class="fw-score-gauge">{_css_gauge(score)}</div>'
        f'  <div class="fw-score-list">{"".join(rows_html)}</div>'
        '</div>'
    )


def departure_chart(days_df: pd.DataFrame, include_max: bool, best_day: str | None) -> alt.LayerChart:
    """Interactive departure-day fare chart with optional max-fare outlier toggle."""
    plot_df = days_df.reset_index().copy()
    plot_df["day_dt"] = pd.to_datetime(plot_df["day"])
    plot_df["rating_clean"] = plot_df["Google rating"].replace("", "—").str.capitalize()
    plot_df["holiday_clean"] = plot_df["Holiday"].replace("", "None")

    x_enc = alt.X("day_dt:T", axis=alt.Axis(format="%b %d", title="Departure date", labelAngle=0, tickCount=8))
    y_enc = alt.Y("min_usd:Q", title="Fare (USD)", scale=alt.Scale(zero=False, padding=10), axis=alt.Axis(format="$,.0f"))
    tips = [
        alt.Tooltip("day_dt:T", title="Departure", format="%a, %b %d"),
        alt.Tooltip("min_usd:Q", title="Minimum", format="$,.2f"),
        alt.Tooltip("mean_usd:Q", title="Mean", format="$,.2f"),
        alt.Tooltip("max_usd:Q", title="Maximum", format="$,.2f"),
        alt.Tooltip("quotes:Q", title="Quotes"),
        alt.Tooltip("rating_clean:N", title="Google rating"),
        alt.Tooltip("holiday_clean:N", title="Holiday"),
    ]

    layers = []
    if include_max:
        layers.append(
            alt.Chart(plot_df).mark_area(color=PALETTE["primary"], opacity=0.10).encode(
                x=x_enc, y=alt.Y("min_usd:Q", title="Fare (USD)", scale=alt.Scale(zero=False), axis=alt.Axis(format="$,.0f")),
                y2="max_usd:Q",
            )
        )
        layers.append(
            alt.Chart(plot_df).mark_line(color="#94A3B8", strokeDash=[3, 3], strokeWidth=1.5).encode(
                x=x_enc, y="max_usd:Q", tooltip=tips,
            )
        )
    else:
        layers.append(
            alt.Chart(plot_df).mark_area(color=PALETTE["primary"], opacity=0.12).encode(
                x=x_enc, y=y_enc, y2="mean_usd:Q",
            )
        )

    layers.append(
        alt.Chart(plot_df).mark_line(color=PALETTE["teal"], strokeDash=[5, 3], strokeWidth=2).encode(
            x=x_enc, y="mean_usd:Q", tooltip=tips,
        )
    )
    layers.append(
        alt.Chart(plot_df).mark_line(color=PALETTE["primary"], strokeWidth=2.5, point=alt.OverlayMarkDef(size=45, filled=True)).encode(
            x=x_enc, y=y_enc, tooltip=tips,
        )
    )
    if best_day:
        best_rows = plot_df[plot_df["day"] == best_day]
        if not best_rows.empty:
            layers.append(
                alt.Chart(best_rows).mark_point(color=PALETTE["emerald"], size=130, filled=True, stroke="#FFFFFF", strokeWidth=2).encode(
                    x=x_enc, y="min_usd:Q", tooltip=tips,
                )
            )
    return alt.layer(*layers).properties(height=320).configure_view(stroke=None)


# ---------------------------------------------------------------------------
# Page layout
# ---------------------------------------------------------------------------

conn = get_connection()
if conn is None:
    page_header("Fares", "Chicago (ORD / MDW) to Cancún (CUN) nonstop fares and booking signals.")
    empty_state(
        "No fare data yet",
        "Run a fare fetch (generator.serpapi_fetch) or start a local demo from the sidebar to populate the database.",
        icon="✈️",
    )
    st.stop()

today = date.today()
since = (today - timedelta(days=DAYS_BACK)).isoformat()
best = best_fare(conn)
rates = stored_rates(conn, since)
advisory = latest_row(conn, "travel_advisories")
storms = latest_row(conn, "storm_checks")
fuel = jet_fuel(conn, since)
insights = latest_insights(conn)
past = past_lowest_fares(conn, since)
stories = stored_news(conn, since)
tones = tone_by_link(conn)
for s in stories:
    s["tone"] = (tones.get(s["link"]) or {}).get("score")

best_insight = insights.get(best["depart_date"] or "") if best else None
parts = [
    fare_part(
        best["fare_amount_usd"] if best else None,
        best_insight["typical_low_usd"] if best_insight else None,
        best_insight["typical_high_usd"] if best_insight else None,
    ),
    advisory_part(advisory["level"] if advisory else None),
    storms_part(storms["active_storms"] if storms else None, in_hurricane_season(today)),
    exchange_part(rates[0]["mxn_per_usd"] if rates else None, rates[-1]["mxn_per_usd"] if rates else None),
    fuel_part(fuel[0]["usd_per_gallon"] if fuel else None, fuel[-1]["usd_per_gallon"] if fuel else None),
]
score = trip_score(parts)

header_badge = None
if score is not None:
    b = band(score)
    tone = "success" if b == "Good time to book" else ("warning" if b == "Fair" else "error")
    header_badge = (f"Trip score {score:.0f}/100 · {b}", tone)

page_header(
    "Chicago → Cancún Fares",
    "Nonstop flight prices from the latest published snapshot, paired with booking and travel signals.",
    badge=header_badge,
)

# --- Hero Row: Best Fare + Trip Score ---
hero_left, hero_right = st.columns([1.05, 1.45], gap="medium")

with hero_left:
    if best is None:
        empty_state("No fares published yet", "Run a fetch or start a demo from the sidebar to see the best fare.", icon="✈️")
    else:
        route = f"{best['origin'] or '?'} → {best['destination'] or '?'}"
        flight = best["flight_number"] or best["carrier_code"] or "Flight"
        dep = fmt_date(best["depart_date"])
        nonstop_pill = badge_html("Nonstop", "info") if best["nonstop"] else badge_html("With stops", "neutral")

        rating_pill = ""
        typical_note = ""
        if best_insight and best_insight["price_level"]:
            lvl = best_insight["price_level"].lower()
            lvl_tone = "success" if lvl == "low" else ("error" if lvl == "high" else "neutral")
            rating_pill = badge_html(f"Google rating: {lvl.capitalize()}", lvl_tone)
            if best_insight["typical_low_usd"] is not None:
                typical_note = (
                    f"Typical nonstop prices for {dep} range from "
                    f"<strong>${best_insight['typical_low_usd']:,.0f}</strong> to "
                    f"<strong>${best_insight['typical_high_usd']:,.0f}</strong>."
                )

        st.html(
            '<div class="fw-hero">'
            '  <div class="fw-hero-eyebrow">Lowest nonstop fare</div>'
            f'  <div class="fw-hero-price">${best["fare_amount_usd"]:,.2f}</div>'
            '  <div class="fw-hero-meta">'
            f'    <span><strong>{html.escape(flight)}</strong> · {html.escape(route)}</span>'
            f'    <span>Departing <strong>{html.escape(dep)}</strong></span>'
            '  </div>'
            f'  <div style="display:flex;flex-wrap:wrap;gap:0.4rem;">{nonstop_pill}{rating_pill}</div>'
            f'  <div class="fw-hero-note">{typical_note}</div>'
            '</div>'
        )

with hero_right:
    with st.container(border=True):
        if score is not None:
            st.html(_trip_score_card_html(score, parts))
        else:
            empty_state("Trip score unavailable", "Collect fare and travel indicators to compute the 0–100 score.")

# --- Travel & Market Indicators Strip ---
st.markdown("##### Travel & market indicators")
m1, m2, m3, m4 = st.columns(4, gap="small")

with m1:
    if rates:
        delta_fx = rates[-1]["mxn_per_usd"] - rates[0]["mxn_per_usd"]
        st.metric(
            "USD → MXN rate",
            f"{rates[-1]['mxn_per_usd']:.2f} MXN",
            delta=f"{delta_fx:+.2f} ({DAYS_BACK}d)",
            delta_color="normal",
            border=True,
            help=f"European Central Bank reference rate on {rates[-1]['date']}. Higher pesos per dollar stretches a US budget further.",
        )
    else:
        st.metric("USD → MXN rate", "—", border=True, help="No exchange rates saved yet.")

with m2:
    if advisory:
        st.metric(
            "Mexico advisory",
            f"Level {advisory['level']} / 4",
            delta="Exercise caution" if advisory["level"] == 2 else f"Level {advisory['level']}",
            delta_color="off",
            delta_arrow="off",
            border=True,
            help=advisory["title"],
        )
        if advisory["link"]:
            st.caption(f"[Read State Dept. advisory ↗]({advisory['link']})")
    else:
        st.metric("Mexico advisory", "—", border=True)

with m3:
    if storms:
        in_season = in_hurricane_season(today)
        season_txt = "In hurricane season" if in_season else "Off season (Jun–Nov)"
        st.metric(
            "Tropical storms",
            f"{storms['active_storms']} active",
            delta=season_txt,
            delta_color="off",
            delta_arrow="off",
            border=True,
            help=storms["names"] or "No active tropical systems reported by NHC.",
        )
    else:
        st.metric("Tropical storms", "—", border=True)

with m4:
    if fuel:
        delta_fuel = fuel[-1]["usd_per_gallon"] - fuel[0]["usd_per_gallon"]
        st.metric(
            "Jet fuel (Gulf Coast)",
            f"${fuel[-1]['usd_per_gallon']:.2f}/gal",
            delta=f"{delta_fuel:+.2f} ({DAYS_BACK}d)",
            delta_color="inverse",
            border=True,
            help=f"EIA Gulf Coast kerosene-type jet fuel spot price on {fuel[-1]['date']}. Lower fuel costs ease upward fare pressure.",
        )
    else:
        st.metric("Jet fuel (Gulf Coast)", "—", delta="Needs EIA_API_KEY", delta_color="off", delta_arrow="off", border=True)

st.write("")

# --- Deep-dive Tabs ---
tab_cal, tab_hist, tab_outlook = st.tabs([
    "📅 Departure calendar",
    "📈 Price history & news",
    "🔮 Fare outlook & tone",
])

with tab_cal:
    if best is None:
        empty_state("No departure fares yet", "Once a fare snapshot is published, daily minimums, averages, and Google ratings appear here.")
    else:
        days = pd.DataFrame(daily_fares(conn)).set_index("day")
        holidays = holidays_by_day(conn, days.index.min(), days.index.max())
        days["Google rating"] = [(insights.get(d) or {}).get("price_level") or "" for d in days.index]
        days["Holiday"] = [holidays.get(d, "") for d in days.index]

        has_outliers = bool(not days.empty and days["max_usd"].max() > days["mean_usd"].median() * 2.2)
        h_left, h_right = st.columns([3, 1.3], vertical_alignment="center")
        h_left.caption(
            "Solid blue: daily minimum fare · green dot: lowest fare overall · dashed teal: daily average."
        )
        include_max = h_right.toggle(
            "Show max fares",
            value=not has_outliers,
            help="Toggle off when expensive outlier cabins compress the chart scale.",
        )

        st.altair_chart(departure_chart(days, include_max=include_max, best_day=best["depart_date"]), use_container_width=True)

        display_days = days.reset_index().copy()
        display_days["Departure"] = display_days["day"].map(fmt_date)
        display_days["Google rating"] = display_days["Google rating"].replace("", "—").str.capitalize()
        cols_order = ["Departure", "min_usd", "mean_usd", "max_usd", "quotes", "Google rating"]
        if any(display_days["Holiday"].str.len() > 0):
            cols_order.append("Holiday")

        st.dataframe(
            display_days[cols_order],
            hide_index=True,
            use_container_width=True,
            column_config={
                "Departure": st.column_config.TextColumn("Departure"),
                "min_usd": st.column_config.NumberColumn("Minimum", format="$%.2f"),
                "mean_usd": st.column_config.NumberColumn("Mean", format="$%.2f"),
                "max_usd": st.column_config.NumberColumn("Maximum", format="$%.2f"),
                "quotes": st.column_config.NumberColumn("Quotes", format="%d"),
                "Google rating": st.column_config.TextColumn("Google rating"),
                "Holiday": st.column_config.TextColumn("Holiday"),
            },
        )
        st.caption("Google rating reflects Google Flights' low / typical / high classification for each departure day.")

with tab_hist:
    if past:
        fares_series = [{"time": r["date"], "usd": r["usd"]} for r in past]
        fares_label = "Google Flights daily lowest nonstop fare across tracked departures"
    else:
        fares_series = [{"time": r["landed_at"], "usd": r["cheapest_nonstop_usd"]} for r in cheapest_over_time(conn)]
        fares_label = "Cheapest nonstop fare in each published fetch"

    chart = overlay(fares_series, stories, rates)
    if chart is not None:
        st.altair_chart(chart, use_container_width=True)
        st.caption(
            f"Blue (left axis): {fares_label}. Green (right axis): MXN per USD. "
            "Amber markers: numbered Chicago–Mexico flight headlines (hover to preview, click to open)."
        )
    else:
        empty_state("No price history yet", "Historical prices, exchange rates, and news markers will chart here after data is collected.")

    if fuel:
        with st.expander("Gulf Coast jet fuel price history ($/gallon)", expanded=False):
            fuel_df = pd.DataFrame(fuel).assign(date=lambda d: pd.to_datetime(d["date"]))
            fuel_chart = (
                alt.Chart(fuel_df)
                .mark_area(
                    line={"color": PALETTE["amber"], "strokeWidth": 2},
                    color=alt.Gradient(
                        gradient="linear",
                        stops=[
                            alt.GradientStop(color="rgba(217, 119, 6, 0.25)", offset=0),
                            alt.GradientStop(color="rgba(217, 119, 6, 0.02)", offset=1),
                        ],
                        x1=1, x2=1, y1=1, y2=0,
                    ),
                )
                .encode(
                    x=alt.X("date:T", axis=alt.Axis(format="%b %d", title="Date")),
                    y=alt.Y("usd_per_gallon:Q", title="USD / gallon", scale=alt.Scale(zero=False), axis=alt.Axis(format="$.2f")),
                    tooltip=[
                        alt.Tooltip("date:T", title="Date", format="%b %d, %Y"),
                        alt.Tooltip("usd_per_gallon:Q", title="Jet fuel", format="$.2f"),
                    ],
                )
                .properties(height=200)
                .configure_view(stroke=None)
            )
            st.altair_chart(fuel_chart, use_container_width=True)

    st.markdown("##### Chicago–Mexico flight headlines")
    if not stories:
        empty_state("No recent headlines", f"No Chicago–Mexico flight headlines saved from the past {DAYS_BACK} days.", icon="📰")
    else:
        tone_filter = st.segmented_control(
            "Filter by news tone",
            options=["All", "Positive (≥3.5)", "Neutral", "Negative (≤2.5)"],
            default="All",
            label_visibility="collapsed",
        )
        indexed = list(enumerate(stories, 1))
        if tone_filter == "Positive (≥3.5)":
            indexed = [(i, s) for i, s in indexed if s.get("tone") is not None and s["tone"] >= 3.5]
        elif tone_filter == "Negative (≤2.5)":
            indexed = [(i, s) for i, s in indexed if s.get("tone") is not None and s["tone"] <= 2.5]
        elif tone_filter == "Neutral":
            indexed = [(i, s) for i, s in indexed if s.get("tone") is not None and 2.5 < s["tone"] < 3.5]

        if not indexed:
            empty_state("No matching headlines", "Try another tone filter to see all saved headlines.", icon="🔍")
        else:
            left_col, right_col = st.columns(2, gap="small")
            for idx, (num, s) in enumerate(indexed):
                col = left_col if idx % 2 == 0 else right_col
                pub_str = f"{s['published']:%b} {s['published'].day}" if s.get("published") else ""
                safe_title = html.escape(s["title"])
                safe_source = html.escape(s["source"])
                safe_link = html.escape(s["link"], quote=True)
                col.html(
                    '<div class="fw-news-card">'
                    '  <div class="fw-news-top">'
                    f'    <div style="display:flex;align-items:flex-start;">'
                    f'      <span class="fw-news-num">{num}</span>'
                    f'      <a class="fw-news-title" href="{safe_link}" target="_blank" rel="noopener noreferrer">{safe_title}</a>'
                    '    </div>'
                    f'    {_tone_badge(s.get("tone"))}'
                    '  </div>'
                    f'  <div class="fw-news-meta">{safe_source} · {pub_str}</div>'
                    '</div>'
                )

with tab_outlook:
    corr = tone_vs_fares(daily_tone(conn, since), past)
    outlook = cached_outlook(tuple((r["date"], r["usd"]) for r in past)) if past else None

    st.markdown("##### 14-day fare forecast")
    if outlook is None:
        empty_state(
            "Not enough history for a forecast yet",
            "The Holt-Winters weekly model needs at least 21 days of daily fare history.",
            icon="🔮",
        )
    else:
        o1, o2, o3 = st.columns(3, gap="small")
        for col, ahead in ((o1, 7), (o2, 14)):
            cp = outlook["checkpoints"][ahead]
            arrow = {"likely increase": "up", "likely decrease": "down"}.get(cp["call"], "off")
            col.metric(
                f"In {ahead} days ({fmt_date(cp['date'])})",
                f"${cp['usd']:,.0f}",
                delta=f"{cp['call'].capitalize()} · 95% CI ${cp['low']:,.0f}–{cp['high']:,.0f}",
                delta_color="off",
                delta_arrow=arrow,
                border=True,
                help=f"Today's reference fare: ${outlook['last']:,.0f}",
            )
        verdict_label = "Beat naive baseline" if outlook["beats_naive"] else "Did not beat naive"
        o3.metric(
            "7-day backtest error (MAE)",
            f"${outlook['model_mae']:,.0f}",
            delta=f"{verdict_label} (naive ${outlook['naive_mae']:,.0f})",
            delta_color="normal" if outlook["beats_naive"] else "off",
            delta_arrow="off",
            border=True,
            help="Compares the Holt-Winters model against a naive 'repeat last value' forecast over the last 7 days.",
        )

        hist_df = pd.DataFrame([{"date": r["date"], "usd": r["usd"], "series": "Observed"} for r in past])
        fc_df = pd.DataFrame(outlook["forecast"])
        hist_df["date"] = pd.to_datetime(hist_df["date"])
        fc_df["date"] = pd.to_datetime(fc_df["date"])

        x_fc = alt.X("date:T", axis=alt.Axis(format="%b %d", title="Date"))
        y_fc = alt.Y("usd:Q", title="Cheapest nonstop (USD)", scale=alt.Scale(zero=False, padding=10), axis=alt.Axis(format="$,.0f"))
        fc_chart = (
            alt.layer(
                alt.Chart(fc_df).mark_area(color=PALETTE["primary"], opacity=0.16).encode(
                    x=x_fc, y="low:Q", y2="high:Q",
                    tooltip=[
                        alt.Tooltip("date:T", title="Date", format="%b %d, %Y"),
                        alt.Tooltip("usd:Q", title="Forecast", format="$,.0f"),
                        alt.Tooltip("low:Q", title="95% Low", format="$,.0f"),
                        alt.Tooltip("high:Q", title="95% High", format="$,.0f"),
                    ],
                ),
                alt.Chart(hist_df).mark_line(color=PALETTE["ink"], strokeWidth=2).encode(
                    x=x_fc, y=y_fc,
                    tooltip=[
                        alt.Tooltip("date:T", title="Date", format="%b %d, %Y"),
                        alt.Tooltip("usd:Q", title="Observed", format="$,.0f"),
                    ],
                ),
                alt.Chart(fc_df).mark_line(color=PALETTE["primary"], strokeDash=[6, 4], strokeWidth=2.5).encode(
                    x=x_fc, y="usd:Q",
                ),
            )
            .properties(height=300)
            .configure_view(stroke=None)
        )
        st.altair_chart(fc_chart, use_container_width=True)
        st.caption(
            "Solid line: observed daily lowest fares. Dashed blue line: damped Holt-Winters weekly forecast with 95% prediction interval. "
            "Direction is called only when the entire 95% interval lies above or below today's fare."
        )

    st.divider()
    st.markdown("##### Does news tone predict next week's fare change?")
    if corr.get("p", 1.0) < 0.05:
        st.success(corr["answer"])
    else:
        st.info(corr["answer"])

    if corr.get("points"):
        pts_df = pd.DataFrame(corr["points"])
        zero_rule = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#94A3B8", strokeDash=[4, 4]).encode(y="y:Q")
        scatter = (
            alt.Chart(pts_df)
            .mark_circle(size=85, color=PALETTE["primary"], opacity=0.8)
            .encode(
                x=alt.X("tone:Q", title="Average news tone (1 = negative, 5 = positive)", scale=alt.Scale(domain=[1, 5])),
                y=alt.Y("change:Q", title=f"{LAG_DAYS}-day fare change (USD)", axis=alt.Axis(format="+$,.0f")),
                tooltip=[
                    alt.Tooltip("tone:Q", title="Avg tone (1–5)", format=".2f"),
                    alt.Tooltip("change:Q", title=f"{LAG_DAYS}-day change", format="+$,.0f"),
                ],
            )
        )
        trend = (
            scatter.transform_regression("tone", "change")
            .mark_line(color=PALETTE["teal"], strokeDash=[5, 3], strokeWidth=2)
        )
        st.altair_chart(
            alt.layer(zero_rule, scatter, trend).properties(height=280).configure_view(stroke=None),
            use_container_width=True,
        )
        st.caption(
            f"Each point is one day with rated headlines compared against the same weekday {LAG_DAYS} days later "
            "so weekly fare cycles cannot create a spurious link. Correlation is not causation."
        )

# --- Clean Methodology Footer ---
with st.expander("Methodology & data sources"):
    raters = sorted({t["expert"] for t in tones.values()})
    missing = [p.name.lower() for p in parts if p.points is None]
    st.markdown(
        f"- **Trip score (0–100):** Deterministic weighted formula (Fare 40, Travel advisory 20, Storms 15, Exchange rate 15, Jet fuel 10). "
        f"Under 40 = Wait, 40–69 = Fair, 70+ = Good time to book."
        + (f" Missing data ({', '.join(missing)}) is excluded and remaining weights rescaled." if missing else "")
        + "\n"
        f"- **Headline tone (1–5):** Rated by `{', '.join(raters) or 'none yet'}` (Jev first; Claude fallback). Models pick a numeric tone level only; no model text is displayed or acted on.\n"
        "- **Indicators:** Saved automatically with each fetch (ECB exchange rates, US State Dept. advisory, NHC storms, EIA Gulf Coast jet fuel, Nager.Date holidays, Google News RSS)."
    )
