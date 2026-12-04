"""Is news tone correlated with fares, and where are fares heading? For the Fares page.

Correlation: each day with rated headlines gives one point, x = that day's average tone (1-5)
and y = how much the cheapest nonstop fare moved over the next 7 days. Seven days compares the
same weekday, so the weekly price cycle doesn't show up as a fake effect.

Forecast: agent/forecast.py (Holt-Winters with a weekly cycle, backtested against "same as
the last value") on Google's past daily fares. It uses fares only; tone would be added only if
the correlation turned out to be real.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pandas as pd

from agent.forecast import forecast_cheapest_fare
from agent.stats import correlation_regression

LAG_DAYS = 7
MIN_POINTS = 5


def daily_tone(conn: sqlite3.Connection, since: str) -> list[dict]:
    """[{"date", "tone", "stories"}] for days with at least one scored headline."""
    rows = conn.execute(
        "SELECT substr(n.published_at, 1, 10) AS date, AVG(s.score) AS tone, COUNT(*) AS stories "
        "FROM news_stories n JOIN news_sentiment s ON s.link = n.link "
        "WHERE s.score IS NOT NULL AND n.published_at >= ? GROUP BY date ORDER BY date", (since,)
    ).fetchall()
    return [dict(r) for r in rows]


def tone_by_link(conn: sqlite3.Connection) -> dict[str, dict]:
    rows = conn.execute("SELECT link, score, expert FROM news_sentiment").fetchall()
    return {r["link"]: dict(r) for r in rows}


def tone_vs_fares(tone: list[dict], fares: list[dict], lag_days: int = LAG_DAYS) -> dict:
    """Answer "is news tone correlated with the next week's fare change?" in plain English."""
    fare_on = {f["date"]: f["usd"] for f in fares}
    pairs = []
    for t in tone:
        later = (date.fromisoformat(t["date"]) + timedelta(days=lag_days)).isoformat()
        if t["date"] in fare_on and later in fare_on:
            pairs.append((t["tone"], fare_on[later] - fare_on[t["date"]]))
    n = len(pairs)
    if n < MIN_POINTS:
        return {"n": n, "answer": f"Not enough data yet: {n} day(s) have both rated news and a fare "
                                   f"{lag_days} days later (need {MIN_POINTS})."}
    result = correlation_regression([p[0] for p in pairs], [p[1] for p in pairs],
                                    "news tone (1-5)", f"fare change over {lag_days} days (USD)")
    r, p = result.result, result.inputs["p"]
    if p < 0.05:
        direction = "lower" if r < 0 else "higher"
        answer = (f"Yes, a statistically significant link (r = {r:.2f}, p = {p:.3f}, n = {n}): more positive "
                  f"news was followed by {direction} fares over the next {lag_days} days.")
    else:
        answer = (f"No clear link (r = {r:.2f}, p = {p:.2f}, n = {n}). With this few days, a weak link can't be "
                  f"ruled out, but news tone doesn't predict next week's fare change yet.")
    return {"n": n, "r": r, "p": p, "slope": result.inputs["beta1"], "answer": answer,
            "points": [{"tone": x, "change": y} for x, y in pairs]}


def _direction(last: float, lower: float, upper: float) -> str:
    if lower > last:
        return "likely increase"
    if upper < last:
        return "likely decrease"
    return "no clear change"


def fare_outlook(fares: list[dict], horizon: int = 14) -> dict | None:
    """Forecast of the daily cheapest fare, or None with too little history (needs 21 days)."""
    if not fares:
        return None
    series = pd.Series({pd.Timestamp(f["date"]): f["usd"] for f in fares}).sort_index()
    series = series.asfreq("D").ffill()  # Google skips some days; the weekly model needs every day
    try:
        # damped: Google's flat-then-step daily fares make a straight trend swing wildly with one more or less day
        fc = forecast_cheapest_fare(series.tolist(), horizon=horizon, damped=True)
    except ValueError:
        return None
    last = float(series.iloc[-1])
    start = series.index[-1] + pd.Timedelta(days=1)
    days = [(start + pd.Timedelta(days=i)).date().isoformat() for i in range(horizon)]
    checkpoints = {}
    for ahead in (7, horizon):
        i = ahead - 1
        checkpoints[ahead] = {"date": days[i], "usd": fc["forecast"][i], "low": fc["pi_lower"][i],
                              "high": fc["pi_upper"][i],
                              "call": _direction(last, fc["pi_lower"][i], fc["pi_upper"][i])}
    return {"last": last, "last_date": series.index[-1].date().isoformat(), "checkpoints": checkpoints,
            "beats_naive": fc["beats_naive"], "model_mae": fc["model_mae"], "naive_mae": fc["naive_mae"],
            "forecast": [{"date": d, "usd": u, "low": lo, "high": hi}
                         for d, u, lo, hi in zip(days, fc["forecast"], fc["pi_lower"], fc["pi_upper"])]}
