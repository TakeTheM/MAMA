"""US-04 인수 조건 (실패):
"승인됨이 아닌 상태에서 저장하면 거절하고 상태는 바뀌지 않는다."

게시 예약됨에서 다시 저장하는 경우는 test_campaigns.py test_approval_locks_content_and_schedule이 다룬다.
여기서는 기획중·검수 대기·집행중·취소 상태에서 유효한 schedule 요청을 보낸다.
"""
from datetime import timedelta

import pytest

from app.database import utcnow
from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql


@pytest.fixture(autouse=True)
def pass_review(monkeypatch):
    # test_campaigns.py의 pass_review와 같다. 검수 대기 상태를 만들 때 실제 LLM을 부르지 않는다.
    def complete(self, task, payload, output_type):
        assert task == "review"
        return output_type(findings=[])

    monkeypatch.setattr(LLMClient, "complete", complete)


def create(client):
    result = client.post(BASE, json=CAMPAIGN)
    assert result.status_code == 201
    return f"{BASE}/{result.json()['id']}"


def planning(client):
    return create(client)


def review_pending(client):
    path = create(client)
    assert client.post(path + "/request-review").status_code == 200
    return path


def running(client):
    path = review_pending(client)
    assert client.post(path + "/approve").status_code == 200
    assert client.post(path + "/schedule", json={"scheduled_at": (utcnow() + timedelta(days=2)).isoformat()}).status_code == 200
    assert client.post(path + "/publish").status_code == 200
    return path


def canceled(client):
    path = create(client)
    assert client.post(path + "/cancel").status_code == 200
    return path


@pytest.mark.parametrize("setup,status", [
    (planning, "기획중"),
    (review_pending, "검수 대기"),
    (running, "집행중"),
    (canceled, "취소"),
])
def test_us04_schedule_rejected_when_not_approved(client, setup, status):
    """US-04 (실패) 승인됨이 아닌 상태에서 저장하면 거절하고 상태는 바뀌지 않는다."""
    path = setup(client)
    before = client.get(path).json()
    assert before["status"] == status
    history_before = client.get(path + "/history").json()

    # 그 자체로는 유효한 요청(미래 시각, 양수 예산). 거절 이유는 상태뿐이다.
    body = {"scheduled_at": (utcnow() + timedelta(days=3)).isoformat(), "budget_amount": 200000, "budget_days": 10}
    result = client.post(path + "/schedule", json=body)

    # 인수 조건은 "거절"만 정한다. 409는 구현 backend/app/campaign_service.py:144-145
    # (allowed_actions에 없는 작업 → 409)와 test_campaigns.py:185(게시 예약됨 재저장 409)에서 확인한 값이다.
    assert result.status_code == 409

    after = client.get(path).json()
    assert after["status"] == status
    assert after["scheduled_at"] == before["scheduled_at"]
    assert client.get(path + "/history").json() == history_before
