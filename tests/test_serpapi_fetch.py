import dataclasses
import io
import json
import urllib.error
from datetime import date, timedelta

import pytest
from tinydb import TinyDB

from agent.config import Paths
from agent.db import connect
from agent.etl import scan_inbox
from agent.router import route
from generator.serpapi_fetch import FEED, departure_days, fetch_day, price_insights, to_quotes
from tests.test_etl import TEST_SETTINGS

DAY = date.today() + timedelta(days=9)  # live fares must depart between today and a year out


def leg(airline, number, origin, dest="CUN"):
    return {"airline": airline, "flight_number": number, "travel_class": "Economy",
            "departure_airport": {"id": origin, "time": "2027-04-09 07:15"},
            "arrival_airport": {"id": dest, "time": "2027-04-09 11:40"}}


SAMPLE = {
    "best_flights": [{"flights": [leg("American", "AA 1234", "ORD")], "price": 189, "type": "One way"}],
    "other_flights": [
        {"flights": [leg("Frontier", "F9 1550", "ORD")], "price": 143},
        {"flights": [leg("Southwest", "WN 22", "MDW")], "price": 210},
        {"flights": [leg("United", "UA 900", "ORD")]},  # no price: skipped
    ],
}


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_urlopen(payload, status=200):
    def urlopen(url, timeout):
        body = json.dumps(payload).encode()
        if status != 200:
            raise urllib.error.HTTPError(url, status, "error", {}, io.BytesIO(body))
        return FakeResponse(body)
    return urlopen


def test_to_quotes_maps_itineraries_into_the_feed_shape():
    quotes = to_quotes(SAMPLE, DAY, "2026-12-02T18:00:00")
    assert [(q["airline"], q["flightNumber"], q["from"], q["to"], q["price"], q["stops"]) for q in quotes] == [
        ("American", "AA 1234", "ORD", "CUN", 189, 0),
        ("Frontier", "F9 1550", "ORD", "CUN", 143, 0),
        ("Southwest", "WN 22", "MDW", "CUN", 210, 0),
    ]
    assert quotes[0]["quoteId"] == f"SA-{DAY}-00" and quotes[0]["departDate"] == DAY.isoformat()


def test_fetch_day_treats_no_results_as_empty_and_raises_on_other_errors():
    no_results = {"error": "Google Flights hasn't returned any results for this query."}
    assert fetch_day(DAY, "secret-key", fake_urlopen(no_results)) == {}
    with pytest.raises(RuntimeError) as exc:
        fetch_day(DAY, "secret-key", fake_urlopen({"error": "Invalid API key."}, status=401))
    assert "Invalid API key" in str(exc.value) and "secret-key" not in str(exc.value)
    assert fetch_day(DAY, "secret-key", fake_urlopen(SAMPLE)) == SAMPLE


def test_departure_days_start_today_and_cross_month_ends():
    assert len(departure_days(date(2026, 12, 2))) == 30
    assert departure_days(date(2026, 12, 31), 2) == [date(2026, 12, 31), date(2027, 1, 1)]


def test_price_insights_keeps_googles_history_and_drops_bad_points():
    data = {"price_insights": {"lowest_price": 428, "price_level": "typical", "typical_price_range": [195, 520],
                               "price_history": [[1791003600, 282], [1791090000, None], ["x", 300], [1796191200, 428]]}}
    assert price_insights(data) == {"lowest_price": 428, "price_level": "typical", "typical_price_range": [195, 520],
                                    "history": [[1791003600, 282.0], [1796191200, 428.0]]}
    assert price_insights({}) is None


def test_router_sends_structured_feeds_to_rules_without_the_kill_switch():
    settings = dataclasses.replace(TEST_SETTINGS, kill_switch=False, structured_feed=True)
    assert route("classify", settings, 0).expert == "rules"
    assert route("extract", settings, 0).expert == "rules"
    assert route("explain", settings, 0).expert == settings.escalate_model


def test_serpapi_import_loads_real_carriers_with_no_model_calls(tmp_path):
    paths = Paths.under(tmp_path)
    paths.inbox.mkdir(parents=True)
    feed = {"feed": FEED, "generatedAt": "2026-12-02T18:00:00",
            "quotes": to_quotes(SAMPLE, DAY, "2026-12-02T18:00:00")}
    (paths.inbox / "farewatch_20261202-1800_serpapi.json").write_text(json.dumps(feed))
    conn = connect(paths.sqlite)
    raw_db = TinyDB(paths.raw_json)
    # Kill switch off and no client: any model call would crash, so this proves rules handled it.
    settings = dataclasses.replace(TEST_SETTINGS, kill_switch=False)
    outcome = scan_inbox(paths, conn, raw_db, settings, client=None)

    assert outcome[0]["status"] == "landed"
    rows = conn.execute("SELECT carrier_code, flight_number, origin, fare_amount_usd, nonstop "
                        "FROM gold_quotes ORDER BY fare_amount_usd").fetchall()
    assert [tuple(r) for r in rows] == [
        ("F9", "F91550", "ORD", 143.0, 1), ("AA", "AA1234", "ORD", 189.0, 1), ("WN", "WN22", "MDW", 210.0, 1),
    ]
    experts = {tuple(r) for r in conn.execute("SELECT expert, route_reason FROM model_usage_log")}
    assert experts == {("rules", "structured feed: fields arrive as clean data, no model needed")}
    raw_db.close()
    conn.close()


def test_live_fare_for_a_flight_that_already_left_is_quarantined(tmp_path):
    paths = Paths.under(tmp_path)
    paths.inbox.mkdir(parents=True)
    past = date.today() - timedelta(days=1)
    feed = {"feed": FEED, "quotes": to_quotes(SAMPLE, past, "2026-12-02T18:00:00")[:1]}
    (paths.inbox / "farewatch_20261202-1800_serpapi.json").write_text(json.dumps(feed))
    conn = connect(paths.sqlite)
    raw_db = TinyDB(paths.raw_json)
    scan_inbox(paths, conn, raw_db, dataclasses.replace(TEST_SETTINGS, kill_switch=False), client=None)
    assert conn.execute("SELECT COUNT(*) FROM quotes").fetchone()[0] == 0
    raw_db.close()
    conn.close()
