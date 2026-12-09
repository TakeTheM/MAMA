"""US-06 인수 조건 (거절):
집행중·종료·성과 평가 완료 캠페인의 취소 요청은 거절하고 상태는 바뀌지 않는다.
"이미 올린 광고는 플랫폼에서 직접 중지해 주세요"를 보여 준다.
"""
from datetime import timedelta

import pytest

from app.database import utcnow
from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql

CANCEL_REJECTED = "이미 올린 광고는 플랫폼에서 직접 중지해 주세요"
# 성과 입력값. test_workflow.py의 METRICS와 같은 값.
METRICS = {"impressions": 100, "clicks": 10, "conversions": 2, "ad_spend": 1000, "revenue": 3000}


@pytest.fixture
def provider(monkeypatch):
    """실제 LLM 대신 고정 결과를 돌려준다(test_workflow.py의 provider 픽스처를 복사)."""

    def complete(self, task, payload, output_type):
        if task == "draft":
            return output_type(drafts={"instagram": {"caption": "갓 구운 빵", "hashtags": ["#빵"]}})
        if task == "review":
            return output_type(findings=[])
        return output_type(summary="빵 광고 성과 요약", suggestion="다음에는 사진을 바꿔 보세요")

    monkeypatch.setattr(LLMClient, "complete", complete)


def create(client, data=CAMPAIGN):
    response = client.post(BASE, json=data)
    assert response.status_code == 201
    return f"{BASE}/{response.json()['id']}"


def to_running(client):
    """기획중 → 검수 대기 → 승인됨 → 게시 예약됨 → 집행중 (test_workflow.py의 end 헬퍼 앞부분과 같은 순서)."""
    path = create(client)
    assert client.post(path + "/request-review").status_code == 200
    assert client.post(path + "/approve").status_code == 200
    scheduled_at = (utcnow() + timedelta(days=2)).isoformat()
    assert client.post(path + "/schedule", json={"scheduled_at": scheduled_at}).status_code == 200
    assert client.post(path + "/publish").status_code == 200
    return path


def to_ended(client):
    path = to_running(client)
    assert client.post(path + "/end").status_code == 200
    return path


def to_evaluated(client):
    path = to_ended(client)
    assert client.put(path + "/performance", json=METRICS).status_code == 200
    assert client.post(path + "/performance/complete").status_code == 200
    return path


@pytest.mark.parametrize(
    ("prepare", "status"),
    [(to_running, "집행중"), (to_ended, "종료"), (to_evaluated, "성과 평가 완료")],
    ids=["running", "ended", "evaluated"],
)
def test_us06_cancel_after_publish_is_rejected_with_message(client, provider, prepare, status):
    """US-06 (거절): 집행중·종료·성과 평가 완료 캠페인의 취소 요청은 거절되고 상태·이력이 바뀌지 않으며 안내 문구를 보여 준다."""
    path = prepare(client)
    assert client.get(path).json()["status"] == status
    before = client.get(path + "/history").json()

    response = client.post(path + "/cancel")

    # 거절 코드 409: 인수 조건은 "거절"만 정함. 근거 backend/app/campaign_service.py:142-143.
    assert response.status_code == 409
    assert response.json()["detail"] == CANCEL_REJECTED
    assert client.get(path).json()["status"] == status
    assert client.get(path + "/history").json() == before
