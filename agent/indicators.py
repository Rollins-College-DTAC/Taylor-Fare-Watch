"""Context for the Fares page, saved in the database so it builds up over time.

Sources (all free; only jet fuel needs a key):
- Google Flights price history and price rating per departure day (from the SerpApi fetch)
- USD to MXN exchange rate (Frankfurter, ECB daily rates) and Chicago-to-Mexico flight news
  (Google News RSS), via dashboard/fx.py and dashboard/news.py
- US and Mexican public holidays (Nager.Date)
- US State Department travel advisory level for Mexico (travel.state.gov RSS)
- Active Atlantic and Pacific storms (National Hurricane Center)
- US Gulf Coast jet fuel spot price (EIA API v2, needs EIA_API_KEY)

Display data only: written by the fetch, never read by the pipeline or a model. Each source is
collected on its own, so one failing source never stops the others.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone

HOLIDAYS_URL = "https://date.nager.at/api/v3/PublicHolidays/{year}/{country}"
ADVISORY_URL = "https://travel.state.gov/_res/rss/TAsTWs.xml"
STORMS_URL = "https://www.nhc.noaa.gov/CurrentStorms.json"
JET_FUEL_URL = "https://api.eia.gov/v2/petroleum/pri/spt/data/"
JET_FUEL_SERIES = "EER_EPJK_PF4_RGC_DPG"  # U.S. Gulf Coast kerosene-type jet fuel spot price, $/gallon
MEXICO_ADVISORY = re.compile(r"^Mexico Travel Advisory\s*-\s*Level (\d)")
HURRICANE_SEASON = ((6, 1), (11, 30))  # Atlantic season, June 1 to November 30
SOURCE_ERRORS = (OSError, ValueError, KeyError, TypeError, ET.ParseError)


class MissingKey(Exception):
    """A source that needs a key the user has not set."""


def _get(url: str, urlopen=urllib.request.urlopen) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "fare-watch/0.1"})
    with urlopen(req, timeout=20) as resp:
        return resp.read()


def in_hurricane_season(day: date) -> bool:
    (m1, d1), (m2, d2) = HURRICANE_SEASON
    return (m1, d1) <= (day.month, day.day) <= (m2, d2)


# --- fetch: each returns plain rows, raises one of SOURCE_ERRORS or MissingKey ---

def fetch_holidays(years: list[int], urlopen=urllib.request.urlopen) -> list[dict]:
    rows = []
    for year in years:
        for country in ("US", "MX"):
            for h in json.loads(_get(HOLIDAYS_URL.format(year=year, country=country), urlopen)):
                if h.get("global"):  # skip holidays only some US states observe
                    rows.append({"country": country, "holiday_date": date.fromisoformat(h["date"]).isoformat(),
                                 "name": str(h["name"])[:80]})
    return rows


def fetch_advisory(urlopen=urllib.request.urlopen) -> dict:
    for item in ET.fromstring(_get(ADVISORY_URL, urlopen)).iter("item"):
        title = (item.findtext("title") or "").strip()
        if match := MEXICO_ADVISORY.match(title):
            link = (item.findtext("link") or "").strip()
            return {"level": int(match.group(1)), "title": title[:120],
                    "link": link if link.startswith("https://") else None}
    raise ValueError("no Mexico advisory in the feed")


def fetch_storms(urlopen=urllib.request.urlopen) -> dict:
    storms = json.loads(_get(STORMS_URL, urlopen))["activeStorms"]
    names = [f"{s.get('classification', '')} {s.get('name', '')}".strip() for s in storms]
    return {"active_storms": len(storms), "names": ", ".join(names)[:200]}


def fetch_jet_fuel(start: date, urlopen=urllib.request.urlopen) -> list[dict]:
    key = os.environ.get("EIA_API_KEY", "").strip()
    if not key:
        raise MissingKey("EIA_API_KEY is not set")
    query = urllib.parse.urlencode({
        "api_key": key, "frequency": "daily", "data[0]": "value", "facets[series][]": JET_FUEL_SERIES,
        "start": start.isoformat(), "sort[0][column]": "period", "sort[0][direction]": "asc", "length": 5000,
    })
    try:
        data = json.loads(_get(f"{JET_FUEL_URL}?{query}", urlopen))
    except urllib.error.HTTPError as exc:  # the message has no URL, so the key stays out of logs
        raise OSError(f"EIA HTTP {exc.code}") from None
    rows = []
    for r in data["response"]["data"]:
        if r.get("value") not in (None, ""):
            rows.append({"price_date": date.fromisoformat(r["period"]).isoformat(),
                         "usd_per_gallon": float(r["value"])})
    return rows


# --- store: upserts, so re-running a fetch never duplicates rows ---

def store_price_insights(conn, insights: dict[str, dict], fetched_at: str) -> int:
    """`insights` is {depart_date: generator.serpapi_fetch.price_insights(...)}."""
    n = 0
    for depart, pi in insights.items():
        rng = pi.get("typical_price_range") or [None, None]
        conn.execute("INSERT OR REPLACE INTO price_insights VALUES (?, ?, ?, ?, ?, ?)",
                     (depart, fetched_at, pi.get("lowest_price"), pi.get("price_level"), rng[0], rng[-1]))
        for seconds, usd in pi.get("history") or []:
            observed = datetime.fromtimestamp(seconds, timezone.utc).date().isoformat()
            conn.execute("INSERT OR REPLACE INTO price_history VALUES (?, ?, ?, ?)", (depart, observed, usd, fetched_at))
            n += 1
    return n


def store_rates(conn, rates: list[dict], fetched_at: str) -> int:
    for r in rates:
        conn.execute("INSERT OR REPLACE INTO fx_rates VALUES (?, ?, ?)", (r["date"], r["mxn_per_usd"], fetched_at))
    return len(rates)


def store_news(conn, stories: list[dict], seen_at: str) -> int:
    for s in stories:
        published = s["published"].isoformat() if s["published"] else None
        conn.execute("INSERT OR IGNORE INTO news_stories VALUES (?, ?, ?, ?, ?)",
                     (s["link"], s["title"], s["source"], published, seen_at))
    return len(stories)


def store_holidays(conn, rows: list[dict]) -> int:
    for r in rows:
        conn.execute("INSERT OR IGNORE INTO holidays VALUES (?, ?, ?)", (r["country"], r["holiday_date"], r["name"]))
    return len(rows)


def store_advisory(conn, advisory: dict, checked_at: str) -> int:
    conn.execute("INSERT OR REPLACE INTO travel_advisories VALUES (?, ?, ?, ?)",
                 (checked_at, advisory["level"], advisory["title"], advisory["link"]))
    return 1


def store_storms(conn, storms: dict, checked_at: str) -> int:
    conn.execute("INSERT OR REPLACE INTO storm_checks VALUES (?, ?, ?)",
                 (checked_at, storms["active_storms"], storms["names"]))
    return 1


def store_jet_fuel(conn, rows: list[dict], fetched_at: str) -> int:
    for r in rows:
        conn.execute("INSERT OR REPLACE INTO jet_fuel_prices VALUES (?, ?, ?)",
                     (r["price_date"], r["usd_per_gallon"], fetched_at))
    return len(rows)


def _news_client(settings):
    """A Claude client for the news-tone fallback, or None (kill switch on or no key)."""
    if settings.kill_switch or not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        return None
    from anthropic import Anthropic

    from agent.config import anthropic_client_kwargs
    return Anthropic(**anthropic_client_kwargs())


def collect_all(conn, now: datetime, urlopen=urllib.request.urlopen, settings=None) -> dict[str, str]:
    """Fetch and store every web source except SerpApi, then rate new headlines' tone.
    Returns {source: outcome} for printing."""
    from agent.config import load_settings
    from agent.news_sentiment import rate_headlines
    from dashboard.fx import fetch_rates
    from dashboard.news import fetch_news

    settings = settings or load_settings()

    stamp = now.isoformat(timespec="seconds")
    since = date.fromordinal(now.date().toordinal() - 60)
    jobs = {
        "exchange rate": lambda: store_rates(conn, fetch_rates(days=60, today=now.date(), urlopen=urlopen), stamp),
        "news": lambda: store_news(conn, fetch_news(limit=50, urlopen=urlopen), stamp),
        "holidays": lambda: store_holidays(conn, fetch_holidays([now.year, now.year + 1], urlopen)),
        "travel advisory": lambda: store_advisory(conn, fetch_advisory(urlopen), stamp),
        "storms": lambda: store_storms(conn, fetch_storms(urlopen), stamp),
        "jet fuel": lambda: store_jet_fuel(conn, fetch_jet_fuel(since, urlopen), stamp),
        "news tone": lambda: rate_headlines(conn, settings, _news_client(settings)),
    }
    outcomes = {}
    for name, job in jobs.items():
        try:
            result = job()
            outcomes[name] = result if isinstance(result, str) else f"saved {result} row(s)"
        except MissingKey as exc:
            outcomes[name] = f"skipped: {exc}"
        except SOURCE_ERRORS as exc:
            outcomes[name] = f"failed: {type(exc).__name__}: {str(exc)[:120]}"
    return outcomes
