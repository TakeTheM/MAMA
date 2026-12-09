"""US-03 인수 조건 (실패):
LLM 호출·응답 검증이 실패하면 오류를 보여 주고 상태는 검수 대기를 유지한다.
본문 없이 재시도할 수 있으며 검수 완료 전에는 승인할 수 없다.

LLM 호출 실패(504) 뒤 검수 대기·review failed·승인 409는
test_workflow.py::test_provider_failure_preserves_review_and_metrics가 이미 확인한다.
이 파일은 (1) 응답 검증 실패와 (2) 실패 뒤 본문 없는 재시도를 확인한다.
"""

import pytest
from fastapi import HTTPException

from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql

# 채널 없는 캠페인은 content를 "legacy" 채널 원문으로 검수한다 (app/reviews.py:63-66).
TEXT = CAMPAIGN["content"]

# 원문 위치가 맞지 않는 finding. validated_findings가 502로 거절한다 (app/reviews.py:23-24).
BAD_FINDINGS = {
    # quote가 원문 text[start:end]와 다르다.
    "quote_mismatch": {"start": 0, "end": 2, "quote": "구운"},
    # 경곗값: end가 원문 길이보다 1 크다 (end <= len(text)이어야 한다).
    "end_past_text": {"start": 0, "end": len(TEXT) + 1, "quote": TEXT},
}


def bad_finding(location):
    return {
        "channel": "legacy", **location, "rule": "R3",
        "reason": "근거 없는 최상급 표현", "suggestion": "객관적 근거를 밝혀 주세요",
    }


def create(client):
    response = client.post(BASE, json=CAMPAIGN)
    assert response.status_code == 201
    return f"{BASE}/{response.json()['id']}"


@pytest.mark.parametrize("location", BAD_FINDINGS.values(), ids=BAD_FINDINGS.keys())
def test_us03_invalid_review_response_keeps_review_pending_and_blocks_approval(client, monkeypatch, location):
    """US-03 (실패) 응답 검증 실패 → 오류 표시, 검수 대기 유지, 검수 완료 전 승인 불가."""
    def review(self, task, payload, output_type):
        assert task == "review"
        return output_type(findings=[bad_finding(location)])

    monkeypatch.setattr(LLMClient, "complete", review)
    path = create(client)

    response = client.post(path + "/request-review")
    # 상태 코드는 인수 조건에 없다. 구현값 502를 쓴다 (app/reviews.py:24).
    assert response.status_code == 502
    assert response.json()["detail"]  # 오류를 보여 준다.

    detail = client.get(path).json()
    assert detail["status"] == "검수 대기"
    assert detail["content"] == TEXT
    assert detail["review"] == {"status": "failed", "findings": []}
    # 실패 상태에서는 재검수만 허용하고 승인은 표시하지 않는다 (app/campaign_service.py:74-78).
    assert detail["allowed_actions"] == ["request-review"]

    assert client.post(path + "/approve").status_code == 409
    assert client.get(path).json()["status"] == "검수 대기"


def fail_provider(self, task, payload, output_type):
    raise HTTPException(504, "timeout")


def fail_validation(self, task, payload, output_type):
    return output_type(findings=[bad_finding(BAD_FINDINGS["quote_mismatch"])])


@pytest.mark.parametrize(
    ("failure", "error_status"),
    [(fail_provider, 504), (fail_validation, 502)],
    ids=["provider_failure", "validation_failure"],
)
def test_us03_retry_without_body_after_failure_then_approve(client, monkeypatch, failure, error_status):
    """US-03 (실패) 실패 뒤 본문 없이 재시도할 수 있고, 검수가 완료되면 승인할 수 있다."""
    path = create(client)
    with monkeypatch.context() as scoped:
        scoped.setattr(LLMClient, "complete", failure)
        assert client.post(path + "/request-review").status_code == error_status
    assert client.get(path).json()["review"]["status"] == "failed"

    payloads = []

    def passing(self, task, payload, output_type):
        assert task == "review"
        payloads.append(payload)
        return output_type(findings=[])

    monkeypatch.setattr(LLMClient, "complete", passing)
    retried = client.post(path + "/request-review")  # 본문 없음
    assert retried.status_code == 200
    campaign = retried.json()
    # 재시도는 저장된 문구 그대로 검수한다.
    assert payloads == [{"texts": {"legacy": TEXT}, "product_category": None}]
    assert campaign["status"] == "검수 대기" and campaign["content"] == TEXT
    assert campaign["review"] == {"status": "passed", "findings": []}
    assert campaign["allowed_actions"] == ["approve"]

    approved = client.post(path + "/approve")
    assert approved.status_code == 200
    assert approved.json()["status"] == "승인됨"
