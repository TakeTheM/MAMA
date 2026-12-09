"""US-05 인수 조건: (실패) 종료가 아닌 상태에서 성과를 입력하면 거절한다.

성과 평가 완료 뒤 재입력 409는 test_workflow.py::test_full_workflow_and_feedback 에 이미 있어 여기서 다루지 않는다.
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
    """LLM 호출을 기록한다. 상태를 만드는 동안 검수(review) 호출만 통과시킨다."""
    calls = []

    def complete(self, task, payload, output_type):
        calls.append(task)
        if task == "review":
            return output_type(findings=[])
        return output_type(summary="빵 광고 성과 요약", suggestion="다음에는 사진을 바꿔 보세요")

    monkeypatch.setattr(LLMClient, "complete", complete)
    return calls


def create(client):
    response = client.post(BASE, json=CAMPAIGN)
    assert response.status_code == 201
    return f"{BASE}/{response.json()['id']}"


def move_to(client, path, status):
    """캠페인을 status까지 진행한다 (기획중 → 승인됨 → 게시 예약됨 → 집행중)."""
    if status == "기획중":
        return
    assert client.post(path + "/request-review").status_code == 200
    assert client.post(path + "/approve").status_code == 200
    if status == "승인됨":
        return
    scheduled_at = (utcnow() + timedelta(days=2)).isoformat()
    assert client.post(path + "/schedule", json={"scheduled_at": scheduled_at}).status_code == 200
    if status == "게시 예약됨":
        return
    assert client.post(path + "/publish").status_code == 200
    assert status == "집행중"


@pytest.mark.parametrize("status", ["기획중", "승인됨", "게시 예약됨", "집행중"])
def test_us05_performance_input_rejected_when_not_ended(client, provider, status):
    """US-05 (실패) 종료가 아닌 상태에서 성과를 입력하면 거절한다."""
    path = create(client)
    move_to(client, path, status)
    assert client.get(path).json()["status"] == status
    calls_before = len(provider)

    response = client.put(path + "/performance", json=METRICS)

    # 인수 조건은 "거절"만 정한다. 상태 코드 409는 구현 backend/app/performance.py:37-38
    # (status != ENDED 이면 HTTPException(409))과 test_workflow.py:64의 재입력 409를 근거로 쓴다.
    assert response.status_code == 409
    # 거절 시 LLM을 부르지 않는다 (상태 검사가 LLM 호출보다 먼저).
    assert len(provider) == calls_before
    # 상태는 그대로다.
    assert client.get(path).json()["status"] == status
