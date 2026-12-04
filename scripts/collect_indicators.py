"""Fetch and save the Fares page indicators without a SerpApi fetch (no search credits used).

Usage: python scripts/collect_indicators.py
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.config import load_paths  # noqa: E402  (also loads .env)
from agent.db import open_db  # noqa: E402
from agent.indicators import collect_all  # noqa: E402

if __name__ == "__main__":
    conn = open_db(load_paths().sqlite)
    try:
        for source, outcome in collect_all(conn, datetime.now()).items():
            print(f"[indicators] {source}: {outcome}")
    finally:
        conn.close()
