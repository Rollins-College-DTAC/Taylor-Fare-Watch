import io
import xml.etree.ElementTree as ET

import pytest

from dashboard.news import FEED_URLS, fetch_news, is_relevant, md_escape, merge, parse_feed

FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Google News</title>
<item>
  <title>Frontier adds Chicago-Cancun flights - Chicago Tribune</title>
  <link>https://news.google.com/rss/articles/abc?oc=5</link>
  <pubDate>Mon, 30 Nov 2026 14:00:00 GMT</pubDate>
  <source url="https://www.chicagotribune.com">Chicago Tribune</source>
</item>
<item>
  <title>Fares to Cancun drop to $99 on Spirit [deal] - Travel Weekly</title>
  <link>https://news.google.com/rss/articles/def</link>
  <pubDate>Tue, 01 Dec 2026 09:30:00 GMT</pubDate>
  <source url="https://www.travelweekly.com">Travel Weekly</source>
</item>
<item>
  <title>Bad link to Cancun flights on United</title>
  <link>javascript:alert(1)</link>
  <pubDate>Wed, 02 Dec 2026 09:30:00 GMT</pubDate>
</item>
<item>
  <title>Route 66 road trip ideas from Chicago - Choose Chicago</title>
  <link>https://news.google.com/rss/articles/route66</link>
  <pubDate>Wed, 02 Dec 2026 10:00:00 GMT</pubDate>
  <source url="https://www.choosechicago.com">Choose Chicago</source>
</item>
<item>
  <title>United adds Mexico City flights - AP</title>
  <link>https://news.google.com/rss/articles/(x)</link>
  <source url="https://apnews.com">AP</source>
</item>
</channel></rss>"""


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_parse_feed_keeps_relevant_safe_stories_without_publisher_suffix():
    stories = parse_feed(FEED)
    assert [(s["title"], s["source"]) for s in stories] == [
        ("Frontier adds Chicago-Cancun flights", "Chicago Tribune"),
        ("Fares to Cancun drop to $99 on Spirit [deal]", "Travel Weekly"),
        ("United adds Mexico City flights", "AP"),
    ]
    assert stories[2]["published"] is None
    assert stories[2]["link"] == "https://news.google.com/rss/articles/%28x%29"


@pytest.mark.parametrize("title, relevant", [
    ("American Airlines cancels most U.S.-Cancun flights", True),
    ("US air traffic outage delays flights at Mexico's Cancun airport", True),
    ("United Airlines ends Tulum flights", True),
    ("Cancun to Milan flight diverts to Bermuda", False),             # no US link
    ("Flight aborts over the Gulf of Mexico, American Airlines says", False),
    ("Join us on flights to Cancun this winter", False),             # lowercase "us" is not the US
    ("United States travelers face delays", False),                   # no flight word or Mexico
    ("Route 66 road trip from Chicago", False),
])
def test_is_relevant(title, relevant):
    assert is_relevant(title) is relevant


def test_merge_newest_first_dedupes_and_limits():
    stories = parse_feed(FEED)
    merged = merge(stories + stories)  # two searches returning the same stories
    assert [s["source"] for s in merged] == ["Travel Weekly", "Chicago Tribune", "AP"]  # undated last
    assert len(merge(stories, limit=1)) == 1


def test_md_escape_stops_links_formatting_and_latex():
    assert md_escape("Fares drop to $99 [deal](x) *now*") == r"Fares drop to \$99 \[deal\]\(x\) \*now\*"


def test_fetch_news_reads_every_search_and_raises_on_garbage():
    urls = []

    def urlopen(req, timeout):
        urls.append(req.full_url)
        return Resp(FEED)

    assert len(fetch_news(urlopen=urlopen)) == 3
    assert urls == list(FEED_URLS)
    with pytest.raises(ET.ParseError):
        fetch_news(urlopen=lambda req, timeout: Resp(b"<html>not rss"))
