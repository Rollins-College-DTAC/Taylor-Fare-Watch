"""Fill the Fares page's news and past-fare tables with tagged, simulated rows for a demo.

Usage:
  python scripts/simulate_outlook_data.py            # 60 days, seed 7, effect -6 USD per tone point
  python scripts/simulate_outlook_data.py --effect 0 # no built-in link between news and fares
  python scripts/simulate_outlook_data.py --remove   # delete every simulated row, keep real ones

The news/fare link is set by --effect, so whatever correlation the page shows was put there here.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.config import load_paths  # noqa: E402  (also loads .env)
from agent.db import open_db  # noqa: E402
from agent.simulated_outlook import build, load, remove  # noqa: E402

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--effect", type=float, default=-6.0,
                        help="USD fare change per tone point above neutral, 4 days after the news")
    parser.add_argument("--remove", action="store_true", help="delete simulated rows and stop")
    args = parser.parse_args()
    conn = open_db(load_paths().sqlite)
    try:
        if args.remove:
            remove(conn)
            print("[simulate] removed every simulated news, tone and fare row")
        else:
            counts = load(conn, build(date.today(), args.days, args.seed, args.effect))
            print(f"[simulate] saved {counts['stories']} headlines, {counts['ratings']} tone ratings, "
                  f"{counts['fares']} daily fares (effect {args.effect:+.1f} USD per tone point)")
    finally:
        conn.close()
