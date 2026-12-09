"""US-07 인수 조건 (정상) 한 줄을 옮긴 테스트.

"(정상) 집행중 캠페인에서 '종료'를 누르면 상태가 종료로 바뀌고 종료 시각이 기록된다."

종료 상태 전환 자체는 test_campaigns.py::test_full_normal_flow 에 있으므로,
여기서는 종료 시각(CampaignOut.ended_at, app/schemas.py:258)이 응답·재조회·이력에 기록되는지를 본다.
"""
from datetime import UTC, timedelta

import pytest

from app import campaign_service
from app.database import utcnow
from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql


@pytest.fixture(autouse=True)
def pass_review(monkeypatch):
    # test_campaigns.py 의 pass_review 를 복사했다(그 모듈의 autouse 픽스처를 끌어오지 않기 위해).
    def complete(self, task, payload, output_type):
        assert task == "review"
        return output_type(findings=[])

    monkeypatch.setattr(LLMClient, "complete", complete)


def iso_z(value):
    # 응답 시각 표기는 UTC 'Z' 형식이다(test_campaigns.py:65, :123 과 같은 비교 방식).
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def running(client, published_at):
    """집행중 캠페인을 만들고 경로를 돌려준다. 게시 시각은 명시해 고정한다."""
    created = client.post(BASE, json=CAMPAIGN)
    assert created.status_code == 201
    path = f"{BASE}/{created.json()['id']}"
    assert client.post(path + "/request-review").status_code == 200
    assert client.post(path + "/approve").status_code == 200
    assert client.post(path + "/schedule", json={"scheduled_at": (utcnow() + timedelta(days=2)).isoformat()}).status_code == 200
    posted = client.post(path + "/publish", json={"published_at": published_at.isoformat()})
    assert posted.status_code == 200
    assert posted.json()["status"] == "집행중"
    return path


def assert_ended_at(client, path, ended, expected):
    """US-07: 상태가 종료로 바뀌고 종료 시각이 응답·재조회·이력에 기록된다."""
    assert ended.status_code == 200
    assert ended.json()["status"] == "종료"
    assert ended.json()["ended_at"] == iso_z(expected)
    fetched = client.get(path).json()
    assert fetched["status"] == "종료"
    assert fetched["ended_at"] == iso_z(expected)
    last = client.get(path + "/history").json()[-1]
    assert (last["previous_status"], last["next_status"]) == ("집행중", "종료")
    # 이력 스냅숏의 ended_at 키: app/campaign_service.py:53
    assert last["snapshot"]["ended_at"] == iso_z(expected)


def test_us07_end_without_body_records_server_time(client, monkeypatch):
    # US-07 (정상): 본문 없이 '종료'를 누르면 서버 현재 시각이 종료 시각으로 기록된다(campaign_service.py:164).
    now = utcnow()
    path = running(client, now - timedelta(hours=1))
    monkeypatch.setattr(campaign_service, "utcnow", lambda: now)
    ended = client.post(path + "/end")
    assert_ended_at(client, path, ended, now)


def test_us07_end_with_ended_at_records_given_time(client):
    # US-07 (정상): 사용자가 실제 종료 시각을 보내면 그 값이 기록된다.
    published_at = utcnow() - timedelta(hours=2)
    path = running(client, published_at)
    ended_at = published_at + timedelta(hours=1)
    ended = client.post(path + "/end", json={"ended_at": ended_at.isoformat()})
    assert_ended_at(client, path, ended, ended_at)


def test_us07_end_at_publish_time_boundary_is_allowed(client):
    # US-07 경곗값: 종료 시각 == 게시 시각은 허용된다(campaign_service.py:165 는 ended_at < published_at 만 거절).
    published_at = utcnow() - timedelta(hours=2)
    path = running(client, published_at)
    ended = client.post(path + "/end", json={"ended_at": published_at.isoformat()})
    assert_ended_at(client, path, ended, published_at)
