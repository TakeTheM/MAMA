"""Collect short-lived keyword signals from configured social APIs."""

import asyncio
import json
import logging
import re
from collections import Counter
from datetime import timedelta
from secrets import compare_digest
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db, utcnow
from app.models import SocialTrendSnapshot
from app.trends import relevant_keywords

logger = logging.getLogger(__name__)
router = APIRouter(include_in_schema=False)
GRAPH_API = "https://graph.facebook.com/v26.0"
YOUTUBE_VIDEOS = "https://www.googleapis.com/youtube/v3/videos"
SNAPSHOT_MAX_AGE = timedelta(hours=36)
HASHTAG = re.compile(r"(?<!\w)#([^\W]{1,60})(?!\w)")
SEED = re.compile(r"[^\W]{1,60}")
MAX_KEYWORDS = 50
MAX_RESPONSE_BYTES = 512_000


async def _read_json(client, url, *, params, headers):
    content = bytearray()
    async with client.stream("GET", url, params=params, headers=headers) as response:
        response.raise_for_status()
        async for chunk in response.aiter_bytes():
            if len(content) + len(chunk) > MAX_RESPONSE_BYTES:
                raise ValueError("Oversized social API response")
            content.extend(chunk)
    return json.loads(content)


async def _youtube(client, api_key):
    payload = await _read_json(
        client, YOUTUBE_VIDEOS,
        params={
            "part": "snippet", "chart": "mostPopular", "regionCode": "KR",
            "maxResults": 50, "fields": "items(snippet(tags))",
        },
        headers={"X-Goog-Api-Key": api_key},
    )
    keywords = dict.fromkeys(
        " ".join(tag.casefold().split())
        for video in payload["items"]
        for tag in video.get("snippet", {}).get("tags", [])
        if isinstance(tag, str) and 0 < len(tag.strip()) <= 60
    )
    return list(keywords)[:MAX_KEYWORDS]


async def _instagram_seed(client, params, headers, seed):
    match = await _read_json(client, f"{GRAPH_API}/ig_hashtag_search", params={**params, "q": seed}, headers=headers)
    if "data" in match:
        if not match["data"]:
            return {}
        match = match["data"][0]
    hashtag_id = match["id"]
    if not isinstance(hashtag_id, str) or not re.fullmatch(r"[0-9]+", hashtag_id):
        raise ValueError("Unexpected Instagram hashtag ID")
    posts = await _read_json(
        client, f"{GRAPH_API}/{hashtag_id}/recent_media",
        params={**params, "fields": "id,caption", "limit": 25}, headers=headers,
    )
    return {
        post["id"]: {tag.casefold() for tag in HASHTAG.findall(post.get("caption") or "")}
        for post in posts["data"]
    }


async def _instagram(client, token, user_id, seeds):
    params = {"user_id": user_id}
    headers = {"Authorization": f"Bearer {token}"}
    batches = await asyncio.gather(*(_instagram_seed(client, params, headers, seed) for seed in seeds))
    posts = {}
    for batch in batches:
        posts.update(batch)
    counts = Counter(tag for hashtags in posts.values() for tag in hashtags)
    ordered = sorted(counts, key=lambda tag: (-counts[tag], tag))
    return [tag for tag in ordered if counts[tag] >= 2 and tag not in seeds][:MAX_KEYWORDS]


async def _collect(settings: Settings):
    api_key = settings.youtube_data_api_key.get_secret_value()
    ig_token = settings.instagram_graph_access_token.get_secret_value()
    seeds = list(dict.fromkeys(
        seed for item in settings.instagram_trend_hashtags.split(",")
        if SEED.fullmatch(seed := item.strip().lstrip("#").casefold())
    ))[:5]

    async def collect_source(name, fetch, *args):
        try:
            async with asyncio.timeout(8):
                return await fetch(*args)
        except Exception as error:
            # Provider exceptions can carry request details. Log the type only.
            logger.warning("Social trend collection failed for %s (%s)", name, type(error).__name__)
            return None

    async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
        jobs = {}
        if api_key:
            jobs["youtube"] = collect_source("youtube", _youtube, client, api_key)
        if ig_token and settings.instagram_graph_user_id and seeds:
            jobs["instagram"] = collect_source(
                "instagram", _instagram, client, ig_token, settings.instagram_graph_user_id, seeds,
            )
        return dict(zip(jobs, await asyncio.gather(*jobs.values()), strict=True))


def draft_keywords(db: Session, *product_fields: str | None) -> dict[str, list[str]]:
    try:
        # Older preview databases may not have run the additive migration yet.
        with db.begin_nested():
            snapshots = db.scalars(select(SocialTrendSnapshot).where(
                SocialTrendSnapshot.collected_at >= utcnow() - SNAPSHOT_MAX_AGE,
            ).order_by(SocialTrendSnapshot.source)).all()
    except SQLAlchemyError:
        logger.warning("Social trend snapshots unavailable during draft generation")
        return {}

    selected = {}
    seen = set()
    remaining = 5
    for snapshot in snapshots:
        keywords = relevant_keywords(
            tuple(term for term in snapshot.keywords if term.casefold() not in seen), *product_fields,
        )[:remaining]
        if keywords:
            selected[snapshot.source] = keywords
            seen.update(term.casefold() for term in keywords)
            remaining -= len(keywords)
        if remaining == 0:
            break
    return selected


@router.get("/api/internal/social-trends/refresh")
def refresh(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str, Header()] = "",
):
    secret = settings.cron_secret.get_secret_value()
    if not secret or not compare_digest(authorization.encode(), f"Bearer {secret}".encode()):
        raise HTTPException(401, "Unauthorized")

    started_at = utcnow()
    collected = asyncio.run(_collect(settings))
    snapshots = db.scalars(select(SocialTrendSnapshot).order_by(SocialTrendSnapshot.source).with_for_update()).all()
    statuses = dict.fromkeys(collected, "no_row")
    for row in snapshots:
        keywords = collected.get(row.source)
        if keywords is not None and (row.collected_at is None or started_at >= row.collected_at):
            row.keywords = keywords
            row.collected_at = started_at
        if row.source in collected:
            statuses[row.source] = "ok" if keywords is not None else "failed"
        if row.collected_at and row.collected_at < started_at - SNAPSHOT_MAX_AGE:
            row.keywords = []
            row.collected_at = None
    db.commit()
    result = {"sources": statuses}
    if not statuses:
        logger.warning("Social trend refresh skipped because no source is configured")
        return JSONResponse(result, status_code=503)
    if "ok" not in statuses.values():
        logger.error("Social trend refresh failed for all configured sources")
        return JSONResponse(result, status_code=502)
    return result
