import io
import json
from datetime import date, datetime, timezone

import pytest

from agent import indicators
from agent.config import Paths
from agent.db import connect
from tests.test_etl import TEST_SETTINGS
from dashboard.fares import (
    holidays_by_day, jet_fuel, latest_insights, latest_row, past_lowest_fares, stored_news, stored_rates,
)

NOV_1, NOV_2 = 1793491200, 1793577600  # 2026-11-01 and 2026-11-02, 00:00 UTC

ADVISORY_RSS = b"""<rss><channel>
<item><title>Mexicali Fake Item</title><link>https://travel.state.gov/x</link></item>
<item><title>Mexico Travel Advisory - Level 2: Exercise Increased Caution</title>
<link>https://travel.state.gov/content/travel/en/traveladvisories/traveladvisories/mexico-travel-advisory.html</link></item>
</channel></rss>"""


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_web(routes: dict):
    """urlopen that answers by URL substring; anything unmatched is a network error."""
    def urlopen(req, timeout):
        for needle, body in routes.items():
            if needle in req.full_url:
                return Resp(body if isinstance(body, bytes) else json.dumps(body).encode())
        raise OSError(f"no route for {req.full_url}")
    return urlopen


@pytest.fixture
def conn(tmp_path):
    c = connect(Paths.under(tmp_path).sqlite)
    yield c
    c.close()


def test_fetch_holidays_keeps_national_holidays_for_both_countries():
    web = fake_web({
        "/2027/US": [{"date": "2027-01-01", "name": "New Year's Day", "global": True},
                     {"date": "2027-03-01", "name": "State-only Day", "global": False}],
        "/2027/MX": [{"date": "2027-02-01", "name": "Constitution Day", "global": True}],
    })
    assert indicators.fetch_holidays([2027], web) == [
        {"country": "US", "holiday_date": "2027-01-01", "name": "New Year's Day"},
        {"country": "MX", "holiday_date": "2027-02-01", "name": "Constitution Day"},
    ]


def test_fetch_advisory_reads_the_mexico_level():
    advisory = indicators.fetch_advisory(fake_web({"TAsTWs": ADVISORY_RSS}))
    assert advisory["level"] == 2 and advisory["link"].startswith("https://travel.state.gov/")
    with pytest.raises(ValueError):
        indicators.fetch_advisory(fake_web({"TAsTWs": b"<rss><channel></channel></rss>"}))


def test_fetch_storms_counts_active_storms():
    web = fake_web({"CurrentStorms": {"activeStorms": [{"classification": "HU", "name": "Beryl"}]}})
    assert indicators.fetch_storms(web) == {"active_storms": 1, "names": "HU Beryl"}


def test_fetch_jet_fuel_needs_a_key_and_parses_prices(monkeypatch):
    monkeypatch.delenv("EIA_API_KEY", raising=False)
    with pytest.raises(indicators.MissingKey):
        indicators.fetch_jet_fuel(date(2026, 10, 1), fake_web({}))
    monkeypatch.setenv("EIA_API_KEY", "test-key")
    web = fake_web({"api.eia.gov": {"response": {"data": [
        {"period": "2026-11-30", "value": "2.15"}, {"period": "2026-12-01", "value": None}]}}})
    assert indicators.fetch_jet_fuel(date(2026, 10, 1), web) == [{"price_date": "2026-11-30", "usd_per_gallon": 2.15}]


def test_hurricane_season():
    assert indicators.in_hurricane_season(date(2026, 9, 10))
    assert not indicators.in_hurricane_season(date(2026, 12, 2))


def test_price_history_builds_up_and_reads_cheapest_per_day(conn):
    first = {"2026-12-10": {"lowest_price": 280, "price_level": "typical", "typical_price_range": [195, 520],
                            "history": [[NOV_1, 300.0], [NOV_2, 280.0]]}}
    second = {"2026-12-11": {"lowest_price": 250, "price_level": "low", "typical_price_range": [200, 500],
                             "history": [[NOV_1, 250.0], [NOV_2, 290.0]]},
              "2026-12-10": {"lowest_price": 270, "price_level": "low", "typical_price_range": [195, 520],
                             "history": [[NOV_2, 280.0]]}}
    indicators.store_price_insights(conn, first, "2026-12-01T09:00:00")
    indicators.store_price_insights(conn, second, "2026-12-02T09:00:00")
    indicators.store_price_insights(conn, second, "2026-12-02T09:00:00")  # re-run: no duplicates

    assert past_lowest_fares(conn, "2026-10-01") == [{"date": "2026-11-01", "usd": 250.0},
                                                     {"date": "2026-11-02", "usd": 280.0}]
    assert conn.execute("SELECT COUNT(*) FROM price_history").fetchone()[0] == 4
    assert latest_insights(conn)["2026-12-10"]["price_level"] == "low"  # newest fetch wins


def test_rates_news_holidays_and_checks_round_trip(conn):
    indicators.store_rates(conn, [{"date": "2026-11-02", "mxn_per_usd": 18.7}], "t1")
    indicators.store_rates(conn, [{"date": "2026-11-02", "mxn_per_usd": 18.8}], "t2")
    assert stored_rates(conn, "2026-11-01") == [{"date": "2026-11-02", "mxn_per_usd": 18.8}]

    story = {"title": "United ends Tulum flights", "source": "AP", "link": "https://news.google.com/a",
             "published": datetime(2026, 11, 3, tzinfo=timezone.utc)}
    indicators.store_news(conn, [story], "t1")
    indicators.store_news(conn, [story], "t2")
    assert [s["title"] for s in stored_news(conn, "2026-10-01")] == ["United ends Tulum flights"]
    assert stored_news(conn, "2026-11-10") == []

    indicators.store_holidays(conn, [{"country": "US", "holiday_date": "2026-12-25", "name": "Christmas Day"},
                                     {"country": "MX", "holiday_date": "2026-12-25", "name": "Christmas Day"}])
    assert holidays_by_day(conn, "2026-12-01", "2026-12-31") == {"2026-12-25": "MX: Christmas Day; US: Christmas Day"}

    indicators.store_advisory(conn, {"level": 2, "title": "Mexico - Level 2", "link": None}, "2026-12-01T00:00:00")
    indicators.store_advisory(conn, {"level": 3, "title": "Mexico - Level 3", "link": None}, "2026-12-02T00:00:00")
    assert latest_row(conn, "travel_advisories")["level"] == 3
    indicators.store_jet_fuel(conn, [{"price_date": "2026-11-30", "usd_per_gallon": 2.15}], "t1")
    assert jet_fuel(conn, "2026-11-01") == [{"date": "2026-11-30", "usd_per_gallon": 2.15}]


def test_collect_all_keeps_going_when_sources_fail(conn, monkeypatch):
    monkeypatch.delenv("EIA_API_KEY", raising=False)
    web = fake_web({"CurrentStorms": {"activeStorms": []}, "TAsTWs": ADVISORY_RSS})  # everything else errors
    outcomes = indicators.collect_all(conn, datetime(2026, 12, 2, 9, 0), web, settings=TEST_SETTINGS)
    assert outcomes["storms"] == "saved 1 row(s)" and outcomes["travel advisory"] == "saved 1 row(s)"
    assert outcomes["jet fuel"].startswith("skipped")
    assert outcomes["news"].startswith("failed") and outcomes["exchange rate"].startswith("failed")
