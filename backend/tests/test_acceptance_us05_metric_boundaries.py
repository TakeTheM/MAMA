"""US-05 인수 조건 (실패) 한 줄의 경곗값 테스트.

옮긴 인수 조건(docs/requirements/backlog.md US-05):
"(실패) 입력 칸이 하나라도 비어 있거나 음수이면 거절하고 LLM을 부르지 않는다.
 광고비가 0이면 ROAS는 '계산할 수 없음'으로 표시한다."

경곗값: 각 칸 -1(음수, 거절) / 0(음수가 아님, 거절하지 않음) / 칸 하나 빠짐(비어 있음, 거절).
"""
from datetime import timedelta

import pytest

from app.database import utcnow
from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql

FIELDS = ["impressions", "clicks", "conversions", "ad_spend", "revenue"]
METRICS = {"impressions": 100, "clicks": 10, "conversions": 2, "ad_spend": 1000, "revenue": 3000}
# 거절 상태 코드는 인수 조건에 없다. 기존 test_workflow.py:151-152(clicks=-1, 빈 본문 → 422)와
# app/schemas.py:205 Metric(ge=0) 요청 검증 결과를 근거로 422를 쓴다.
REJECTED = 422


@pytest.fixture
def provider(monkeypatch):
    """LLMClient.complete 대체. 호출된 task를 모두 기록한다(test_workflow.py의 provider 복사)."""
    calls = []

    def complete(self, task, payload, output_type):
        calls.append((task, payload))
        if task == "review":
            return output_type(findings=[])
        return output_type(summary="빵 광고 성과 요약", suggestion="다음에는 사진을 바꿔 보세요")

    monkeypatch.setattr(LLMClient, "complete", complete)
    return calls


def ended_campaign(client):
    """종료 상태 캠페인 경로를 돌려준다(test_workflow.py의 create·end 복사)."""
    response = client.post(BASE, json=CAMPAIGN)
    assert response.status_code == 201
    path = f"{BASE}/{response.json()['id']}"
    assert client.post(path + "/request-review").status_code == 200
    assert client.post(path + "/approve").status_code == 200
    assert client.post(path + "/schedule", json={"scheduled_at": (utcnow() + timedelta(days=2)).isoformat()}).status_code == 200
    assert client.post(path + "/publish").status_code == 200
    assert client.post(path + "/end").status_code == 200
    assert client.get(path).json()["status"] == "종료"
    return path


def performance_calls(provider):
    return [task for task, _ in provider if task == "performance"]


@pytest.mark.parametrize("field", FIELDS)
def test_us05_negative_metric_rejected_without_llm(client, provider, field):
    """US-05 (실패) 음수이면 거절하고 LLM을 부르지 않는다. 경곗값 -1."""
    path = ended_campaign(client)
    response = client.put(path + "/performance", json={**METRICS, field: -1})
    assert response.status_code == REJECTED
    assert performance_calls(provider) == []
    assert client.get(path).json()["status"] == "종료"


@pytest.mark.parametrize("field", FIELDS)
def test_us05_missing_metric_rejected_without_llm(client, provider, field):
    """US-05 (실패) 입력 칸이 하나라도 비어 있으면 거절하고 LLM을 부르지 않는다."""
    path = ended_campaign(client)
    body = {name: value for name, value in METRICS.items() if name != field}
    response = client.put(path + "/performance", json=body)
    assert response.status_code == REJECTED
    assert performance_calls(provider) == []
    assert client.get(path).json()["status"] == "종료"


@pytest.mark.parametrize("field", FIELDS)
def test_us05_zero_metric_is_not_rejected(client, provider, field):
    """US-05 (실패) 거절 대상은 음수뿐이다. 경곗값 0은 거절하지 않는다.
    광고비가 0이면 ROAS는 '계산할 수 없음'(응답 roas=None)이다."""
    path = ended_campaign(client)
    response = client.put(path + "/performance", json={**METRICS, field: 0})
    assert response.status_code == 200
    assert performance_calls(provider) == ["performance"]
    if field == "ad_spend":
        # '계산할 수 없음' 표시는 화면 몫이다. 서버 응답에서는 roas=None으로 나타난다(test_workflow.py:159).
        assert response.json()["roas"] is None
        assert client.get(path + "/performance").json()["roas"] is None
    # 평가 완료를 누르기 전이므로 상태는 종료 그대로다.
    assert client.get(path).json()["status"] == "종료"
