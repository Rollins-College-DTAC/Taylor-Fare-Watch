import pytest

from agent.config import Paths
from agent.db import connect, now_utc
from dashboard.fares import best_fare, daily_fares


@pytest.fixture
def conn(tmp_path):
    c = connect(Paths.under(tmp_path).sqlite)
    yield c
    c.close()


def seed_import(conn, run_id, published):
    conn.execute(
        "INSERT INTO imports (run_id, file_name, landed_at, published, held) VALUES (?, ?, ?, ?, 0)",
        (run_id, f"{run_id}.csv", now_utc(), int(published)),
    )


def seed_quote(conn, run_id, row_index, day, fare, flight="LK330"):
    conn.execute(
        "INSERT INTO quotes (run_id, file_name, row_index, quote_id, flight_number, depart_date, "
        "fare_amount_usd, loaded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (run_id, f"{run_id}.csv", row_index, f"{run_id}-{row_index}", flight, day, fare, now_utc()),
    )


def test_daily_fares_min_mean_max_per_day_published_only(conn):
    seed_import(conn, "run-1", published=True)
    seed_import(conn, "run-2", published=False)
    seed_quote(conn, "run-1", 0, "2027-04-02", 300.0)
    seed_quote(conn, "run-1", 1, "2027-04-01", 200.0)
    seed_quote(conn, "run-1", 2, "2027-04-01", 400.0)
    seed_quote(conn, "run-1", 3, "2027-04-03", None)   # no fare: left out
    seed_quote(conn, "run-2", 0, "2027-04-01", 50.0)   # held import: left out

    assert daily_fares(conn) == [
        {"day": "2027-04-01", "min_usd": 200.0, "mean_usd": 300.0, "max_usd": 400.0, "quotes": 2},
        {"day": "2027-04-02", "min_usd": 300.0, "mean_usd": 300.0, "max_usd": 300.0, "quotes": 1},
    ]


def test_best_fare_is_cheapest_published_quote(conn):
    assert best_fare(conn) is None
    seed_import(conn, "run-1", published=True)
    seed_import(conn, "run-2", published=False)
    seed_quote(conn, "run-1", 0, "2027-04-05", 250.0, flight="RJ906")
    seed_quote(conn, "run-1", 1, "2027-04-06", 199.0, flight="LK907")
    seed_quote(conn, "run-2", 0, "2027-04-01", 50.0)

    best = best_fare(conn)
    assert (best["fare_amount_usd"], best["flight_number"], best["depart_date"]) == (199.0, "LK907", "2027-04-06")


def test_only_the_latest_published_import_counts(conn):
    seed_import(conn, "run-old", published=True)
    seed_import(conn, "run-new", published=True)
    seed_import(conn, "run-held", published=False)
    seed_quote(conn, "run-old", 0, "2027-04-01", 99.0)     # stale price: ignored
    seed_quote(conn, "run-new", 0, "2027-04-01", 250.0)
    seed_quote(conn, "run-held", 0, "2027-04-01", 50.0)    # not published: ignored

    assert best_fare(conn)["fare_amount_usd"] == 250.0
    assert [d["min_usd"] for d in daily_fares(conn)] == [250.0]


def test_cheapest_over_time_lists_published_imports_oldest_first(conn):
    from dashboard.fares import cheapest_over_time
    for run_id, landed, cheapest, published in [
        ("run-b", "2026-12-02T10:00:00+00:00", 220.0, 1),
        ("run-a", "2026-12-01T10:00:00+00:00", 250.0, 1),
        ("run-held", "2026-12-03T10:00:00+00:00", 90.0, 0),
        ("run-none", "2026-12-04T10:00:00+00:00", None, 1),
    ]:
        conn.execute("INSERT INTO imports (run_id, file_name, landed_at, cheapest_nonstop_usd, published, held) "
                     "VALUES (?, ?, ?, ?, ?, 0)", (run_id, f"{run_id}.json", landed, cheapest, published))
    assert [r["cheapest_nonstop_usd"] for r in cheapest_over_time(conn)] == [250.0, 220.0]



def test_real_serpapi_fetch_beats_newer_simulated_import(conn):
    conn.execute("INSERT INTO imports (run_id, file_name, landed_at, published, held) "
                 "VALUES ('real', 'farewatch_20261202-1822_serpapi.json', '2026-12-02T23:00:00+00:00', 1, 0)")
    conn.execute("INSERT INTO imports (run_id, file_name, landed_at, published, held) "
                 "VALUES ('sim', 'farewatch_20261208-0200.csv', '2026-12-08T02:00:00+00:00', 1, 0)")
    seed_quote(conn, "real", 0, "2026-12-08", 181.0, flight="F944")
    seed_quote(conn, "sim", 0, "2027-04-17", 99.0, flight="PW593")

    assert best_fare(conn)["flight_number"] == "F944"
    assert [d["day"] for d in daily_fares(conn)] == ["2026-12-08"]
