"""US-07 인수 조건 (범위):
"서비스는 외부 플랫폼 API를 부르지 않는다. 게시·종료·반려는 모두 사장님이 누른 기록으로만 바뀐다 (H1)."
"""
import http.client
import urllib.request
from datetime import timedelta

import httpx
import pytest

from app import campaign_service
from app.database import utcnow
from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql


@pytest.fixture(autouse=True)
def pass_review(monkeypatch):
    # 준비 단계(request-review)에서만 쓰는 검수 응답. test_campaigns.py의 같은 픽스처를 복사했다.
    def complete(self, task, payload, output_type):
        assert task == "review"
        return output_type(findings=[])

    monkeypatch.setattr(LLMClient, "complete", complete)


def scheduled(client):
    created = client.post(BASE, json=CAMPAIGN)
    assert created.status_code == 201
    path = f"{BASE}/{created.json()['id']}"
    assert client.post(path + "/request-review").status_code == 200
    assert client.post(path + "/approve").status_code == 200
    scheduled_at = utcnow() + timedelta(days=2)
    result = client.post(path + "/schedule", json={"scheduled_at": scheduled_at.isoformat()})
    assert result.status_code == 200
    return path, scheduled_at


def block_outbound(monkeypatch):
    """앱 코드의 바깥 HTTP 경로를 막고 시도를 기록한다.

    범위 근거(구현 확인):
    - app/llm.py:54, app/trends.py, app/social_trends.py는 httpx.Client를 기본 transport로 쓴다
      → 실제 네트워크는 httpx.HTTPTransport.handle_request를 지난다. 그래서 transport 계층만 막는다.
      TestClient는 starlette의 _TestClientTransport(별도 BaseTransport)를 쓰므로 영향을 받지 않는다.
    - app/auth.py:88의 PyJWKClient는 urllib.request.urlopen을 쓴다(테스트에서는 conftest의 fake_verifier라 원래 호출 안 함).
      그 밖의 표준 라이브러리 HTTP는 http.client.HTTPConnection.connect로 막는다(HTTPSConnection도 super().connect를 부른다).
    - DB 드라이버(psycopg/pymysql)는 http.client·httpx가 아닌 자체 소켓을 쓰므로 socket은 막지 않는다.
    - LLM 호출도 바깥 HTTP이므로 LLMClient.complete도 기록 후 실패시킨다.
    """
    calls = []

    def blocked(name):
        def fail(*args, **kwargs):
            calls.append(name)
            raise AssertionError(f"US-07: 외부 호출 시도 {name}")
        return fail

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked("httpx"))
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", blocked("httpx-async"))
    monkeypatch.setattr(urllib.request, "urlopen", blocked("urllib"))
    monkeypatch.setattr(http.client.HTTPConnection, "connect", blocked("http.client"))
    monkeypatch.setattr(LLMClient, "complete", blocked("llm"))
    return calls


def test_us07_manual_records_make_no_external_http_call(client, monkeypatch):
    """US-07 (범위): publish·end·reject·request-revision 동안 서비스가 바깥 HTTP(외부 플랫폼 API 등)를 부르지 않는다."""
    published, _ = scheduled(client)
    rejected, _ = scheduled(client)
    calls = block_outbound(monkeypatch)

    assert client.post(published + "/publish").json()["status"] == "집행중"
    assert client.post(published + "/end").json()["status"] == "종료"
    assert client.post(rejected + "/reject", json={"reason": "플랫폼에서 반려되었습니다"}).json()["status"] == "플랫폼 반려"
    assert client.post(rejected + "/request-revision").json()["status"] == "수정 요청"
    assert calls == []


def test_us07_status_changes_only_by_user_request_not_by_time(client, monkeypatch):
    """US-07 (범위): 예약 시각이 지나도 조회만으로 집행중이 되지 않고, 집행 기간이 지나도 자동 종료되지 않는다.
    상태는 사용자가 publish·end를 요청했을 때만 바뀐다."""
    path, scheduled_at = scheduled(client)

    # 게시 예약 시각이 하루 지난 시점으로 서버 시각을 앞당긴다.
    after_schedule = scheduled_at + timedelta(days=1)
    monkeypatch.setattr(campaign_service, "utcnow", lambda: after_schedule)
    assert client.get(path).json()["status"] == "게시 예약됨"
    assert [item["status"] for item in client.get(BASE).json()["items"]] == ["게시 예약됨"]
    assert len(client.get(path + "/history").json()) == 4  # 기획중·검수 대기·승인됨·게시 예약됨

    posted = client.post(path + "/publish")
    assert posted.status_code == 200 and posted.json()["status"] == "집행중"

    # 집행 기간(budget_days)이 지난 시점으로 다시 앞당긴다.
    after_period = after_schedule + timedelta(days=CAMPAIGN["initial_budget_days"] + 1)
    monkeypatch.setattr(campaign_service, "utcnow", lambda: after_period)
    assert client.get(path).json()["status"] == "집행중"
    assert client.get(path).json()["ended_at"] is None
    assert [item["status"] for item in client.get(BASE).json()["items"]] == ["집행중"]
    assert len(client.get(path + "/history").json()) == 5

    ended = client.post(path + "/end")
    assert ended.status_code == 200 and ended.json()["status"] == "종료"
    history = client.get(path + "/history").json()
    assert [row["next_status"] for row in history] == ["기획중", "검수 대기", "승인됨", "게시 예약됨", "집행중", "종료"]
