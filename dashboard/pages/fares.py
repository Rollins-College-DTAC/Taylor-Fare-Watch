"""Fares page: the best fare, fares per departure day with Google's price rating and holidays,
past fares with the exchange rate and news (each headline's tone rated 1-5 by Jev), whether news
tone is correlated with fares, a fare forecast, and travel indicators (advisory, storms, jet fuel).

Everything here is read from the database. The SerpApi fetch saves fares and indicators;
`scripts/collect_indicators.py` refreshes the indicators alone without using search credits.
"""

from __future__ import annotations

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
from dashboard.news import md_escape  # noqa: E402
from dashboard.outlook import LAG_DAYS, daily_tone, fare_outlook, tone_by_link, tone_vs_fares  # noqa: E402
from dashboard.trip_score import (  # noqa: E402
    BANDS, advisory_part, band, exchange_part, fare_part, fuel_part, storms_part, trip_score,
)


@st.cache_data(ttl=3600, show_spinner=False)
def cached_outlook(fares: tuple) -> dict | None:
    return fare_outlook([{"date": d, "usd": u} for d, u in fares])  # fitting takes about a second

DAYS_BACK = 60


def overlay(fares: list[dict], stories: list[dict], rates: list[dict]) -> alt.LayerChart | None:
    """Past cheapest nonstop fare (left axis, rows of {"time", "usd"}), USD to MXN rate (right
    axis), and a numbered dashed line on each story's publish date."""
    layers = []
    if fares:
        df = pd.DataFrame(fares).assign(time=lambda d: pd.to_datetime(d["time"], utc=True))
        layers.append(alt.Chart(df).mark_line(point=len(df) < 15).encode(
            x=alt.X("time:T", title="Date"),
            y=alt.Y("usd:Q", title="Cheapest nonstop (USD)", scale=alt.Scale(zero=False)),
            tooltip=[alt.Tooltip("time:T", title="Date"), alt.Tooltip("usd:Q", title="Cheapest", format="$,.2f")]))
    if rates:
        fx = pd.DataFrame(rates).assign(time=lambda d: pd.to_datetime(d["date"], utc=True))
        layers.append(alt.Chart(fx).mark_line(color="seagreen", strokeWidth=2).encode(
            x=alt.X("time:T", title="Date"),
            y=alt.Y("mxn_per_usd:Q", title="Mexican pesos per US dollar",
                    scale=alt.Scale(zero=False), axis=alt.Axis(orient="right", titleColor="seagreen")),
            tooltip=[alt.Tooltip("time:T", title="Date"), alt.Tooltip("mxn_per_usd:Q", title="MXN per USD", format=".4f")]))
    dated = [{"n": str(i), "time": s["published"], "title": s["title"], "source": s["source"], "link": s["link"],
              "tone": s.get("tone")}
             for i, s in enumerate(stories, 1) if s["published"]]
    if dated:
        news = alt.Chart(pd.DataFrame(dated)).encode(
            x="time:T", href="link:N",
            tooltip=[alt.Tooltip("n:N", title="#"), "title:N", "source:N", alt.Tooltip("tone:Q", title="Tone (1-5)"),
                     alt.Tooltip("time:T", title="Published")])
        layers += [news.mark_rule(color="orange", strokeDash=[4, 4], strokeWidth=2),
                   news.mark_text(color="orange", dy=-4, fontWeight="bold").encode(text="n:N", y=alt.value(0))]
    if not layers:
        return None
    # Two y axes need an explicit height, or Streamlit draws the layered chart 0 px tall.
    return alt.layer(*layers).resolve_scale(y="independent").properties(height=350)


BAND_COLORS = ("#d9534f", "#f0ad4e", "#3cb371")  # Wait, Fair, Good time to book


