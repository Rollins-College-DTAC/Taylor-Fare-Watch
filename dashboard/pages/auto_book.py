"""Auto-book page (SIMULATED): set a fare watch with a test card, then confirm or decline the
pending bookings the agent places when a great deal arrives. All logic is in agent/booking.py."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from agent.booking import BookingError, active_watch, cancel_watch, create_watch, list_bookings, resolve_booking  # noqa: E402
from dashboard.db import cloud_config, get_connection, write_connection  # noqa: E402
from dashboard.ui import empty_state, fmt_ts, page_header  # noqa: E402

CLOUD = cloud_config()

page_header(
    "Auto-book",
    "Watch for a great deal and place a pending booking when one arrives. A person confirms every booking.",
    badge=("Simulated — no real booking", "warning"),
)
st.warning(
    "**Simulation only.** No airline, booking site or payment processor is contacted, and no money moves. "
    "The card field accepts only payment-provider **test numbers** such as `4242 4242 4242 4242`; "
    "any other number is refused. Only the card brand and last four digits are saved. Never enter a real card.",
    icon="🧪",
)

flash = st.session_state.pop("book_flash", None)
if flash:
    getattr(st, flash[0])(flash[1])


def _with_write(fn, ok_message: str) -> None:
    wconn = write_connection()
    try:
        fn(wconn)
        st.session_state["book_flash"] = ("success", ok_message)
    except BookingError as exc:
        st.session_state["book_flash"] = ("error", str(exc))
    finally:
        wconn.close()
    st.rerun()


if CLOUD:
    st.info("Setting a watch and confirming bookings work only in the local app; the cloud app is read-only.")
    conn = get_connection()
    if conn is None:
        empty_state("No database yet", "Run the agent first.", icon="🧳")
        st.stop()
else:
    conn = write_connection()  # local: also creates the booking tables in an older database

try:
    watch = active_watch(conn)
    bookings = list_bookings(conn)
except Exception:  # an older cloud database without the booking tables
    watch, bookings = None, []

# --- The watch ---
st.subheader("Fare watch")
if watch is not None:
    rules = []
    if watch["max_fare_usd"] is not None:
        rules.append(f"at or under **\\${watch['max_fare_usd']:,.2f}**")
    if watch["min_z_below"] is not None:
        rules.append(f"at least **{watch['min_z_below']:.1f} standard deviations below** the rolling mean")
    st.success(
        f"Watching for a cheapest nonstop fare {' and '.join(rules)}. Test card: {watch['card_brand']} ending {watch['card_last4']}. "
        f"Set by {watch['created_by']}, {fmt_ts(watch['created_at'])}.",
        icon="👀",
    )
    if not CLOUD and st.button("Stop watching"):
        _with_write(lambda c: cancel_watch(c, watch["watch_id"]), "Watch stopped.")
elif not CLOUD:
    st.caption("No active watch. Set one: when a *published* import's cheapest nonstop meets your rule, "
               "the agent places a pending booking for you to confirm. Held imports are never booked.")

if not CLOUD:
    with st.form("new_watch", clear_on_submit=True):
        c1, c2 = st.columns(2)
        use_max = c1.checkbox("Fare at or under a price", value=True)
        max_fare = c1.number_input("Maximum fare (USD)", min_value=1.0, value=200.0, step=5.0)
        use_z = c2.checkbox("Unusually cheap (z-score)", value=False)
        min_z = c2.number_input("Standard deviations below normal", min_value=0.5, max_value=3.0, value=1.5, step=0.5,
                                help="The trigger holds anything more than 3 below, so keep this under 3.")
        c3, c4 = st.columns(2)
        card = c3.text_input("Test card number", placeholder="4242 4242 4242 4242", type="password",
                             help="Test numbers only. The number is checked, then dropped; only the last 4 are kept.")
        name = c4.text_input("Your name", placeholder="Who is setting this watch")
        label = "Replace the watch" if watch is not None else "Start watching"
        if st.form_submit_button(label, type="primary"):
            _with_write(
                lambda c: create_watch(c, card, name, max_fare if use_max else None, min_z if use_z else None),
                "Watch started. The agent checks every published import.",
            )

# --- Pending bookings ---
st.subheader("Bookings")
pending = [b for b in bookings if b["status"] == "pending"]
for b in pending:
    with st.container(border=True):
        st.markdown(
            f"**Pending: flight {b['flight_number']}**, {b['origin']} → {b['destination']}, "
            f"departs {b['depart_date']}"
            + (f", returns {b['return_date']}" if b["return_date"] else "")
            + f" — **${b['fare_usd']:,.2f}**".replace("$", "\\$")
        )
        st.caption(f"Why: {b['reason']}. From {b['file_name']}. Simulated code {b['confirmation_code']}, "
                   f"{b['card_brand']} ending {b['card_last4']}.".replace("$", "\\$"))
        if not CLOUD:
            cols = st.columns([3, 1, 1], gap="small")
            who = cols[0].text_input("Name", key=f"who-{b['booking_id']}", label_visibility="collapsed",
                                     placeholder="Your name (required)")
            if cols[1].button("Confirm", key=f"ok-{b['booking_id']}", type="primary", disabled=not who.strip(),
                              use_container_width=True):
                _with_write(lambda c: resolve_booking(c, b["booking_id"], "confirmed", who),
                            f"Simulated booking {b['confirmation_code']} confirmed. No real ticket was bought.")
            if cols[2].button("Decline", key=f"no-{b['booking_id']}", disabled=not who.strip(),
                              use_container_width=True):
                _with_write(lambda c: resolve_booking(c, b["booking_id"], "declined", who), "Booking declined.")

if not bookings:
    empty_state("No bookings yet", "Pending bookings appear here when a published fare meets the watch's rule.", icon="🧳")
else:
    df = pd.DataFrame([dict(b) for b in bookings])
    st.dataframe(
        df[["created_at", "status", "confirmation_code", "carrier_code", "flight_number", "origin", "destination",
            "depart_date", "fare_usd", "z", "decided_by", "file_name"]],
        hide_index=True, use_container_width=True,
        column_config={"fare_usd": st.column_config.NumberColumn("Fare", format="$%.2f"),
                       "z": st.column_config.NumberColumn("z", format="%.2f")},
    )

if not CLOUD:
    conn.close()
