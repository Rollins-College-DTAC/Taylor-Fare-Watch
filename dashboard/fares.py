"""Data access for the Fares page: best fare, and min/mean/max fare per departure day.

Both read only the latest published import: each SerpApi fetch is a full snapshot, and an
older price may no longer be bookable.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

# The newest published real fetch (SerpApi files are named *_serpapi*.json). Simulated demo imports
# are published every minute while the Demo runner is on; preferring the real fetch keeps them from
# replacing real fares (and Google's typical range, which simulated dates never have). Falls back
# to the newest published import of any kind when no real fetch exists yet.
_NEWEST = "SELECT run_id FROM imports WHERE published = 1 {extra} ORDER BY landed_at DESC, rowid DESC LIMIT 1"
_REAL = _NEWEST.format(extra="AND instr(file_name, '_serpapi') > 0")
_ANY = _NEWEST.format(extra="")
LATEST = f"run_id = COALESCE(({_REAL}), ({_ANY}))"


def daily_fares(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT depart_date AS day, MIN(fare_amount_usd) AS min_usd, AVG(fare_amount_usd) AS mean_usd, "
        "MAX(fare_amount_usd) AS max_usd, COUNT(*) AS quotes "
        f"FROM gold_quotes WHERE {LATEST} AND depart_date IS NOT NULL AND fare_amount_usd IS NOT NULL "
        "GROUP BY depart_date ORDER BY depart_date"
    ).fetchall()
    return [dict(r) for r in rows]


def best_fare(conn: sqlite3.Connection) -> dict | None:
    row = conn.execute(
        "SELECT fare_amount_usd, depart_date, carrier_code, flight_number, origin, destination, nonstop "
        f"FROM gold_quotes WHERE {LATEST} AND fare_amount_usd IS NOT NULL ORDER BY fare_amount_usd LIMIT 1"
    ).fetchone()
    return dict(row) if row else None


def cheapest_over_time(conn: sqlite3.Connection) -> list[dict]:
    """The cheapest nonstop fare of every published import, oldest first, for the news overlay."""
    rows = conn.execute(
        "SELECT landed_at, cheapest_nonstop_usd FROM imports "
        "WHERE published = 1 AND cheapest_nonstop_usd IS NOT NULL ORDER BY landed_at"
    ).fetchall()
    return [dict(r) for r in rows]


def past_lowest_fares(conn: sqlite3.Connection, since: str) -> list[dict]:
    """Google's past daily prices, one value per day: the cheapest across every departure day
    ever fetched. Oldest first."""
    rows = conn.execute(
        "SELECT observed_on AS date, MIN(lowest_usd) AS usd FROM price_history "
        "WHERE observed_on >= ? GROUP BY observed_on ORDER BY observed_on", (since,)
    ).fetchall()
    return [dict(r) for r in rows]


def latest_insights(conn: sqlite3.Connection) -> dict[str, dict]:
    """{depart_date: Google's newest price rating and typical range for that day}."""
    rows = conn.execute(
        "SELECT p.depart_date, p.price_level, p.typical_low_usd, p.typical_high_usd FROM price_insights p "
        "JOIN (SELECT depart_date, MAX(fetched_at) AS fetched_at FROM price_insights GROUP BY depart_date) m "
        "ON p.depart_date = m.depart_date AND p.fetched_at = m.fetched_at"
    ).fetchall()
    return {r["depart_date"]: dict(r) for r in rows}


def stored_rates(conn: sqlite3.Connection, since: str) -> list[dict]:
    rows = conn.execute("SELECT rate_date AS date, mxn_per_usd FROM fx_rates WHERE rate_date >= ? "
                        "ORDER BY rate_date", (since,)).fetchall()
    return [dict(r) for r in rows]


def stored_news(conn: sqlite3.Connection, since: str, limit: int = 12) -> list[dict]:
    """Newest first, one copy of a headline several outlets ran (news.merge)."""
    from dashboard.news import merge

    rows = conn.execute("SELECT title, source, published_at, link FROM news_stories "
                        "WHERE published_at >= ? ORDER BY published_at DESC", (since,)).fetchall()
    stories = [{**dict(r), "published": datetime.fromisoformat(r["published_at"])} for r in rows]
    return merge(stories, limit)


def holidays_by_day(conn: sqlite3.Connection, start: str, end: str) -> dict[str, str]:
    """{date: "US: Christmas Day; MX: Navidad"} for US and Mexican public holidays in range."""
    rows = conn.execute("SELECT holiday_date, country, name FROM holidays WHERE holiday_date BETWEEN ? AND ? "
                        "ORDER BY holiday_date, country", (start, end)).fetchall()
    out: dict[str, str] = {}
    for r in rows:
        label = f"{r['country']}: {r['name']}"
        out[r["holiday_date"]] = f"{out[r['holiday_date']]}; {label}" if r["holiday_date"] in out else label
    return out


def latest_row(conn: sqlite3.Connection, table: str) -> dict | None:
    """Newest travel_advisories or storm_checks row."""
    assert table in ("travel_advisories", "storm_checks")  # table names can't be bound parameters
    row = conn.execute(f"SELECT * FROM {table} ORDER BY checked_at DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def jet_fuel(conn: sqlite3.Connection, since: str) -> list[dict]:
    rows = conn.execute("SELECT price_date AS date, usd_per_gallon FROM jet_fuel_prices WHERE price_date >= ? "
                        "ORDER BY price_date", (since,)).fetchall()
    return [dict(r) for r in rows]