def meter(score: float) -> alt.LayerChart:
    """A half-circle gauge: faint red/amber/green bands, a solid arc up to the score, the number."""
    import math
    w, h, cx, cy, r_in, r_out = 250, 150, 125, 130, 72, 110

    def angle(v: float) -> float:  # 0 -> left end (3π/2), 100 -> right end (5π/2); Vega-Lite rejects negatives
        return 1.5 * math.pi + math.pi * min(max(v, 0), 100) / 100

    def arc(lo: float, hi: float, color: str, opacity: float) -> alt.Chart:
        return alt.Chart(pd.DataFrame({"v": [0]})).mark_arc(
            theta=angle(lo), theta2=angle(hi), innerRadius=r_in, outerRadius=r_out, color=color, opacity=opacity,
            x=cx, y=cy)

    color = BAND_COLORS[[label for _, _, label in BANDS].index(band(score))]
    layers = [arc(lo, min(hi, 100), c, 0.2) for (lo, hi, _), c in zip(BANDS, BAND_COLORS)]
    layers.append(arc(0, score, color, 1))
    text = alt.Chart(pd.DataFrame({"v": [0]}))
    layers += [text.mark_text(text=f"{score:.0f}", fontSize=42, fontWeight="bold", x=cx, y=cy - 22),
               text.mark_text(text=band(score), fontSize=13, x=cx, y=cy + 8),
               text.mark_text(text="0", fontSize=11, x=cx - (r_in + r_out) / 2, y=cy + 12),
               text.mark_text(text="100", fontSize=11, x=cx + (r_in + r_out) / 2, y=cy + 12)]
    return alt.layer(*layers).properties(width=w, height=h).configure_view(stroke=None)


def money(usd) -> str:
    return "\\$" + f"{usd:,.0f}"  # \$: two $ in one line would render as LaTeX


st.title("Fares")
st.caption("Chicago to Cancun nonstop, from the latest published fetch.")

conn = get_connection()
if conn is None:
    st.info("No database yet. Run the fetch (`python -m generator.serpapi_fetch`, then `python -m agent.main`).")
    st.stop()

today = date.today()
since = (today - timedelta(days=DAYS_BACK)).isoformat()
best = best_fare(conn)
rates = stored_rates(conn, since)
advisory = latest_row(conn, "travel_advisories")
storms = latest_row(conn, "storm_checks")
fuel = jet_fuel(conn, since)
insights = latest_insights(conn)

# --- Indicators ---
c1, c2, c3, c4, c5 = st.columns(5)
if best:
    c1.metric("Best fare", f"${best['fare_amount_usd']:,.2f}")
if rates:
    c2.metric("1 USD in pesos", f"{rates[-1]['mxn_per_usd']:.2f}",
              delta=f"{rates[-1]['mxn_per_usd'] - rates[0]['mxn_per_usd']:+.2f} in {DAYS_BACK} days", delta_color="off",
              help=f"European Central Bank rate on {rates[-1]['date']}")
if advisory:
    c3.metric("Mexico travel advisory", f"Level {advisory['level']} of 4", help=advisory["title"])
    if advisory["link"]:
        c3.caption(f"[State Department advisory]({advisory['link']})")
if storms:
    season = "in season" if in_hurricane_season(today) else "off season (Jun 1–Nov 30)"
    c4.metric("Active hurricanes/storms", storms["active_storms"], help=storms["names"] or "None active")
    c4.caption(f"Hurricane season: {season}")
if fuel:
    c5.metric("Jet fuel (Gulf Coast)", f"${fuel[-1]['usd_per_gallon']:.2f}/gal",
              delta=f"{fuel[-1]['usd_per_gallon'] - fuel[0]['usd_per_gallon']:+.2f} in {DAYS_BACK} days",
              delta_color="inverse", help=f"EIA spot price on {fuel[-1]['date']}")
else:
    c5.caption("Jet fuel: add `EIA_API_KEY` to `.env` (free at eia.gov/opendata).")

