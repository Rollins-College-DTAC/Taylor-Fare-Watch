"""SQLite connection, log table schemas and the run_sql helper.

All agent queries go through RunContext.run_sql so every statement is logged to sql_log
with the file it belongs to. Writes to the log tables themselves go through write_log,
which is deliberately not logged (otherwise logging would log itself forever).
"""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from tinydb import TinyDB

from agent import turso
from agent.config import turso_credentials

SCHEMA = """
CREATE TABLE IF NOT EXISTS run_log (
  run_id TEXT, step TEXT, file_name TEXT, file_sha256 TEXT,
  started_at TEXT, finished_at TEXT,
  rows_in INTEGER, rows_out INTEGER, rows_rejected INTEGER,
  status TEXT, message TEXT
);
CREATE TABLE IF NOT EXISTS sql_log (
  run_id TEXT, step TEXT, file_name TEXT,
  sql_text TEXT, params_json TEXT,
  rows_affected INTEGER, duration_ms INTEGER, executed_at TEXT
);
CREATE TABLE IF NOT EXISTS model_usage_log (
  call_id TEXT, run_id TEXT, step TEXT, task TEXT, expert TEXT, route_reason TEXT,
  prompt_version TEXT, input_tokens INTEGER, output_tokens INTEGER, latency_ms INTEGER,
  confidence REAL, estimated_cost_usd REAL, pii_redacted INTEGER, outcome TEXT, called_at TEXT
);
CREATE TABLE IF NOT EXISTS stats_log (
  run_id TEXT, step TEXT, method TEXT, formula_latex TEXT, inputs_json TEXT,
  result REAL, threshold REAL, interpretation TEXT, computed_at TEXT
);
CREATE TABLE IF NOT EXISTS decision_log (
  run_id TEXT, rule TEXT, statistic REAL, threshold REAL, p_value REAL,
  fired INTEGER, action TEXT, decided_at TEXT
);
CREATE TABLE IF NOT EXISTS incident_log (
  incident_id TEXT, run_id TEXT, kind TEXT, detail TEXT, status TEXT,
  decided_by TEXT, opened_at TEXT, closed_at TEXT
);
CREATE TABLE IF NOT EXISTS seen_files (
  file_sha256 TEXT PRIMARY KEY, file_name TEXT, run_id TEXT, first_seen_at TEXT
);
CREATE TABLE IF NOT EXISTS review_queue (
  review_id TEXT PRIMARY KEY, run_id TEXT, file_name TEXT, row_index INTEGER,
  task TEXT, reason TEXT, confidence REAL, record_json TEXT,
  status TEXT, opened_at TEXT, closed_at TEXT, resolved_by TEXT
);
CREATE TABLE IF NOT EXISTS model_cache (
  cache_key TEXT PRIMARY KEY, task TEXT, expert TEXT, prompt_version TEXT,
  response_json TEXT, input_tokens INTEGER, output_tokens INTEGER, created_at TEXT
);
CREATE TABLE IF NOT EXISTS imports (
  run_id TEXT PRIMARY KEY, file_name TEXT, landed_at TEXT,
  cheapest_nonstop_usd REAL, published INTEGER NOT NULL DEFAULT 0,
  held INTEGER NOT NULL DEFAULT 0, decided_at TEXT
);
CREATE TABLE IF NOT EXISTS quotes (
  run_id TEXT, file_name TEXT, row_index INTEGER, quote_id TEXT,
  carrier_code TEXT, flight_number TEXT, origin TEXT, destination TEXT,
  depart_date TEXT, return_date TEXT, fare_amount_usd REAL, fare_currency_quoted TEXT,
  cabin TEXT, seats_left INTEGER, nonstop INTEGER,
  checked_bag_included INTEGER, refundable INTEGER, price_hold_hours INTEGER,
  category TEXT, urgency TEXT, injection INTEGER,
  extract_outcome TEXT, loaded_at TEXT
);
-- Simulated auto-booking (agent/booking.py). Test card numbers only; only brand + last 4 stored.
CREATE TABLE IF NOT EXISTS booking_watches (
  watch_id TEXT PRIMARY KEY, max_fare_usd REAL, min_z_below REAL,
  card_brand TEXT, card_last4 TEXT, created_by TEXT, created_at TEXT,
  status TEXT, closed_at TEXT
);
CREATE TABLE IF NOT EXISTS bookings (
  booking_id TEXT PRIMARY KEY, watch_id TEXT, run_id TEXT, file_name TEXT, quote_id TEXT,
  carrier_code TEXT, flight_number TEXT, origin TEXT, destination TEXT,
  depart_date TEXT, return_date TEXT, fare_usd REAL, z REAL, reason TEXT,
  card_brand TEXT, card_last4 TEXT, confirmation_code TEXT, status TEXT,
  created_at TEXT, decided_by TEXT, decided_at TEXT
);
CREATE VIEW IF NOT EXISTS gold_imports AS
  SELECT * FROM imports WHERE published = 1;
CREATE VIEW IF NOT EXISTS gold_quotes AS
  SELECT q.* FROM quotes q JOIN imports i ON q.run_id = i.run_id WHERE i.published = 1;
-- Context for the Fares page (agent/indicators.py). Display data: written by the fetch, never
-- read by the pipeline or a model. Upserts keep one row per key, so history builds up over time.
CREATE TABLE IF NOT EXISTS price_history (
  depart_date TEXT, observed_on TEXT, lowest_usd REAL, fetched_at TEXT,
  PRIMARY KEY (depart_date, observed_on)
);
CREATE TABLE IF NOT EXISTS price_insights (
  depart_date TEXT, fetched_at TEXT, lowest_usd REAL, price_level TEXT,
  typical_low_usd REAL, typical_high_usd REAL, PRIMARY KEY (depart_date, fetched_at)
);
CREATE TABLE IF NOT EXISTS fx_rates (rate_date TEXT PRIMARY KEY, mxn_per_usd REAL, fetched_at TEXT);
CREATE TABLE IF NOT EXISTS news_stories (
  link TEXT PRIMARY KEY, title TEXT, source TEXT, published_at TEXT, first_seen_at TEXT
);
CREATE TABLE IF NOT EXISTS holidays (
  country TEXT, holiday_date TEXT, name TEXT, PRIMARY KEY (country, holiday_date, name)
);
CREATE TABLE IF NOT EXISTS travel_advisories (checked_at TEXT PRIMARY KEY, level INTEGER, title TEXT, link TEXT);
CREATE TABLE IF NOT EXISTS storm_checks (checked_at TEXT PRIMARY KEY, active_storms INTEGER, names TEXT);
CREATE TABLE IF NOT EXISTS jet_fuel_prices (price_date TEXT PRIMARY KEY, usd_per_gallon REAL, fetched_at TEXT);
CREATE TABLE IF NOT EXISTS news_sentiment (
  link TEXT PRIMARY KEY, score REAL, label INTEGER, probs_json TEXT, injection_prob REAL,
  expert TEXT, prompt_version TEXT, rated_at TEXT
);
"""

