"""US-04 인수 조건 (범위):
"게시 예약됨이 되어도 서비스는 외부 플랫폼에 게시하거나 광고비를 집행하지 않는다. 외부 플랫폼 API를 부르지 않는다 (R6, H1)."

schedule 요청이 처리되는 동안 앱 코드에서 바깥으로 나가는 HTTP 호출이 한 번도 없음을 확인한다.

막는 범위와 근거:
- httpx.Client.send / httpx.AsyncClient.send 는 막지 않는다. fastapi.testclient.TestClient 가 httpx.Client 를
  상속하고(starlette/testclient.py: class TestClient(httpx.Client)) 요청을 send 로 보내므로, 막으면 테스트 요청 자체가 깨진다.
  대신 실제 네트워크로 나가는 httpx 전송 계층 HTTPTransport.handle_request / AsyncHTTPTransport.handle_async_request 를 막는다.
  TestClient 는 자기 _TestClientTransport(httpx.BaseTransport 하위, HTTPTransport 아님)를 쓰므로 영향이 없다.
  앱의 바깥 호출 경로인 app/llm.py(httpx.Client), app/trends.py·app/social_trends.py(httpx.AsyncClient)는
  transport 를 따로 주지 않으면 이 전송 계층을 지난다.
- urllib.request.urlopen 과 http.client.HTTPConnection.connect 를 막는다. PyJWT 의 PyJWKClient(app/auth.py)는
  `urllib.request.urlopen` 을 모듈 속성으로 불러 JWKS 를 받는다(jwt/jwks_client.py).
- requests 와 urllib3 는 설치돼 있어 HTTPAdapter.send / HTTPConnectionPool.urlopen 을 막는다(앱 코드는 현재 쓰지 않음).
- socket.socket.connect 는 막지 않는다. DB 드라이버(PyMySQL 등)가 같은 소켓 경로로 테스트 DB 에 접속하므로,
  막으면 외부 플랫폼 호출이 아닌 DB 접근까지 실패한다. 따라서 이 테스트는 HTTP 라이브러리를 거치지 않는
  저수준 소켓 통신은 잡지 못한다.
- 설치된 httpx2 는 앱 코드가 import 하지 않아(app/*.py 확인) 막지 않는다.

막힌 함수가 불리면 기록하고 예외를 던진다. 앱 코드가 예외를 삼켜도 기록으로 실패를 잡는다.
"""
import http.client
import urllib.request
from datetime import timedelta

import httpx
import pytest
import requests
import urllib3

from app.database import utcnow
from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql


@pytest.fixture(autouse=True)
def pass_review(monkeypatch):
    # test_campaigns.py의 pass_review와 같다. 승인됨 상태를 만들 때 실제 LLM을 부르지 않는다.
    def complete(self, task, payload, output_type):
        assert task == "review"
        return output_type(findings=[])

    monkeypatch.setattr(LLMClient, "complete", complete)


def approved(client):
    result = client.post(BASE, json=CAMPAIGN)
    assert result.status_code == 201
    path = f"{BASE}/{result.json()['id']}"
    assert client.post(path + "/request-review").status_code == 200
    assert client.post(path + "/approve").status_code == 200
    assert client.get(path).json()["status"] == "승인됨"
    return path


def block_outbound_http(scoped, calls):
    """바깥으로 나가는 HTTP 경로를 막는다. 범위 근거는 모듈 docstring 참고."""

    def blocked(name):
        def fail(*args, **kwargs):
            calls.append(name)
            raise AssertionError(f"US-04: schedule 중 외부 호출 시도 ({name})")

        async def fail_async(*args, **kwargs):
            fail(*args, **kwargs)

        return fail, fail_async

    targets = [
        (httpx.HTTPTransport, "handle_request", False),
        (httpx.AsyncHTTPTransport, "handle_async_request", True),
        (urllib.request, "urlopen", False),
        (http.client.HTTPConnection, "connect", False),
        (requests.adapters.HTTPAdapter, "send", False),
        (urllib3.connectionpool.HTTPConnectionPool, "urlopen", False),
    ]
    for owner, attr, is_async in targets:
        fail, fail_async = blocked(f"{getattr(owner, '__name__', owner)}.{attr}")
        scoped.setattr(owner, attr, fail_async if is_async else fail)


def test_us04_schedule_makes_no_external_call(client, monkeypatch):
    """US-04 (범위) 게시 예약됨이 되어도 외부 플랫폼 API를 부르지 않는다 (R6, H1)."""
    path = approved(client)
    calls = []
    # 24시간 알림과 섞이지 않도록 이틀 뒤로 정한다. 예산은 US-01 기본값을 쓴다.
    body = {"scheduled_at": (utcnow() + timedelta(days=2)).isoformat()}

    with monkeypatch.context() as scoped:
        block_outbound_http(scoped, calls)
        result = client.post(path + "/schedule", json=body)
        during_schedule = list(calls)

        # 막기가 실제로 동작하는지 확인한다. 기록이 남지 않으면 위 결과도 믿을 수 없다.
        with pytest.raises(AssertionError):
            with httpx.Client(trust_env=False) as probe:
                probe.get("http://example.invalid/")
        assert calls[len(during_schedule):] == ["HTTPTransport.handle_request"]

    assert during_schedule == []
    assert result.status_code == 200
    assert result.json()["status"] == "게시 예약됨"
    assert client.get(path).json()["status"] == "게시 예약됨"