# --- Trip score meter ---
best_insight = insights.get(best["depart_date"] or "") if best else None
parts = [
    fare_part(best["fare_amount_usd"] if best else None,
              best_insight["typical_low_usd"] if best_insight else None,
              best_insight["typical_high_usd"] if best_insight else None),
    advisory_part(advisory["level"] if advisory else None),
    storms_part(storms["active_storms"] if storms else None, in_hurricane_season(today)),
    exchange_part(rates[0]["mxn_per_usd"] if rates else None, rates[-1]["mxn_per_usd"] if rates else None),
    fuel_part(fuel[0]["usd_per_gallon"] if fuel else None, fuel[-1]["usd_per_gallon"] if fuel else None),
]
score = trip_score(parts)
if score is not None:
    st.subheader("Trip score")
    g1, g2 = st.columns([1, 1])
    g1.altair_chart(meter(score), use_container_width=False)
    g2.dataframe(
        pd.DataFrame([{"Part": p.name, "Points": p.points, "Out of": p.weight, "Why": p.detail} for p in parts]),
        column_config={"Points": st.column_config.NumberColumn(format="%.1f"),
                       "Out of": st.column_config.NumberColumn(format="%.0f")},
        hide_index=True,
    )
    missing = [p.name.lower() for p in parts if p.points is None]
    g2.caption("0–100, higher = better time to book. Under 40: wait. 40–69: fair. 70+: good time to book. "
               + (f"No data for {', '.join(missing)}, so the score is rescaled over the other parts. " if missing else "")
               + "A formula, not a model: see `dashboard/trip_score.py`.")

if best is None:
    st.info("No fares yet. Run the fetch (`python -m generator.serpapi_fetch`, then `python -m agent.main`).")
else:
    route = f"{best['origin'] or '?'} → {best['destination'] or '?'}"
    flight = best["flight_number"] or best["carrier_code"] or "unknown flight"
    st.write(f"**{flight}**, {route}, departing **{best['depart_date'] or 'date unknown'}**"
             f"{' (nonstop)' if best['nonstop'] else ''}")
    insight = insights.get(best["depart_date"] or "")
    if insight and insight["price_level"] and insight["typical_low_usd"] is not None:
        st.caption(f"Google Flights rates prices for that day as **{insight['price_level']}** "
                   f"(usually {money(insight['typical_low_usd'])} to {money(insight['typical_high_usd'])}).")

    # --- Fares by departure day, with Google's rating and holidays ---
    days = pd.DataFrame(daily_fares(conn)).set_index("day")
    holidays = holidays_by_day(conn, days.index.min(), days.index.max())
    days["Google rating"] = [(insights.get(d) or {}).get("price_level") or "" for d in days.index]
    days["Holiday"] = [holidays.get(d, "") for d in days.index]
    st.subheader("Fares by departure day")
    st.line_chart(days[["min_usd", "mean_usd", "max_usd"]].rename(
        columns={"min_usd": "Minimum", "mean_usd": "Mean", "max_usd": "Maximum"}))
    st.dataframe(
        days.rename(columns={"min_usd": "Minimum", "mean_usd": "Mean", "max_usd": "Maximum", "quotes": "Quotes"}),
        column_config={c: st.column_config.NumberColumn(format="$%.2f") for c in ("Minimum", "Mean", "Maximum")},
    )
    st.caption("Google rating: low, typical or high for that departure day, from Google Flights. "
               "Holiday: US and Mexican public holidays (school breaks are not included).")

# --- Past fares, exchange rate and news ---
st.subheader("Past fares, exchange rate and Chicago–Mexico flight news")
past = past_lowest_fares(conn, since)
if past:
    fares = [{"time": r["date"], "usd": r["usd"]} for r in past]
    fares_label = "cheapest nonstop Google Flights showed each day, across every departure day fetched"
else:  # simulated data has no Google history, so use this project's own fetches
    fares = [{"time": r["landed_at"], "usd": r["cheapest_nonstop_usd"]} for r in cheapest_over_time(conn)]
    fares_label = "cheapest nonstop fare in each fetch"
stories = stored_news(conn, since)
tones = tone_by_link(conn)
for s in stories:
    s["tone"] = (tones.get(s["link"]) or {}).get("score")
chart = overlay(fares, stories, rates)
if chart is not None:
    st.altair_chart(chart, use_container_width=True)
    st.caption(f"Blue: {fares_label} (left axis). Green: pesos per US dollar, European Central Bank daily "
               "rate (right axis). Orange numbered lines: news stories (hover for the headline, click to open it).")
if fuel:
    st.line_chart(pd.DataFrame(fuel).set_index("date").rename(columns={"usd_per_gallon": "Jet fuel, $/gallon"}),
                  height=180)
