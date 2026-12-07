from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Event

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


@pytest.mark.parametrize("error", [None, httpx.ReadTimeout("timeout"), httpx.StreamConsumed()])
def test_feed_success_and_failure_are_cached(monkeypatch, error):
    calls = []

    async def fetch():
        calls.append(True)
        if error is not None:
            raise error
        return ("빵집",)

    monkeypatch.setattr(trends, "_fetch_keywords", fetch)
    monkeypatch.setattr(trends, "_cached_keywords", ())
    monkeypatch.setattr(trends, "_expires_at", 0.0)
    monkeypatch.setattr(trends, "monotonic", lambda: 10.0)

    expected = ("빵집",) if error is None else ()
    assert trends.trending_keywords() == expected
    assert trends.trending_keywords() == expected
    assert calls == [True]



def test_concurrent_draft_does_not_wait_for_feed_refresh(monkeypatch):
    started = Event()
    finish = Event()

    async def fetch():
        started.set()
        assert finish.wait(5)
        return ("빵집",)

    monkeypatch.setattr(trends, "_fetch_keywords", fetch)
    monkeypatch.setattr(trends, "_cached_keywords", ("expired",))
    monkeypatch.setattr(trends, "_expires_at", 0.0)
    with ThreadPoolExecutor(max_workers=2) as workers:
        refresh = workers.submit(trends.trending_keywords)
        assert started.wait(5)
        try:
            assert workers.submit(trends.trending_keywords).result(timeout=2) == ()
        finally:
            finish.set()
        assert refresh.result(timeout=5) == ("빵집",)


def test_oversized_feed_falls_back_to_no_keywords(monkeypatch):
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(200, content=b"12345")))
    monkeypatch.setattr(trends.httpx, "AsyncClient", lambda **kwargs: client)
    monkeypatch.setattr(trends, "MAX_FEED_BYTES", 4)
    monkeypatch.setattr(trends, "_cached_keywords", ())
    monkeypatch.setattr(trends, "_expires_at", 0.0)
    assert trends.trending_keywords() == ()


def test_relevance_requires_full_phrase_and_caps_results():
    keywords = ("뉴스", "유명인 빵", "빵", "커피", "우유", "꿀", "잼", "치즈")
    assert trends.relevant_keywords(keywords, "빵집", None, "빵·커피 우유 꿀 잼 치즈") == [
        "빵", "커피", "우유", "꿀", "잼",
    ]
    assert trends.relevant_keywords(("빵",), "빵집") == []
