"""Simulated auto-book: test cards only, one pending booking at a time, a person confirms."""

from datetime import datetime

import pytest
from tinydb import TinyDB

from agent.booking import (
    BookingError, active_watch, check_test_card, create_watch, list_bookings, meets_rule, resolve_booking,
)
from agent.config import Paths
from agent.db import connect
from agent.decide import MIN_HISTORY
from agent.etl import scan_inbox
from tests.test_decide import TEST_SETTINGS, write_batch


@pytest.fixture
def env(tmp_path):
    paths = Paths.under(tmp_path)
    conn = connect(paths.sqlite)
    raw_db = TinyDB(paths.raw_json, encoding="utf-8")
    yield paths, conn, raw_db
    raw_db.close()
    conn.close()


def test_only_published_test_cards_are_accepted():
    assert check_test_card("4242 4242 4242 4242") == ("Visa", "4242")
    assert check_test_card("5555-5555-5555-4444") == ("Mastercard", "4444")
    for bad in ("4111 1111 1111 1112", "4532015112830366", "", "abcd"):  # the second passes Luhn
        with pytest.raises(BookingError) as exc:
            check_test_card(bad)
        assert bad.replace(" ", "") not in str(exc.value) or not bad  # never echoes the number


def test_watch_stores_only_brand_and_last4(env):
    _, conn, _ = env
    create_watch(conn, "4242424242424242", "Taylor", max_fare_usd=250)
    row = dict(active_watch(conn))
    assert row["card_last4"] == "4242" and row["card_brand"] == "Visa"
    dump = "\n".join(conn.iterdump())
    assert "4242424242424242" not in dump


def test_watch_needs_a_rule_and_a_name(env):
    _, conn, _ = env
    with pytest.raises(BookingError):
        create_watch(conn, "4242424242424242", "Taylor")
    with pytest.raises(BookingError):
        create_watch(conn, "4242424242424242", "  ", max_fare_usd=200)


def test_a_new_watch_replaces_the_old_one(env):
    _, conn, _ = env
    first = create_watch(conn, "4242424242424242", "Taylor", max_fare_usd=250)
    second = create_watch(conn, "4242424242424242", "Taylor", max_fare_usd=200)
    assert active_watch(conn)["watch_id"] == second
    assert conn.execute("SELECT status FROM booking_watches WHERE watch_id = ?", (first,)).fetchone()[0] == "cancelled"


def test_meets_rule():
    both = {"max_fare_usd": 200.0, "min_z_below": 1.5}
    assert meets_rule(both, 180, -2.0)[0]
    assert not meets_rule(both, 210, -2.0)[0]
    assert not meets_rule(both, 180, -1.0)[0]
    assert not meets_rule(both, 180, None)[0]
    assert meets_rule({"max_fare_usd": None, "min_z_below": 1.0}, 999, -1.2)[0]


def test_published_deal_becomes_one_pending_booking_and_a_person_confirms(env):
    paths, conn, raw_db = env
    create_watch(conn, "4242 4242 4242 4242", "Taylor", max_fare_usd=10_000)
    now = datetime(2026, 10, 21, 9, 0)
    for seq in range(3):
        write_batch(paths, seq, now)
    scan_inbox(paths, conn, raw_db, TEST_SETTINGS, client=None)

    bookings = list_bookings(conn)
    assert len(bookings) == 1  # later deals wait while one is pending
    b = bookings[0]
    assert b["status"] == "pending" and b["confirmation_code"].startswith("SIM-")
    cheapest = conn.execute(
        "SELECT MIN(fare_amount_usd) FROM quotes WHERE run_id = ? AND nonstop = 1", (b["run_id"],)
    ).fetchone()[0]
    assert b["fare_usd"] == cheapest

    with pytest.raises(BookingError):
        resolve_booking(conn, b["booking_id"], "confirmed", "")
    resolve_booking(conn, b["booking_id"], "confirmed", "Taylor")
    assert list_bookings(conn)[0]["status"] == "confirmed"
    assert active_watch(conn) is None  # the watch is closed as booked
    with pytest.raises(BookingError):
        resolve_booking(conn, b["booking_id"], "declined", "Taylor")


def test_a_held_import_is_never_booked(env):
    paths, conn, raw_db = env
    now = datetime(2026, 10, 21, 9, 0)
    for seq in range(MIN_HISTORY):
        write_batch(paths, seq, now)
    scan_inbox(paths, conn, raw_db, TEST_SETTINGS, client=None)
    create_watch(conn, "4242424242424242", "Taylor", max_fare_usd=10_000, min_z_below=1.0)
    write_batch(paths, MIN_HISTORY, now, force_anomaly="mistake_fare")
    outcomes = scan_inbox(paths, conn, raw_db, TEST_SETTINGS, client=None)
    assert "HELD" in outcomes[-1]["message"]
    assert list_bookings(conn) == []
