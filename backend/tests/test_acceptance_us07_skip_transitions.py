"""US-07 인수 조건 (실패) 한 줄을 옮긴 테스트.

"(실패) 순서를 건너뛰는 요청(게시 예약됨에서 바로 종료, 승인됨에서 게시함 등)은 거절하고 상태는 바뀌지 않는다."

이미 test_campaigns.py::test_reject_blank_reason_and_skip_transitions 가
게시 예약됨 → end, 기획중 → publish 를 다룬다. 여기서는 빠진 조합만 다룬다.

거절 상태 코드 409: 인수 조건은 "거절"만 말한다. 근거는
backend/app/campaign_service.py:144-145 (allowed_actions 밖의 동작은 HTTPException(409))와
backend/tests/test_campaigns.py:159-160, 164 (기존 건너뛰기 테스트가 409를 기대).
"""
from datetime import timedelta

import pytest

from app.database import utcnow
from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql

# reject 본문은 RejectInput 검증(빈 사유 422)을 통과하는 값으로 보내, 상태 검사에서 거절되는지 본다.
REJECT_BODY = {"reason": "플랫폼에서 표현 수정을 요청했습니다"}


@pytest.fixture(autouse=True)
def pass_review(monkeypatch):
    # test_campaigns.py 의 pass_review 와 같은 방식(복사본). 검수는 위험 표현 없이 완료된다.
    def complete(self, task, payload, output_type):
        assert task == "review"
        return output_type(findings=[])

    monkeypatch.setattr(LLMClient, "complete", complete)


def create(client):
    result = client.post(BASE, json=CAMPAIGN)
    assert result.status_code == 201
    return result.json()["id"]


def approved(client):
    campaign_id = create(client)
    assert client.post(f"{BASE}/{campaign_id}/request-review").status_code == 200
    assert client.post(f"{BASE}/{campaign_id}/approve").status_code == 200
    return campaign_id


def scheduled(client):
    campaign_id = approved(client)
    result = client.post(f"{BASE}/{campaign_id}/schedule", json={"scheduled_at": (utcnow() + timedelta(days=2)).isoformat()})
    assert result.status_code == 200
    return campaign_id


def running(client):
    campaign_id = scheduled(client)
    assert client.post(f"{BASE}/{campaign_id}/publish").status_code == 200
    return campaign_id


def rejected(client):
    campaign_id = scheduled(client)
    assert client.post(f"{BASE}/{campaign_id}/reject", json=REJECT_BODY).status_code == 200
    return campaign_id


SETUPS = {"승인됨": approved, "집행중": running, "플랫폼 반려": rejected}


@pytest.mark.parametrize("status,action", [
    ("승인됨", "publish"),   # 승인됨에서 게시함 (게시 예약됨 건너뜀)
    ("승인됨", "end"),       # 승인됨에서 바로 종료
    ("승인됨", "reject"),    # 승인됨에서 플랫폼 반려 (게시 예약됨 건너뜀)
    ("집행중", "publish"),   # 집행중에서 다시 게시함
    ("집행중", "reject"),    # 집행중에서 플랫폼 반려 (반려는 게시 예약됨에서만)
    ("플랫폼 반려", "publish"),  # 플랫폼 반려에서 게시함 (수정 요청·재검수·승인·예약 건너뜀)
])
def test_us07_skip_transition_is_rejected_and_state_unchanged(client, status, action):
    """US-07 (실패) 순서를 건너뛰는 요청은 거절하고 상태는 바뀌지 않는다."""
    campaign_id = SETUPS[status](client)
    path = f"{BASE}/{campaign_id}"
    assert client.get(path).json()["status"] == status
    history_before = len(client.get(path + "/history").json())

    body = REJECT_BODY if action == "reject" else None
    result = client.post(f"{path}/{action}", **({"json": body} if body else {}))

    assert result.status_code == 409
    assert client.get(path).json()["status"] == status
    assert len(client.get(path + "/history").json()) == history_before