for i, s in enumerate(stories, 1):
    tone = f" · tone **{s['tone']:.1f}**/5" if s["tone"] is not None else ""
    st.markdown(f"**{i}.** [{md_escape(s['title'])}]({s['link']})  \n"
                f":gray[{md_escape(s['source'])} · {s['published']:%b} {s['published'].day}]{tone}")
if not stories:
    st.caption(f"No Chicago–Mexico flight headlines saved from the past {DAYS_BACK} days.")
raters = sorted({t["expert"] for t in tones.values()})
st.caption("Tone: 1 = very negative, 3 = neutral, 5 = very positive for someone flying Chicago to Mexico. "
           f"Rated by {', '.join(raters) or 'no model yet'} (Jev first; Claude answers the same questions when Jev "
           "is unavailable). The model only picks a level; nothing it writes is shown or acted on.")

# --- Is news tone correlated with fares? ---
st.subheader("Is news tone correlated with fares?")
corr = tone_vs_fares(daily_tone(conn, since), past)
st.write(corr["answer"])
if corr.get("points"):
    st.altair_chart(alt.Chart(pd.DataFrame(corr["points"])).mark_circle(size=70).encode(
        x=alt.X("tone:Q", title="Average news tone that day (1-5)", scale=alt.Scale(domain=[1, 5])),
        y=alt.Y("change:Q", title=f"Fare change over the next {LAG_DAYS} days (USD)"),
        tooltip=[alt.Tooltip("tone:Q", format=".2f"), alt.Tooltip("change:Q", format="$,.0f")],
    ).properties(height=260), use_container_width=True)
    st.caption(f"Each dot is one day with rated news. The fare is compared with the same weekday {LAG_DAYS} days "
               "later, so the weekly price cycle can't create a fake link. Correlation is not causation.")

# --- Fare outlook ---
st.subheader("Fare outlook")
outlook = cached_outlook(tuple((r["date"], r["usd"]) for r in past)) if past else None
if outlook is None:
    st.caption("Needs at least 21 days of past fares (Google's history from a SerpApi fetch).")
else:
    o1, o2 = st.columns(2)
    for col, ahead in ((o1, 7), (o2, 14)):
        cp = outlook["checkpoints"][ahead]
        col.metric(f"In {ahead} days ({cp['date']})", f"${cp['usd']:,.0f}", delta=cp["call"], delta_color="off",
                   delta_arrow={"likely increase": "up", "likely decrease": "down"}.get(cp["call"], "off"),
                   help=f"95% range {money(cp['low'])} to {money(cp['high'])}; today {money(outlook['last'])}")
    hist = pd.DataFrame([{"date": r["date"], "usd": r["usd"]} for r in past])
    fc = pd.DataFrame(outlook["forecast"])
    st.altair_chart(alt.layer(
        alt.Chart(fc).mark_area(opacity=0.2).encode(x="date:T", y="low:Q", y2="high:Q"),
        alt.Chart(hist).mark_line().encode(x=alt.X("date:T", title="Date"),
                                           y=alt.Y("usd:Q", title="Cheapest nonstop (USD)", scale=alt.Scale(zero=False))),
        alt.Chart(fc).mark_line(strokeDash=[6, 3]).encode(x="date:T", y="usd:Q"),
    ).properties(height=300), use_container_width=True)
    verdict = "beat" if outlook["beats_naive"] else "did not beat"
    st.caption(f"Holt-Winters model with a weekly cycle, on Google's past daily fares; dashed line = forecast, band = "
               f"95% range. \"Likely increase/decrease\" only when the whole range is above or below today's fare. In a "
               f"backtest on the last 7 days it {verdict} a \"same as the last value\" guess (average miss "
               f"{money(outlook['model_mae'])} vs {money(outlook['naive_mae'])}). It uses fares only; news tone isn't "
               f"an input{' because the correlation above is not significant' if corr.get('p', 1) >= 0.05 else ''}.")

st.caption("Indicators are saved with each fetch; `python scripts/collect_indicators.py` refreshes them (and rates new "
           "headlines) without searching flights.")
