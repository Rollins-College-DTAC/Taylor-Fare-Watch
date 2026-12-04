"""Writes one import of real Google Flights fares (via SerpApi) into inbox/.

Usage:
    python -m generator.serpapi_fetch              # departures from today through the next 29 days
    python -m generator.serpapi_fetch --days 3     # only today and the next 2 days (3 searches)

One search per departure day: one-way, ORD and MDW to CUN, nonstop, economy, USD. Each search
uses one SerpApi credit (identical searches within an hour are served from cache for free).
The file uses the same JSON feed shape as the simulated generator, so the agent pipeline
reads it unchanged. Needs SERPAPI_API_KEY in .env.

Each search also carries Google's price insights for that departure day: about two months of
past daily lowest prices, the typical range and a low/typical/high label. Those are saved to the
database (price_history, price_insights), and so are the other indicators the Fares page shows
(agent/indicators.py: exchange rate, news, holidays, travel advisory, storms, jet fuel). They are
display data and do not pass through the pipeline.
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

from agent.config import load_paths  # also loads .env
from agent.db import open_db
from agent.indicators import collect_all, store_price_insights
from generator.generate import FILE_PREFIX, INBOX, PROCESSED, unique_path, write_atomic

ENDPOINT = "https://serpapi.com/search"
FEED = "serpapi-google-flights"
NO_RESULTS = "hasn't returned any results"


def search_params(day: date, api_key: str) -> dict:
    return {
        "engine": "google_flights", "departure_id": "ORD,MDW", "arrival_id": "CUN",
        "outbound_date": day.isoformat(), "type": "2", "stops": "1", "travel_class": "1",
        "currency": "USD", "hl": "en", "gl": "us", "api_key": api_key,
    }


def fetch_day(day: date, api_key: str, urlopen=urllib.request.urlopen) -> dict:
    """SerpApi's JSON for one departure day; an empty result set when Google has no flights."""
    url = f"{ENDPOINT}?{urllib.parse.urlencode(search_params(day, api_key))}"
    try:
        with urlopen(url, timeout=60) as resp:
            data = json.loads(resp.read())
    except urllib.error.HTTPError as exc:  # the message never includes the URL, so the key stays out of logs
        try:
            data = json.loads(exc.read())
        except ValueError:
            raise RuntimeError(f"SerpApi HTTP {exc.code}") from None
    if "error" in data:
        if NO_RESULTS in data["error"]:
            return {}
        raise RuntimeError(f"SerpApi: {data['error']}")
    return data


def to_quotes(data: dict, day: date, quoted_at: str) -> list[dict]:
    """One quote per itinerary, keyed like the simulated JSON feed. Itineraries with no price are skipped."""
    quotes = []
    for item in data.get("best_flights", []) + data.get("other_flights", []):
        legs = item.get("flights") or []
        if not legs or item.get("price") is None:
            continue
        first, last = legs[0], legs[-1]
        quotes.append({
            "quoteId": f"SA-{day.isoformat()}-{len(quotes):02d}",
            "airline": first.get("airline"),
            "flightNumber": first.get("flight_number"),
            "from": first.get("departure_airport", {}).get("id"),
            "to": last.get("arrival_airport", {}).get("id"),
            "departDate": day.isoformat(),
            "returnDate": None,
            "price": item["price"],  # a plain number in the requested currency (USD)
            "cabinClass": first.get("travel_class"),
            "seatsLeft": None,
            "stops": len(legs) - 1,
            "quotedAt": quoted_at,
            "note": None,
        })
    return quotes


def departure_days(start: date, count: int = 30) -> list[date]:
    return [start + timedelta(days=i) for i in range(count)]


def price_insights(data: dict) -> dict | None:
    """Google's view of one departure day: lowest price, label, typical range and daily history
    as [[unix_seconds, usd], ...]. None when the search had no insights."""
    pi = data.get("price_insights")
    if not isinstance(pi, dict):
        return None
    history = [[int(t), float(p)] for t, p in (pi.get("price_history") or [])
               if isinstance(t, (int, float)) and isinstance(p, (int, float)) and p > 0]
    return {"lowest_price": pi.get("lowest_price"), "price_level": pi.get("price_level"),
            "typical_price_range": pi.get("typical_price_range"), "history": history}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Write one import of real Google Flights fares into inbox/.")
    parser.add_argument("--days", type=int, default=30, help="departure days from today (one search each, default 30)")
    args = parser.parse_args(argv)

    api_key = os.environ.get("SERPAPI_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("SERPAPI_API_KEY is not set (add it to .env)")

    now = datetime.now()
    quoted_at = now.isoformat(timespec="seconds")
    quotes, insights = [], {}
    for day in departure_days(now.date(), args.days):
        data = fetch_day(day, api_key)
        found = to_quotes(data, day, quoted_at)
        if (pi := price_insights(data)) is not None:
            insights[day.isoformat()] = pi
        print(f"[serpapi] {day}: {len(found)} nonstop fare(s)", flush=True)
        quotes += found

    conn = open_db(load_paths().sqlite)
    try:
        saved = store_price_insights(conn, insights, quoted_at)
        print(f"[serpapi] saved {saved} Google past-price point(s) for {len(insights)} departure day(s)", flush=True)
        for source, outcome in collect_all(conn, now).items():
            print(f"[indicators] {source}: {outcome}", flush=True)
    finally:
        conn.close()
    if not quotes:
        raise SystemExit("no fares found; nothing written")

    INBOX.mkdir(parents=True, exist_ok=True)
    path = unique_path(INBOX, f"{FILE_PREFIX}_{now:%Y%m%d-%H%M}_serpapi", ".json",
                       (PROCESSED, PROCESSED.with_name("quarantine")))
    write_atomic(path, json.dumps({"feed": FEED, "generatedAt": quoted_at, "quotes": quotes}, indent=2))
    print(f"[serpapi] wrote {path.name} ({len(quotes)} fares)", flush=True)


if __name__ == "__main__":
    main()
