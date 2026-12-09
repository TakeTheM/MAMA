"""US-03 인수 조건(거절):
"검수 실패·처리 중이거나 수정 요청 상태인 경우 승인을 거절한다. 먼저 현재 문구의 검수를 완료해야 한다."

검수 실패·처리 중 승인 거절은 test_workflow.py(56·148·192줄)에 이미 있다.
이 파일은 빠진 부분인 '수정 요청' 상태의 승인 거절과, 그 뒤 현재 문구 검수 완료 후 승인을 다룬다.
"""
from datetime import timedelta

import pytest

from app.database import utcnow
from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql

REJECTION_REASON = "플랫폼에서 표현 수정을 요청했습니다"


@pytest.fixture
def provider(monkeypatch):
    calls = []

    def complete(self, task, payload, output_type):
        calls.append((task, payload))
        assert task == "review"
        return output_type(findings=[])

    monkeypatch.setattr(LLMClient, "complete", complete)
    return calls


def revision_requested(client):
    """게시 예약됨 → 플랫폼 반려 → 수정 요청까지 만든 캠페인 경로를 돌려준다."""
    response = client.post(BASE, json=CAMPAIGN)
    assert response.status_code == 201
    path = f"{BASE}/{response.json()['id']}"
    assert client.post(path + "/request-review").status_code == 200
    assert client.post(path + "/approve").status_code == 200
    scheduled_at = (utcnow() + timedelta(days=2)).isoformat()
    assert client.post(path + "/schedule", json={"scheduled_at": scheduled_at}).status_code == 200
    assert client.post(path + "/reject", json={"reason": REJECTION_REASON}).status_code == 200
    revision = client.post(path + "/request-revision")
    assert revision.status_code == 200
    assert revision.json()["status"] == "수정 요청"
    return path


def test_us03_revision_requested_rejects_approve(client, provider):
    """US-03 (거절): 수정 요청 상태에서는 승인을 거절하고 상태·이력을 바꾸지 않는다."""
    path = revision_requested(client)
    before = client.get(path).json()
    history_before = client.get(path + "/history").json()
    # 화면은 allowed_actions로 버튼을 그리므로 서버가 승인을 허용 동작으로 내주지 않아야 한다.
    assert "approve" not in before["allowed_actions"]

    response = client.post(path + "/approve")
    # 상태 코드는 인수 조건에 없다. 기존 구현(campaign_service.py:144-145)과
    # 기존 테스트(test_workflow.py:56·148)의 허용되지 않은 동작 = 409를 따른다.
    assert response.status_code == 409

    after = client.get(path).json()
    assert after["status"] == "수정 요청"
    assert after["revision"] == before["revision"]
    assert client.get(path + "/history").json() == history_before


def test_us03_revision_requested_approve_after_current_review(client, provider):
    """US-03 (거절 뒤 정상): 수정 요청 상태에서 현재 문구의 검수를 완료하면 승인할 수 있다."""
    path = revision_requested(client)
    assert client.post(path + "/approve").status_code == 409

    reviewed = client.post(path + "/request-review")
    assert reviewed.status_code == 200
    reviewed = reviewed.json()
    assert reviewed["status"] == "검수 대기"
    assert reviewed["review"]["status"] == "passed"
    assert "approve" in reviewed["allowed_actions"]
    assert provider[-1] == ("review", {"texts": {"legacy": CAMPAIGN["content"]}, "product_category": None})

    approved = client.post(path + "/approve")
    assert approved.status_code == 200
    assert approved.json()["status"] == "승인됨"
    assert approved.json()["content"] == CAMPAIGN["content"]
    assert [row["next_status"] for row in client.get(path + "/history").json()] == [
        "기획중", "검수 대기", "승인됨", "게시 예약됨", "플랫폼 반려", "수정 요청", "검수 대기", "승인됨",
    ]
