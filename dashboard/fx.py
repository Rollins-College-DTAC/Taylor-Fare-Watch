"""US dollar to Mexican peso rate for the Fares page, from Frankfurter (free, no key).

Frankfurter serves the European Central Bank's daily reference rates (working days only).
Display only: the pipeline still converts MXN fares at the fixed `mxn_per_usd` in config.toml,
so a scored or reviewed import never changes because the market moved.
"""

from __future__ import annotations

import json
import urllib.request
from datetime import date, timedelta

URL = "https://api.frankfurter.dev/v1/{start}..?base=USD&symbols=MXN"


def parse_series(data: dict) -> list[dict]:
    """[{"date": "YYYY-MM-DD", "mxn_per_usd": float}], oldest first. ValueError on a bad reply."""
    rates = data.get("rates") if isinstance(data, dict) else None
    if not isinstance(rates, dict) or not rates:
        raise ValueError("no rates in the reply")
    series = []
    for day, values in sorted(rates.items()):
        rate = float(values["MXN"])
        if not 1 < rate < 100:  # a peso rate outside this range is a broken reply, not a market move
            raise ValueError(f"implausible USD/MXN rate {rate} on {day}")
        series.append({"date": date.fromisoformat(day).isoformat(), "mxn_per_usd": rate})
    return series


def fetch_rates(days: int = 60, today: date | None = None, urlopen=urllib.request.urlopen) -> list[dict]:
    """The last `days` days of rates. Raises OSError (network), ValueError or KeyError (bad reply)."""
    start = (today or date.today()) - timedelta(days=days)
    req = urllib.request.Request(URL.format(start=start.isoformat()), headers={"User-Agent": "fare-watch/0.1"})
    with urlopen(req, timeout=10) as resp:
        return parse_series(json.loads(resp.read()))
