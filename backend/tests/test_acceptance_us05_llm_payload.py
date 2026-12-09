"""US-05 인수 조건 (LLM에 보내지 않을 정보) 인수 테스트.

옮긴 인수 조건(docs/requirements/backlog.md:163):
  (LLM에 보내지 않을 정보) LLM에는 성과 숫자와 광고 문구만 보낸다.
  리뷰 작성자 이름·아이디, 주문 번호, 원가는 보내지 않는다.
"""
import json
from datetime import timedelta

import pytest

from app.database import utcnow
from app.llm import LLMClient
from app.schemas import PerformanceInput
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql

# test_workflow.py:14-18과 같은 값(헬퍼는 import하지 않고 복사).
PLANNING = {
    **CAMPAIGN, "product_name": "빵", "product_description": "갓 구운 빵",
    "product_price": 3000, "goal": "판매", "channels": ["instagram"],
}
METRICS = {"impressions": 100, "clicks": 10, "conversions": 2, "ad_spend": 1000, "revenue": 3000}
DRAFT = {"instagram": {"caption": "갓 구운 빵", "hashtags": ["#빵"]}}

# 허용 키 근거: backend/app/performance.py
# - 41행 payload = {**creative(campaign), "metrics": metrics}
# - 12-15행 creative(): 채널·초안이 있으면 {"drafts": ...}, 없으면 {"content": ...} (광고 문구)
# - 40행 metrics = {**data.model_dump(), "roas": ...} (성과 숫자)
# - backend/app/schemas.py:208-213 PerformanceInput 필드: impressions, clicks, conversions, ad_spend, revenue
METRIC_KEYS = {"impressions", "clicks", "conversions", "ad_spend", "revenue", "roas"}
CREATIVE_KEYS = {"drafts", "content"}
DRAFT_CHANNEL_KEYS = {"caption", "hashtags"}  # schemas.py:38-41 ChannelDraft

# 인수 조건의 금지 정보(리뷰 작성자 이름·아이디, 주문 번호, 원가)와 캠페인·셀러 식별자에 해당하는 키.
FORBIDDEN_KEYS = {
    "id", "owner_id", "user_id", "email", "name", "author", "author_name", "author_id",
    "reviewer", "reviewer_name", "reviewer_id", "changed_by",
    "order_id", "order_number", "order_no",
    "cost", "unit_cost", "cost_price", "purchase_price",
}
SELLER_EMAIL = "seller@example.com"  # conftest.py:113 client 픽스처의 기본 셀러


@pytest.fixture
def provider(monkeypatch):
    """LLMClient.complete를 가로채 (task, payload)를 기록한다 (test_workflow.py:21-34와 같은 방식)."""
    calls = []

    def complete(self, task, payload, output_type):
        calls.append((task, payload))
        if task == "draft":
            return output_type(drafts=DRAFT)
        if task == "review":
            return output_type(findings=[])
        return output_type(summary="빵 광고 성과 요약", suggestion="다음에는 사진을 바꿔 보세요")

    monkeypatch.setattr(LLMClient, "complete", complete)
    return calls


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


def all_keys(value):
    """중첩된 dict·list의 모든 키를 모은다."""
    keys = set()
    if isinstance(value, dict):
        for key, item in value.items():
            keys.add(key)
            keys |= all_keys(item)
    elif isinstance(value, list):
        for item in value:
            keys |= all_keys(item)
    return keys


def performance_calls(calls):
    return [payload for task, payload in calls if task == "performance"]


def assert_only_metrics_and_creative(payload):
    # 최상위 키는 광고 문구 1개(drafts 또는 content) + metrics뿐.
    assert set(payload) - CREATIVE_KEYS == {"metrics"}
    assert len(set(payload) & CREATIVE_KEYS) == 1
    # 성과 숫자 키는 PerformanceInput 필드 + roas와 정확히 같다.
    assert set(PerformanceInput.model_fields) | {"roas"} == METRIC_KEYS
    assert set(payload["metrics"]) == METRIC_KEYS
    assert not (all_keys(payload) & FORBIDDEN_KEYS)
    assert SELLER_EMAIL not in json.dumps(payload, ensure_ascii=False)


def test_us05_performance_payload_has_only_metrics_and_content(client, provider):
    """US-05 (LLM에 보내지 않을 정보): 문자열 문구 캠페인 → payload는 content + metrics뿐."""
    path = create(client)
    end(client, path)

    assert client.put(path + "/performance", json=METRICS).status_code == 200
    payloads = performance_calls(provider)
    assert len(payloads) == 1
    payload = payloads[0]

    assert_only_metrics_and_creative(payload)
    assert payload == {"content": CAMPAIGN["content"], "metrics": {**METRICS, "roas": 3}}


def test_us05_performance_payload_has_only_metrics_and_drafts(client, provider):
    """US-05 (LLM에 보내지 않을 정보): 채널 초안 캠페인 → payload는 drafts(캡션·해시태그) + metrics뿐.
    상품명·가격 등 기획 입력도 성과 요약 payload에는 들어가지 않는다(performance.py:12-15, 41)."""
    path = create(client, PLANNING)
    assert client.post(path + "/generate-draft").status_code == 200
    end(client, path)

    assert client.put(path + "/performance", json=METRICS).status_code == 200
    payloads = performance_calls(provider)
    assert len(payloads) == 1
    payload = payloads[0]

    assert_only_metrics_and_creative(payload)
    assert payload == {"drafts": DRAFT, "metrics": {**METRICS, "roas": 3}}
    for channel_draft in payload["drafts"].values():
        assert set(channel_draft) == DRAFT_CHANNEL_KEYS


@pytest.mark.parametrize("extra", [
    {"order_id": "ORD-1"},
    {"cost": 500},
    {"reviewer_name": "홍길동"},
    {"reviewer_id": "user123"},
])
def test_us05_extra_fields_in_performance_request_are_rejected(client, provider, extra):
    """US-05 (LLM에 보내지 않을 정보): 성과 요청 본문에 주문 번호·원가·리뷰 작성자 필드를 넣으면
    거절되고 LLM을 부르지 않는다.
    상태 코드 근거: schemas.py:71-72 InputModel extra="forbid", 208행 PerformanceInput(InputModel) → FastAPI 422.
    미정: 인수 조건은 '보내지 않는다'만 정하고 거절/무시 중 어느 쪽인지 정하지 않았다. 현재 구현(거절)을 따른다."""
    path = create(client)
    end(client, path)
    before = len(provider)

    response = client.put(path + "/performance", json={**METRICS, **extra})

    assert response.status_code == 422
    assert len(provider) == before
    assert performance_calls(provider) == []
    assert client.get(path).json()["status"] == "종료"
