"""US-02 인수 조건 (실패):
"승인됨·취소 등 검수가 허용되지 않는 상태에서는 요청을 거절한다. 수정 요청·검수 대기에서의 재검수는 US-03을 따른다.
기존 문자열 전용 캠페인은 기획중에서 `content`로 검수를 요청할 수 있는 호환 경로가 있다."

게시 예약됨 → 취소 뒤 request-review 409는 test_workflow.py test_scheduled_cancel_is_terminal_and_records_prior_state가 다룬다.
여기서는 승인됨·게시 예약됨·집행중·종료·플랫폼 반려·성과 평가 완료·(기획중에서 바로) 취소에서 거절되는지와,
문자열 전용 캠페인이 기획중에서 content로 검수를 요청하는 호환 경로(정상 경계)를 확인한다.
수정 요청·검수 대기에서의 재검수는 US-03 범위라 다루지 않는다.
"""
from datetime import timedelta

import pytest

from app.database import utcnow
from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql

METRICS = {"impressions": 100, "clicks": 10, "conversions": 2, "ad_spend": 1000, "revenue": 3000}


@pytest.fixture
def provider(monkeypatch):
    # test_workflow.py의 provider와 같은 방식. 호출을 기록해 거절 시 검수 LLM이 불리지 않았는지 본다.
    calls = []

    def complete(self, task, payload, output_type):
        calls.append((task, payload))
        if task == "review":
            return output_type(findings=[])
        return output_type(summary="빵 광고 성과 요약", suggestion="다음에는 사진을 바꿔 보세요")

    monkeypatch.setattr(LLMClient, "complete", complete)
    return calls


def create(client):
    # CAMPAIGN은 채널 없이 content만 있는 문자열 전용 캠페인이다(test_campaigns.py:18).
    result = client.post(BASE, json=CAMPAIGN)
    assert result.status_code == 201
    return f"{BASE}/{result.json()['id']}"


def approved(client):
    path = create(client)
    assert client.post(path + "/request-review").status_code == 200
    assert client.post(path + "/approve").status_code == 200
    return path


def scheduled(client):
    path = approved(client)
    assert client.post(path + "/schedule", json={"scheduled_at": (utcnow() + timedelta(days=2)).isoformat()}).status_code == 200
    return path


def running(client):
    path = scheduled(client)
    assert client.post(path + "/publish").status_code == 200
    return path


def ended(client):
    path = running(client)
    assert client.post(path + "/end").status_code == 200
    return path


def rejected(client):
    path = scheduled(client)
    assert client.post(path + "/reject", json={"reason": "플랫폼에서 표현 수정을 요청했습니다"}).status_code == 200
    return path


def evaluated(client):
    path = ended(client)
    assert client.put(path + "/performance", json=METRICS).status_code == 200
    assert client.post(path + "/performance/complete").status_code == 200
    return path


def canceled(client):
    path = create(client)
    assert client.post(path + "/cancel").status_code == 200
    return path


@pytest.mark.parametrize("body", [None, {"content": "바꾼 광고 문구"}])
@pytest.mark.parametrize("setup,status", [
    (approved, "승인됨"),
    (scheduled, "게시 예약됨"),
    (running, "집행중"),
    (ended, "종료"),
    (rejected, "플랫폼 반려"),
    (evaluated, "성과 평가 완료"),
    (canceled, "취소"),
])
def test_us02_request_review_rejected_when_not_allowed(client, provider, setup, status, body):
    """US-02 (실패) 승인됨·취소 등 검수가 허용되지 않는 상태에서는 요청을 거절한다."""
    path = setup(client)
    before = client.get(path).json()
    assert before["status"] == status
    assert "request-review" not in before["allowed_actions"]
    history_before = client.get(path + "/history").json()
    calls_before = len(provider)

    result = client.post(path + "/request-review", **({"json": body} if body is not None else {}))

    # 인수 조건은 "거절"만 정한다. 409는 구현 backend/app/reviews.py:42-43
    # (allowed_actions에 request-review가 없으면 409)과 test_workflow.py:215(취소 뒤 request-review 409)에서 확인한 값이다.
    assert result.status_code == 409

    # 거절이면 상태·문구·검수 결과·이력이 그대로이고 검수 LLM을 부르지 않는다.
    assert client.get(path).json() == before
    assert client.get(path + "/history").json() == history_before
    assert len(provider) == calls_before


def test_us02_legacy_content_campaign_can_request_review_from_planning(client, provider):
    """US-02 (정상 경계) 기존 문자열 전용 캠페인은 기획중에서 `content`로 검수를 요청할 수 있다."""
    path = create(client)
    before = client.get(path).json()
    assert before["status"] == "기획중"
    assert before["channels"] == []
    assert "request-review" in before["allowed_actions"]
    history_before = client.get(path + "/history").json()

    new_content = "오늘 새로 구운 빵 #광고"
    result = client.post(path + "/request-review", json={"content": new_content})

    assert result.status_code == 200
    campaign = result.json()
    assert campaign["status"] == "검수 대기"
    assert campaign["content"] == new_content
    assert client.get(path).json()["content"] == new_content

    # 검수는 보낸 content로 시작된다. "legacy" 키는 backend/app/reviews.py:66에서 확인한 값이다.
    reviews = [payload for task, payload in provider if task == "review"]
    assert len(reviews) == 1
    assert reviews[0]["texts"] == {"legacy": new_content}

    # 상태 기록이 1줄 늘고 기획중 → 검수 대기다.
    history = client.get(path + "/history").json()
    assert len(history) == len(history_before) + 1
    assert (history[-1]["previous_status"], history[-1]["next_status"]) == ("기획중", "검수 대기")
