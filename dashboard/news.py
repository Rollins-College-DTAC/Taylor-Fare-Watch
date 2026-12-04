"""Chicago-to-Mexico flight headlines for the Fares page, from Google News RSS (free, no key).

Display only: headlines are text written by strangers, so they never reach a model or the
pipeline. Titles are escaped before Streamlit renders them as Markdown, and only https links
are kept.
"""

from __future__ import annotations

import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

# Google News ignores most of a long OR query, so two short searches are merged.
QUERIES = ("Cancun flights when:60d", '(Chicago OR "O\'Hare" OR Midway) Mexico flights when:60d')
FEED_URLS = tuple(
    "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"})
    for q in QUERIES
)
# Google News also matches loosely, so each title must be about flights, name a Mexican
# destination, and tie it to the US: Chicago, an airline that flies the route, or "U.S.".
FLIGHTS = re.compile(r"\bflights?\b|nonstop|non-stop|airfares?|\bfares?\b|airlines?|\broutes?\b", re.I)
MEXICO = re.compile(r"(?<!gulf of )mexic|canc[uú]n|vallarta|los cabos|guadalajara|monterrey|tulum|cozumel|mazatl|riviera maya", re.I)
US_LINK = re.compile(
    r"chicago|o.hare|midway|united(?! states)|american airlines|southwest|frontier|spirit|volaris"
    r"|aeromexico|viva aerobus|delta|sun country", re.I)
US_NAME = re.compile(r"\bU\.S\.|\bUS\b")  # case-sensitive, so the word "us" doesn't count
MARKDOWN_SPECIAL = "\\`*_{}[]()<>#+-.!|$~"
OLDEST = datetime.min.replace(tzinfo=timezone.utc)


def md_escape(text: str) -> str:
    """Plain text for st.markdown: no links, formatting or LaTeX ($) from a headline."""
    return "".join(f"\\{c}" if c in MARKDOWN_SPECIAL else c for c in text)


def is_relevant(title: str) -> bool:
    return bool(FLIGHTS.search(title) and MEXICO.search(title)
                and (US_LINK.search(title) or US_NAME.search(title)))


def parse_feed(xml_bytes: bytes) -> list[dict]:
    """Relevant stories: title (publisher suffix removed), source, published (or None), link."""
    stories = []
    for item in ET.fromstring(xml_bytes).iter("item"):
        title = (item.findtext("title") or "").strip()
        source = (item.findtext("source") or "").strip()
        link = (item.findtext("link") or "").strip()
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3]
        if not title or not link.startswith("https://") or not is_relevant(title):
            continue
        try:
            published = parsedate_to_datetime(item.findtext("pubDate"))
        except (TypeError, ValueError):
            published = None
        stories.append({"title": title, "source": source, "published": published,
                        "link": link.replace("(", "%28").replace(")", "%29")})
    return stories


def merge(stories: list[dict], limit: int = 10) -> list[dict]:
    """Newest first, one copy of a headline that several outlets ran."""
    newest = sorted(stories, key=lambda s: s["published"] or OLDEST, reverse=True)
    seen, unique = set(), []
    for s in newest:
        key = re.sub(r"[^a-z0-9]", "", s["title"].lower())
        if key not in seen:
            seen.add(key)
            unique.append(s)
    return unique[:limit]


def fetch_news(limit: int = 10, urlopen=urllib.request.urlopen) -> list[dict]:
    """Raises OSError (network) or ET.ParseError (bad feed); the page shows a note instead."""
    stories = []
    for url in FEED_URLS:
        req = urllib.request.Request(url, headers={"User-Agent": "fare-watch/0.1"})
        with urlopen(req, timeout=10) as resp:
            stories += parse_feed(resp.read())
    return merge(stories, limit)
