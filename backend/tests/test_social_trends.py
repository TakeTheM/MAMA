import asyncio
from datetime import timedelta

import httpx
import pytest
from sqlalchemy.orm import Session

from app import social_trends
from app.config import Settings
from app.database import utcnow
from app.models import SocialTrendSnapshot
from test_drafts import BASE, PRODUCT, fake_llm


def test_collect_sources_independently(monkeypatch):
    def respond(request):
        if request.url.host == "www.googleapis.com":
            assert request.url.params["regionCode"] == "KR"
            assert request.headers["X-Goog-Api-Key"] == "test-youtube-key"
            assert "key" not in request.url.params
            return httpx.Response(200, json={"items": [
                {"snippet": {"tags": ["빵", "커피", "커피"]}},
                {"snippet": {"tags": ["빵", "음식"]}},
            ]})
        assert request.headers["Authorization"] == "Bearer test-meta-token"
        assert request.url.params["user_id"] == "123"
        if request.url.path.endswith("/ig_hashtag_search"):
            assert request.url.params["q"] == "빵"
            return httpx.Response(200, json={"data": [{"id": "456"}]})
        assert request.url.path.endswith("/456/recent_media")
        return httpx.Response(403)

    client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    monkeypatch.setattr(social_trends.httpx, "AsyncClient", lambda **kwargs: client)
    settings = Settings(
        _env_file=None, youtube_data_api_key="test-youtube-key",
        instagram_graph_access_token="test-meta-token",
        instagram_graph_user_id="123", instagram_trend_hashtags="#빵,빵",
    )
    assert asyncio.run(social_trends._collect(settings)) == {
        "instagram": None, "youtube": ["빵", "커피", "음식"],
    }


@pytest.mark.parametrize("match", [{"id": "456"}, {"data": [{"id": "456"}]}])
def test_instagram_counts_distinct_posts_and_excludes_seed_hashtags(monkeypatch, match):
    async def fetch(client, url, *, params, headers):
        if url.endswith("/ig_hashtag_search"):
            return match
        return {"data": [
            {"id": "1", "caption": "광고 설명 #식품 #식품 #동네가게"},
            {"id": "2", "caption": "#식품 #빵집"},
        ]}

    monkeypatch.setattr(social_trends, "_read_json", fetch)
    assert asyncio.run(social_trends._instagram(None, "token", "123", ["빵", "동네가게"])) == ["식품"]


@pytest.mark.mysql
def test_cron_saves_fresh_source_without_erasing_previous_on_failure(api, mysql_engine, monkeypatch):
    new_client, settings = api
    settings.cron_secret = Settings(_env_file=None, cron_secret="test-secret").cron_secret
    with Session(mysql_engine) as db:
        db.get(SocialTrendSnapshot, "instagram").collected_at = utcnow() - timedelta(hours=1)
        db.get(SocialTrendSnapshot, "instagram").keywords = ["식품"]
        db.commit()

    async def collect(_settings):
        return {"youtube": ["빵", "유명인 빵"], "instagram": None}

    monkeypatch.setattr(social_trends, "_collect", collect)
    path = "/api/internal/social-trends/refresh"
    client = new_client(None)
    assert client.get(path).status_code == 401
    response = client.get(path, headers={"Authorization": "Bearer test-secret"})
    assert response.json() == {"sources": {"youtube": "ok", "instagram": "failed"}}
    with Session(mysql_engine) as db:
        assert social_trends.draft_keywords(db, "한국 빵", "식품") == {
            "instagram": ["식품"], "youtube": ["빵"],
        }


@pytest.mark.mysql
def test_draft_uses_only_fresh_relevant_social_keywords(client, mysql_engine, fake_llm):
    now = utcnow()
    with Session(mysql_engine) as db:
        youtube = db.get(SocialTrendSnapshot, "youtube")
        youtube.keywords = ["빵", "유명인 빵"]
        youtube.collected_at = now
        instagram = db.get(SocialTrendSnapshot, "instagram")
        instagram.keywords = ["식품"]
        instagram.collected_at = now - timedelta(hours=48)
        db.commit()

    created = client.post(BASE, json=PRODUCT)
    path = f"{BASE}/{created.json()['id']}"
    assert client.post(path + "/generate-draft").status_code == 200
    assert fake_llm.calls[-1][1]["social_trend_keywords"] == {"youtube": ["빵"]}
    snapshot = client.get(path + "/history").json()[-1]["snapshot"]
    assert snapshot["social_trend_keyword_counts"] == {"youtube": 1}
    assert "social_trend_keywords" not in snapshot



@pytest.mark.mysql
@pytest.mark.parametrize("sources, expected_code, expected_sources", [
    ({}, 503, {}),
    ({"youtube": None}, 502, {"youtube": "failed"}),
    ({"future_source": ["빵"]}, 502, {"future_source": "no_row"}),
])
def test_cron_reports_failed_refresh_as_non_success(api, monkeypatch, sources, expected_code, expected_sources):
    new_client, settings = api
    settings.cron_secret = Settings(_env_file=None, cron_secret="test-secret").cron_secret

    async def collect(_settings):
        return sources

    monkeypatch.setattr(social_trends, "_collect", collect)
    result = new_client(None).get(
        "/api/internal/social-trends/refresh", headers={"Authorization": "Bearer test-secret"},
    )
    assert result.status_code == expected_code
    assert result.json() == {"sources": expected_sources}
