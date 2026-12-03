"""Recent South Korean search terms from Google's public Trending Now RSS feed."""

import logging
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from threading import Lock
from time import monotonic
from xml.etree import ElementTree

import httpx

RSS_URL = "https://trends.google.com/trending/rss?geo=KR"
MAX_FEED_BYTES = 1_000_000
MAX_KEYWORDS = 30
MAX_AGE = timedelta(hours=24)
CACHE_SECONDS = 600
RETRY_SECONDS = 60

logger = logging.getLogger(__name__)
_cache_lock = Lock()
_cached_keywords: tuple[str, ...] = ()
_expires_at = 0.0


def _parse_keywords(content: bytes, now: datetime) -> tuple[str, ...]:
    root = ElementTree.fromstring(content)
    keywords = []
    seen = set()
    for item in root.findall("./channel/item"):
        title = " ".join(item.findtext("title", "").split())
        if not title or len(title) > 100 or title.casefold() in seen:
            continue
        try:
            published = parsedate_to_datetime(item.findtext("pubDate", ""))
        except ValueError:
            continue
        if published.tzinfo is None or not now - MAX_AGE <= published <= now:
            continue
        keywords.append(title)
        seen.add(title.casefold())
        if len(keywords) == MAX_KEYWORDS:
            break
    return tuple(keywords)


def _fetch_keywords() -> tuple[str, ...]:
    content = bytearray()
    with httpx.stream("GET", RSS_URL, timeout=2.0, trust_env=False) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes(chunk_size=16_384):
            content.extend(chunk)
            if len(content) > MAX_FEED_BYTES:
                raise ValueError("Google Trends feed is too large")
    return _parse_keywords(bytes(content), datetime.now(UTC))


def trending_keywords() -> tuple[str, ...]:
    global _cached_keywords, _expires_at
    with _cache_lock:
        if monotonic() < _expires_at:
            return _cached_keywords
        try:
            _cached_keywords = _fetch_keywords()
        except (httpx.HTTPError, ElementTree.ParseError, ValueError):
            logger.warning("Google Trends feed unavailable during draft generation")
            _cached_keywords = ()
        _expires_at = monotonic() + (CACHE_SECONDS if _cached_keywords else RETRY_SECONDS)
        return _cached_keywords