MAX_LOGGED_TEXT = 80  # long text values are shortened in sql_log


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None)  # autocommit: each statement is durable
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # the dashboard can read while the agent writes
    conn.executescript(SCHEMA)
    return conn


def open_db(path: Path):
    """Turso when TURSO_DATABASE_URL and TURSO_AUTH_TOKEN are set, otherwise the SQLite file
    at `path`. Both answer execute/executescript/close the same way."""
    creds = turso_credentials()
    if creds is None:
        return connect(path)
    conn = turso.Connection(*creds)
    conn.executescript(SCHEMA + turso.DOCS_SCHEMA)
    return conn


def open_raw_store(path: Path, conn):
    """The raw (NoSQL) layer next to `conn`: Turso's `documents` table, or TinyDB at `path`."""
    if isinstance(conn, turso.Connection):
        return turso.DocStore(conn)
    return TinyDB(path, encoding="utf-8", ensure_ascii=False, indent=1)


def write_log(conn: sqlite3.Connection, table: str, row: dict) -> int:
    """Insert into a log table without logging the insert. Returns the new rowid."""
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    return conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(row.values())).lastrowid


def tokens_used_today(conn: sqlite3.Connection) -> int:
    """Input + output tokens already logged today (UTC), for the daily budget cap."""
    today = now_utc()[:10]
    row = conn.execute(
        "SELECT COALESCE(SUM(input_tokens), 0) + COALESCE(SUM(output_tokens), 0) AS total "
        "FROM model_usage_log WHERE substr(called_at, 1, 10) = ?",
        (today,),
    ).fetchone()
    return row["total"]


def _shorten(value):
    if isinstance(value, str) and len(value) > MAX_LOGGED_TEXT:
        return value[: MAX_LOGGED_TEXT - 3] + "..."
    return value


@dataclass
class RunContext:
    """One file's trip through the pipeline: its run ID, file name and connection."""

    conn: sqlite3.Connection
    run_id: str
    file_name: str
    file_sha256: str = ""

    def run_sql(self, step: str, sql: str, params: tuple | list = ()) -> list[sqlite3.Row]:
        """Run one statement with ? placeholders and record it in sql_log."""
        start = time.perf_counter()
        cur = self.conn.execute(sql, params)
        rows = cur.fetchall() if cur.description else []
        affected = len(rows) if cur.description else cur.rowcount
        write_log(self.conn, "sql_log", {
            "run_id": self.run_id, "step": step, "file_name": self.file_name,
            "sql_text": " ".join(sql.split()),
            "params_json": json.dumps([_shorten(p) for p in params], ensure_ascii=False),
            "rows_affected": affected,
            "duration_ms": round((time.perf_counter() - start) * 1000),
            "executed_at": now_utc(),
        })
        return rows

    def log_model_call(
        self, step: str, task: str, expert: str, route_reason: str, *,
        prompt_version: str = "", input_tokens: int = 0, output_tokens: int = 0,
        latency_ms: int = 0, confidence: float | None = None,
        estimated_cost_usd: float = 0.0, pii_redacted: bool = False, outcome: str = "valid",
    ) -> str:
        """Record one expert call in model_usage_log. Returns the generated call_id."""
        call_id = f"call-{uuid.uuid4().hex[:12]}"
        write_log(self.conn, "model_usage_log", {
            "call_id": call_id, "run_id": self.run_id, "step": step, "task": task,
            "expert": expert, "route_reason": route_reason, "prompt_version": prompt_version,
            "input_tokens": input_tokens, "output_tokens": output_tokens,
            "latency_ms": latency_ms, "confidence": confidence,
            "estimated_cost_usd": estimated_cost_usd, "pii_redacted": int(pii_redacted),
            "outcome": outcome, "called_at": now_utc(),
        })
        return call_id
