"""Simulated auto-booking: a fare watch that places a pending booking when a great deal arrives.

SIMULATED ONLY. Nothing here contacts an airline, a booking site or a payment processor.
The card field accepts only payment-provider test numbers (TEST_CARDS, published by Stripe
for testing); any other number is refused, so a real card can never be entered. Only the
card brand and last four digits are stored; the full number is never written anywhere.

Governance: the agent never books on its own. When a published import's cheapest nonstop
fare meets an active watch's rule, Act places a *pending* booking with an invented
confirmation code; a person confirms or declines it on the dashboard's Auto-book page.
A held import is never offered for booking (a fare that trips the z-score trigger may be a
mistake fare or bad data), and a watch has at most one pending booking at a time.
"""

from __future__ import annotations

import re
import secrets
import sqlite3
import uuid

from agent.db import RunContext, now_utc, write_log

# Published payment-provider test numbers (Stripe's test-mode cards). No real card has them.
TEST_CARDS = {
    "4242424242424242": "Visa",
    "4000056655665556": "Visa (debit)",
    "5555555555554444": "Mastercard",
    "2223003122003222": "Mastercard",
    "378282246310005": "American Express",
    "6011111111111117": "Discover",
}
DECISIONS = ("confirmed", "declined")
MAX_NAME = 60


class BookingError(Exception):
    """A refused card, a bad rule, or a booking that can't be confirmed/declined."""


def check_test_card(number: str) -> tuple[str, str]:
    """Returns (brand, last4) for a published test number; raises BookingError otherwise.
    The number is never stored or logged, and the error message never repeats it."""
    digits = re.sub(r"[\s-]", "", number or "")
    if digits not in TEST_CARDS:
        raise BookingError(
            "Only payment-provider test card numbers are accepted (for example 4242 4242 4242 4242). "
            "This is a simulation: never enter a real card."
        )
    return TEST_CARDS[digits], digits[-4:]


def _name(value: str) -> str:
    value = (value or "").strip()
    if not value or len(value) > MAX_NAME or not value.isprintable():
        raise BookingError(f"a name of 1-{MAX_NAME} printable characters is required")
    return value


def create_watch(
    conn: sqlite3.Connection, card_number: str, created_by: str,
    max_fare_usd: float | None = None, min_z_below: float | None = None,
) -> str:
    """Start a fare watch. At least one rule: a fare at or under max_fare_usd, and/or a fare at
    least min_z_below standard deviations under the rolling mean (z <= -min_z_below). Any
    watch already active is cancelled, so there is one active watch at a time."""
    if max_fare_usd is None and min_z_below is None:
        raise BookingError("set a maximum fare, a z-score rule, or both")
    if max_fare_usd is not None and max_fare_usd <= 0:
        raise BookingError("the maximum fare must be more than $0")
    if min_z_below is not None and min_z_below <= 0:
        raise BookingError("the z-score rule must be more than 0 standard deviations below normal")
    created_by = _name(created_by)
    brand, last4 = check_test_card(card_number)
    now = now_utc()
    conn.execute("UPDATE booking_watches SET status = 'cancelled', closed_at = ? WHERE status = 'active'", (now,))
    watch_id = f"watch-{uuid.uuid4().hex[:8]}"
    conn.execute(
        "INSERT INTO booking_watches (watch_id, max_fare_usd, min_z_below, card_brand, card_last4, "
        "created_by, created_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, 'active')",
        (watch_id, max_fare_usd, min_z_below, brand, last4, created_by, now),
    )
    return watch_id


def cancel_watch(conn: sqlite3.Connection, watch_id: str) -> None:
    conn.execute(
        "UPDATE booking_watches SET status = 'cancelled', closed_at = ? WHERE watch_id = ? AND status = 'active'",
        (now_utc(), watch_id),
    )


def active_watch(conn) -> sqlite3.Row | None:
    rows = conn.execute("SELECT * FROM booking_watches WHERE status = 'active' ORDER BY created_at DESC LIMIT 1").fetchall()
    return rows[0] if rows else None


