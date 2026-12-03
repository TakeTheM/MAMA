from datetime import UTC, datetime

import httpx
import pytest

from app import trends


def test_feed_only_uses_unique_recent_search_terms():
    feed = b"""<rss><channel>
      <title>Daily Search Trends</title>
      <item><title> Winter  outfit </title><pubDate>Thu, 03 Dec 2026 10:00:00 +0900</pubDate>
        <description>Unrelated external content</description></item>
      <item><title>WINTER OUTFIT</title><pubDate>Thu, 03 Dec 2026 11:00:00 +0900</pubDate></item>
      <item><title>Yesterday</title><pubDate>Wed, 02 Dec 2026 11:00:00 +0900</pubDate></item>
      <item><title>Future</title><pubDate>Thu, 03 Dec 2026 13:00:00 +0900</pubDate></item>
      <item><title>Unknown time</title></item>
    </channel></rss>"""

    assert trends._parse_keywords(feed, datetime(2026, 12, 3, 3, 0, 1, tzinfo=UTC)) == ("Winter outfit",)


@pytest.mark.parametrize("feed_available", [True, False])
def test_feed_success_and_failure_are_cached(monkeypatch, feed_available):
    calls = []

    def fetch():
        calls.append(True)
        if not feed_available:
            raise httpx.ReadTimeout("Google request timed out")
        return ("빵집",)

    monkeypatch.setattr(trends, "_fetch_keywords", fetch)
    monkeypatch.setattr(trends, "_cached_keywords", ())
    monkeypatch.setattr(trends, "_expires_at", 0.0)
    monkeypatch.setattr(trends, "monotonic", lambda: 10.0)

    expected = ("빵집",) if feed_available else ()
    assert trends.trending_keywords() == expected
    assert trends.trending_keywords() == expected
    assert calls == [True]
