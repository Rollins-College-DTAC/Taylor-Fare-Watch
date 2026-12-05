"""Simulated news headlines, tone ratings and daily fares for the Fares page's outlook sections.

Real headlines and Google fare history take weeks to build up, so this fills `news_stories`,
`news_sentiment` and `price_history` with invented rows for a demo. Every row is tagged so it can
never pass for real data and can be removed in one call:

- news_stories: title starts with "Simulated:", source = SOURCE, link under LINK_PREFIX
- news_sentiment: expert = prompt_version = TAG
- price_history: depart_date = fetched_at = TAG

The link between news and fares is BUILT IN: each news day's average tone shifts the fare by
`effect` USD per tone point above or below neutral (3), starting 4 days later. So the correlation
the page finds is the one set here, not evidence about real news.
"""

from __future__ import annotations

import json
import math
import random
from datetime import date, timedelta

TAG = "simulated"
SOURCE = "Simulated (Fare Watch)"
LINK_PREFIX = "https://example.com/fare-watch/simulated/"
EFFECT_DELAY_DAYS = 4

HEADLINES = {
    1: ["Storm forecast threatens Cancun flights from Chicago", "Airline strike talk clouds O'Hare to Mexico routes",
        "Cancun resort area travel warning raised", "Midway delays spill into Mexico flights"],
    2: ["Fuel surcharge looms for Chicago to Cancun fares", "Fewer seats on Chicago Mexico routes next month",
        "Cancun airport construction slows arrivals", "Carrier trims winter flights from O'Hare to Cancun"],
    3: ["Chicago to Cancun schedules unchanged for winter", "Airlines file routine Mexico flight schedules",
        "Cancun visitor numbers steady this season", "Midway adds gate signage for Mexico flights"],
    4: ["New nonstop from Midway to Cancun announced", "Carrier adds seats on O'Hare to Cancun route",
        "Cancun hotel occupancy eases ahead of winter", "Chicago to Mexico fares holding below last year"],
    5: ["Fare sale: Chicago to Cancun nonstops discounted", "Two airlines launch competing Cancun routes from Chicago",
        "Cancun flights from Chicago see record capacity", "Price war on Chicago Mexico beach routes"],
}


def build(today: date, days: int = 60, seed: int = 7, effect: float = -6.0, news_share: float = 0.5) -> dict:
    """{"stories", "ratings", "fares"}: rows for the three tables, covering the `days` days before `today`."""
    rng = random.Random(seed)
    start = today - timedelta(days=days)
    tone: dict[date, float] = {}
    stories, ratings = [], []
    for i in range(days + 1):
        day = start + timedelta(days=i)
        if rng.random() >= news_share:
            continue
        levels = [max(1, min(5, round(rng.gauss(3, 1.1)))) for _ in range(rng.choice((1, 1, 2)))]
        scores = []
        for j, level in enumerate(levels):
            score = round(max(1.0, min(5.0, level + rng.uniform(-0.4, 0.4))), 2)
            scores.append(score)
            link = f"{LINK_PREFIX}{day.isoformat()}-{j}"
            title = f"Simulated: {rng.choice(HEADLINES[level])} ({day:%b} {day.day})"
            stamp = f"{day.isoformat()}T{rng.randint(6, 20):02d}:00:00+00:00"
            stories.append({"link": link, "title": title, "source": SOURCE, "published_at": stamp,
                            "first_seen_at": stamp[:19]})
            probs = {str(k): (0.8 if k == level else 0.05) for k in range(1, 6)}
            ratings.append({"link": link, "score": score, "label": level, "probs_json": json.dumps(probs),
                            "injection_prob": 0.0, "expert": TAG, "prompt_version": TAG, "rated_at": stamp})
        tone[day] = sum(scores) / len(scores)

    fares, shift = [], 0.0
    for i in range(days + 1):
        day = start + timedelta(days=i)
        news_day = day - timedelta(days=EFFECT_DELAY_DAYS)
        if news_day in tone:
            shift += effect * (tone[news_day] - 3)
        usd = 210 + 25 * math.sin(2 * math.pi * i / 7) + shift + rng.gauss(0, 6)
        fares.append({"depart_date": TAG, "observed_on": day.isoformat(), "lowest_usd": round(max(usd, 40.0), 2),
                      "fetched_at": TAG})
    return {"stories": stories, "ratings": ratings, "fares": fares}


def load(conn, rows: dict) -> dict[str, int]:
    """Replaces any earlier simulated rows with `rows`. Real rows are never touched."""
    remove(conn)
    for s in rows["stories"]:
        conn.execute("INSERT INTO news_stories VALUES (?, ?, ?, ?, ?)",
                     (s["link"], s["title"], s["source"], s["published_at"], s["first_seen_at"]))
    for r in rows["ratings"]:
        conn.execute("INSERT INTO news_sentiment VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (r["link"], r["score"], r["label"], r["probs_json"], r["injection_prob"], r["expert"],
                      r["prompt_version"], r["rated_at"]))
    for f in rows["fares"]:
        conn.execute("INSERT INTO price_history VALUES (?, ?, ?, ?)",
                     (f["depart_date"], f["observed_on"], f["lowest_usd"], f["fetched_at"]))
    return {k: len(v) for k, v in rows.items()}


def remove(conn) -> None:
    """Deletes every simulated row (and only those)."""
    conn.execute("DELETE FROM news_sentiment WHERE expert = ? AND link LIKE ?", (TAG, LINK_PREFIX + "%"))
    conn.execute("DELETE FROM news_stories WHERE source = ? AND link LIKE ?", (SOURCE, LINK_PREFIX + "%"))
    conn.execute("DELETE FROM price_history WHERE depart_date = ? AND fetched_at = ?", (TAG, TAG))