def meets_rule(watch, fare_usd: float, z: float | None) -> tuple[bool, str]:
    """Both rules that are set must hold. z is None when the trigger had too little history."""
    reasons = []
    if watch["max_fare_usd"] is not None:
        if fare_usd > watch["max_fare_usd"]:
            return False, f"${fare_usd:.2f} is above the ${watch['max_fare_usd']:.2f} limit"
        reasons.append(f"${fare_usd:.2f} is at or under ${watch['max_fare_usd']:.2f}")
    if watch["min_z_below"] is not None:
        if z is None:
            return False, "not enough fare history for a z-score yet"
        if z > -watch["min_z_below"]:
            return False, f"z = {z:.2f} is not {watch['min_z_below']:.1f} or more below normal"
        reasons.append(f"z = {z:.2f} is {watch['min_z_below']:.1f} or more standard deviations below normal")
    return True, " and ".join(reasons)


def check_deal(ctx: RunContext, z: float | None) -> str:
    """Called by Act after an import is published. Places a pending booking for this import's
    cheapest nonstop quote if it meets the active watch's rule. Returns a log message."""
    watch_rows = ctx.run_sql(
        "act", "SELECT * FROM booking_watches WHERE status = ? ORDER BY created_at DESC LIMIT 1", ("active",)
    )
    if not watch_rows:
        return ""
    watch = watch_rows[0]
    pending = ctx.run_sql(
        "act", "SELECT booking_id FROM bookings WHERE watch_id = ? AND status = ?", (watch["watch_id"], "pending")
    )
    if pending:
        return f"auto-book: {pending[0]['booking_id']} is still waiting for a person, no new booking"
    quotes = ctx.run_sql(
        "act",
        "SELECT * FROM quotes WHERE run_id = ? AND nonstop = 1 AND fare_amount_usd IS NOT NULL "
        "ORDER BY fare_amount_usd LIMIT 1",
        (ctx.run_id,),
    )
    if not quotes:
        return "auto-book: no nonstop quote to check"
    q = quotes[0]
    ok, why = meets_rule(watch, q["fare_amount_usd"], z)
    write_log(ctx.conn, "decision_log", {
        "run_id": ctx.run_id, "rule": "auto_book", "statistic": z if z is not None else q["fare_amount_usd"],
        "threshold": -watch["min_z_below"] if watch["min_z_below"] is not None else watch["max_fare_usd"],
        "p_value": None, "fired": int(ok), "action": "pending_booking" if ok else "no_booking",
        "decided_at": now_utc(),
    })
    if not ok:
        return f"auto-book: no deal ({why})"
    booking_id = f"book-{uuid.uuid4().hex[:8]}"
    code = "SIM-" + "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
    ctx.run_sql(
        "act",
        "INSERT INTO bookings (booking_id, watch_id, run_id, file_name, quote_id, carrier_code, flight_number, "
        "origin, destination, depart_date, return_date, fare_usd, z, reason, card_brand, card_last4, "
        "confirmation_code, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (booking_id, watch["watch_id"], ctx.run_id, ctx.file_name, q["quote_id"], q["carrier_code"],
         q["flight_number"], q["origin"], q["destination"], q["depart_date"], q["return_date"],
         q["fare_amount_usd"], z, why, watch["card_brand"], watch["card_last4"], code, "pending", now_utc()),
    )
    return f"auto-book: pending simulated booking {booking_id} ({code}), {why}; waiting for a person to confirm"


def list_bookings(conn, limit: int = 50) -> list:
    return conn.execute("SELECT * FROM bookings ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()


def resolve_booking(conn: sqlite3.Connection, booking_id: str, decision: str, decided_by: str) -> None:
    """A person confirms or declines a pending booking. Confirming closes the watch as booked."""
    if decision not in DECISIONS:
        raise BookingError(f"unknown decision {decision!r}")
    decided_by = _name(decided_by)
    row = conn.execute("SELECT watch_id, status FROM bookings WHERE booking_id = ?", (booking_id,)).fetchone()
    if row is None:
        raise BookingError(f"no booking {booking_id}")
    if row["status"] != "pending":
        raise BookingError(f"{booking_id} is already {row['status']}")
    now = now_utc()
    conn.execute(
        "UPDATE bookings SET status = ?, decided_by = ?, decided_at = ? WHERE booking_id = ?",
        (decision, decided_by, now, booking_id),
    )
    if decision == "confirmed":
        conn.execute(
            "UPDATE booking_watches SET status = 'booked', closed_at = ? WHERE watch_id = ? AND status = 'active'",
            (now, row["watch_id"]),
        )
