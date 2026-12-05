from datetime import date

from agent.db import connect
from agent.simulated_outlook import LINK_PREFIX, SOURCE, TAG, build, load, remove
from dashboard.fares import past_lowest_fares, stored_news
from dashboard.outlook import MIN_POINTS, daily_tone, tone_vs_fares

TODAY = date(2026, 12, 5)
SINCE = "2026-10-06"


def _db(tmp_path):
    return connect(tmp_path / "a.sqlite")


def test_every_row_is_tagged():
    rows = build(TODAY)
    assert rows["stories"] and rows["ratings"] and len(rows["fares"]) == 61
    assert all(s["title"].startswith("Simulated:") and s["source"] == SOURCE and s["link"].startswith(LINK_PREFIX)
               for s in rows["stories"])
    assert all(r["expert"] == TAG for r in rows["ratings"])
    assert all(f["depart_date"] == TAG and f["fetched_at"] == TAG for f in rows["fares"])


def test_outlook_gets_enough_points_and_finds_the_built_in_link(tmp_path):
    conn = _db(tmp_path)
    load(conn, build(TODAY, effect=-6.0))
    corr = tone_vs_fares(daily_tone(conn, SINCE), past_lowest_fares(conn, SINCE))
    assert corr["n"] >= MIN_POINTS
    assert corr["r"] < 0  # more positive news -> lower fares, as set by effect < 0
    assert all(s["title"].startswith("Simulated:") for s in stored_news(conn, SINCE))


def test_reload_replaces_and_remove_keeps_real_rows(tmp_path):
    conn = _db(tmp_path)
    conn.execute("INSERT INTO news_stories VALUES ('https://real.example/1', 'Real', 'Real News', "
                 "'2026-12-01T00:00:00+00:00', '2026-12-01T00:00:00')")
    conn.execute("INSERT INTO price_history VALUES ('2026-12-20', '2026-12-01', 250, '2026-12-02T00:00:00')")
    rows = build(TODAY)
    load(conn, rows)
    load(conn, rows)  # second load must not hit the primary keys
    assert conn.execute("SELECT COUNT(*) FROM news_stories").fetchone()[0] == len(rows["stories"]) + 1
    remove(conn)
    assert conn.execute("SELECT COUNT(*) FROM news_stories").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM news_sentiment").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM price_history").fetchone()[0] == 1
