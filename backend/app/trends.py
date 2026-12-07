"""Recent South Korean search terms from Google's public Trending Now RSS feed."""

import asyncio
import logging
import re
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
FETCH_DEADLINE_SECONDS = 3.0
MAX_DRAFT_KEYWORDS = 5
_WORDS = re.compile(r"[^\W_]+")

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


async def _fetch_keywords() -> tuple[str, ...]:
    content = bytearray()
    async with asyncio.timeout(FETCH_DEADLINE_SECONDS):
        async with httpx.AsyncClient(timeout=2.0, trust_env=False) as client:
            async with client.stream("GET", RSS_URL) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes():
                    if len(content) + len(chunk) > MAX_FEED_BYTES:
                        raise ValueError("Google Trends feed is too large")
                    content.extend(chunk)
    return _parse_keywords(bytes(content), datetime.now(UTC))


def trending_keywords() -> tuple[str, ...]:
    global _cached_keywords, _expires_at
    # Expired keywords are never passed to drafts waiting on another refresh.
    if not _cache_lock.acquire(blocking=False):
        return ()
    try:
        if monotonic() < _expires_at:
            return _cached_keywords
        try:
            _cached_keywords = asyncio.run(_fetch_keywords())
        except Exception:
            logger.exception("Google Trends feed unavailable during draft generation")
            _cached_keywords = ()
        _expires_at = monotonic() + (CACHE_SECONDS if _cached_keywords else RETRY_SECONDS)
        return _cached_keywords
    finally:
        _cache_lock.release()


def relevant_keywords(keywords: tuple[str, ...], *product_fields: str | None) -> list[str]:
    # Require the entire search phrase to appear in a single field. Partial matches
    # could introduce an unrelated person, brand, or news event alongside a product word.
    fields = [" " + " ".join(_WORDS.findall(value.casefold())) + " " for value in product_fields if value]
    selected = []
    for keyword in keywords:
        words = _WORDS.findall(keyword.casefold())
        if words and any(" " + " ".join(words) + " " in field for field in fields):
            selected.append(keyword)
            if len(selected) == MAX_DRAFT_KEYWORDS:
                break
    return selected
