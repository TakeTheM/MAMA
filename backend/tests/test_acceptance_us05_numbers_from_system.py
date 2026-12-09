"""US-05 인수 조건 (숫자는 시스템이):
화면의 숫자(입력값, ROAS)는 시스템이 계산한 값을 그대로 보여 준다. LLM 출력에 있는 숫자로 바꾸지 않는다.
"""
from datetime import timedelta

import pytest

from app.database import utcnow
from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql

NUMBER_FIELDS = ("impressions", "clicks", "conversions", "ad_spend", "revenue", "roas")
# LLM이 입력값·ROAS와 다른 숫자를 넣은 요약을 돌려준다.
LLM_SUMMARY = "ROAS 99배, 매출 1억, 노출 50만 회, 클릭 3만 회, 전환 5천 건, 광고비 10원"
LLM_SUGGESTION = "광고비를 1억으로 늘리면 ROAS 200배가 됩니다"


@pytest.fixture
def provider(monkeypatch):
    """test_workflow.py의 provider와 같은 방식. 성과 요약만 다른 숫자가 든 문장으로 돌려준다."""
    def complete(self, task, payload, output_type):
        if task == "review":
            return output_type(findings=[])
        assert task == "performance"
        return output_type(summary=LLM_SUMMARY, suggestion=LLM_SUGGESTION)

    monkeypatch.setattr(LLMClient, "complete", complete)


def create(client, data=CAMPAIGN):
    response = client.post(BASE, json=data)
    assert response.status_code == 201
    return f"{BASE}/{response.json()['id']}"


def end(client, path):
    assert client.post(path + "/request-review").status_code == 200
    assert client.post(path + "/approve").status_code == 200
    assert client.post(path + "/schedule", json={"scheduled_at": (utcnow() + timedelta(days=2)).isoformat()}).status_code == 200
    assert client.post(path + "/publish").status_code == 200
    assert client.post(path + "/end").status_code == 200


def numbers(body):
    return {name: body[name] for name in NUMBER_FIELDS}


@pytest.mark.parametrize(
    "metrics, expected_roas",
    [
        # 정상: 나누어떨어지는 ROAS (3000 ÷ 1000 = 3)
        ({"impressions": 100, "clicks": 10, "conversions": 2, "ad_spend": 1000, "revenue": 3000}, 3),
        # 경곗값: 나누어떨어지지 않는 ROAS. 서버는 반올림 없이 revenue / ad_spend(파이썬 float 나눗셈)를 저장한다
        # (근거: backend/app/performance.py:40, PerformanceOut.roas: float | None — backend/app/schemas.py:229).
        # 표시 자릿수(반올림)는 인수 조건에 없어 미정.
        ({"impressions": 100, "clicks": 10, "conversions": 2, "ad_spend": 3000, "revenue": 1000}, 1000 / 3000),
    ],
    ids=["roas-divisible", "roas-not-divisible"],
)
def test_us05_numbers_are_system_values_not_llm_output(client, provider, metrics, expected_roas):
    """US-05: 성과 숫자(입력값, ROAS)는 LLM 요약에 다른 숫자가 있어도 입력값과 서버 계산값 그대로다."""
    path = create(client)
    end(client, path)
    expected = {**metrics, "roas": expected_roas}

    response = client.put(path + "/performance", json=metrics)
    assert response.status_code == 200
    report = response.json()
    assert report["status"] == "ready"  # LLM 요약 경로를 실제로 거쳤는지 확인
    assert numbers(report) == expected

    stored = client.get(path + "/performance")
    assert stored.status_code == 200
    assert numbers(stored.json()) == expected
