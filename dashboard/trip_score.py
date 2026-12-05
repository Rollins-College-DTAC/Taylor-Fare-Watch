"""Trip score: one 0-100 number for "is now a good time to book Chicago to Cancun?", built from
the indicators on the Fares page. Higher is better.

Each part earns points up to its weight. A part with no data (jet fuel without EIA_API_KEY, say)
is left out and the total is rescaled over the parts that do have data, so a missing key doesn't
drag the score down.

    fare        40  best fare's place in Google's typical range for that day (below it = 40)
    advisory    20  State Department level: 1 = 20, 2 = 13.3, 3 = 6.7, 4 = 0
    storms      15  0 active off season = 15, 0 active in season = 12, -7.5 per active storm
    exchange    15  pesos per dollar change over the window: +10% or more = 15, flat = 7.5, -10% = 0
    jet fuel    10  price change over the window: -10% or more = 10, flat = 5, +10% = 0

No model is involved: every point comes from the formula above.
"""

from __future__ import annotations

from dataclasses import dataclass

WEIGHTS = {"fare": 40.0, "advisory": 20.0, "storms": 15.0, "exchange": 15.0, "jet_fuel": 10.0}
BANDS = ((0, 40, "Wait"), (40, 70, "Fair"), (70, 101, "Good time to book"))


@dataclass(frozen=True)
class Part:
    name: str
    points: float | None  # None = no data, left out of the total
    weight: float
    detail: str


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _change_pct(first: float, last: float) -> float:
    return (last - first) / first * 100 if first else 0.0


def fare_part(fare: float | None, typical_low: float | None, typical_high: float | None) -> Part:
    w = WEIGHTS["fare"]
    if fare is None or typical_low is None or typical_high is None or typical_high <= typical_low:
        return Part("Fare", None, w, "no typical range for that day")
    share = _clamp((typical_high - fare) / (typical_high - typical_low), 0, 1)
    return Part("Fare", w * share, w, f"${fare:,.0f} vs usual ${typical_low:,.0f}–${typical_high:,.0f}")


def advisory_part(level: int | None) -> Part:
    w = WEIGHTS["advisory"]
    if level is None:
        return Part("Travel advisory", None, w, "no advisory saved")
    return Part("Travel advisory", w * _clamp((4 - level) / 3, 0, 1), w, f"Level {level} of 4")


def storms_part(active: int | None, in_season: bool) -> Part:
    w = WEIGHTS["storms"]
    if active is None:
        return Part("Storms", None, w, "no storm check saved")
    base = w if not in_season else w * 0.8
    return Part("Storms", _clamp(base - active * w / 2, 0, w), w,
                f"{active} active, {'in' if in_season else 'off'} season")


def exchange_part(first: float | None, last: float | None) -> Part:
    w = WEIGHTS["exchange"]
    if not first or not last:
        return Part("Exchange rate", None, w, "no rates saved")
    pct = _change_pct(first, last)
    return Part("Exchange rate", w / 2 + w / 2 * _clamp(pct / 10, -1, 1), w, f"pesos per dollar {pct:+.1f}%")


def fuel_part(first: float | None, last: float | None) -> Part:
    w = WEIGHTS["jet_fuel"]
    if not first or not last:
        return Part("Jet fuel", None, w, "needs EIA_API_KEY")
    pct = _change_pct(first, last)
    return Part("Jet fuel", w / 2 + w / 2 * _clamp(-pct / 10, -1, 1), w, f"price {pct:+.1f}%")


def trip_score(parts: list[Part]) -> float | None:
    """0-100, rescaled over the parts with data; None if no part has data."""
    have = [p for p in parts if p.points is not None]
    if not have:
        return None
    return round(sum(p.points for p in have) / sum(p.weight for p in have) * 100, 1)


def band(score: float) -> str:
    return next(label for lo, hi, label in BANDS if lo <= score < hi)
