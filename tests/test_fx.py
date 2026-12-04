import io
import json
from datetime import date

import pytest

from dashboard.fx import fetch_rates, parse_series

REPLY = {"amount": 1.0, "base": "USD", "start_date": "2026-11-02", "end_date": "2026-12-02",
         "rates": {"2026-12-02": {"MXN": 19.6104}, "2026-11-02": {"MXN": 18.7197}}}


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_parse_series_sorts_oldest_first():
    assert parse_series(REPLY) == [
        {"date": "2026-11-02", "mxn_per_usd": 18.7197}, {"date": "2026-12-02", "mxn_per_usd": 19.6104},
    ]


@pytest.mark.parametrize("reply", [{}, {"rates": {}}, {"rates": {"2026-12-02": {"MXN": 0.05}}}, [1, 2]])
def test_parse_series_rejects_broken_replies(reply):
    with pytest.raises(ValueError):
        parse_series(reply)


def test_fetch_rates_asks_for_the_last_30_days_in_pesos():
    urls = []

    def urlopen(req, timeout):
        urls.append(req.full_url)
        return Resp(json.dumps(REPLY).encode())

    assert len(fetch_rates(days=30, today=date(2026, 12, 2), urlopen=urlopen)) == 2
    assert urls == ["https://api.frankfurter.dev/v1/2026-11-02..?base=USD&symbols=MXN"]
