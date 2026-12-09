"""US-03 인수 조건 (LLM 경계) 인수 테스트.

옮긴 인수 조건(docs/requirements/backlog.md US-03):
  "(LLM 경계) 대체 문구는 사용자가 적용·수정해야 반영된다. LLM이 문구를 자동 확정하거나 승인하지 않는다."

헬퍼는 기존 테스트 모듈에서 import 하지 않고 복사해 둔다(test_campaigns.py의 autouse 픽스처가 끌려오지 않게).
상수 BASE·CAMPAIGN import는 test_workflow.py와 같은 방식이다.
"""
import pytest

from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql

# test_workflow.py:14 의 PLANNING 복사. 채널이 있어 drafts로 검수한다(app/reviews.py:47-58).
PLANNING = {
    **CAMPAIGN, "product_name": "빵", "product_description": "갓 구운 빵",
    "product_price": 3000, "goal": "판매", "channels": ["instagram"],
}

ORIGINAL = {"instagram": {"caption": "업계 1위 빵", "hashtags": ["#빵"]}}
# 사용자가 대체 문구 "인기"를 quote "업계 1위" 자리에 직접 적용한 문구.
APPLIED = {"instagram": {"caption": "인기 빵", "hashtags": ["#빵"]}}


@pytest.fixture
def provider(monkeypatch):
    # test_workflow.py:21-34 와 같은 기본 LLM 대역(초안 생성용).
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


def statuses(client, path):
    return [row["next_status"] for row in client.get(path + "/history").json()]


def test_us03_llm_replacement_is_not_applied_or_approved_until_user_applies_it(client, monkeypatch, provider):
    """US-03 (LLM 경계): 검수 LLM이 replacement가 있는 경고를 돌려줘도 문구·상태를 바꾸지 않고,
    사용자가 대체 문구를 적용해 다시 request-review 해야 문구가 바뀐다."""
    path = create(client, PLANNING)
    assert client.post(path + "/generate-draft").status_code == 200

    def review_with_replacement(self, task, payload, output_type):
        assert task == "review"
        return output_type(findings=[{
            "channel": "instagram", "start": 0, "end": 5, "quote": "업계 1위", "rule": "R3",
            "reason": "근거 없는 최상급 표현", "suggestion": "객관적 근거를 밝히거나 빼 주세요",
            "replacement": "인기",
        }])

    with monkeypatch.context() as scoped:
        scoped.setattr(LLMClient, "complete", review_with_replacement)
        response = client.post(path + "/request-review", json={"drafts": ORIGINAL})
    assert response.status_code == 200

    # LLM이 대체 문구를 돌려줬다(판단 자료로 제공됨).
    finding = response.json()["review"]["findings"][0]
    assert (finding["quote"], finding["replacement"]) == ("업계 1위", "인기")

    # 저장된 문구는 원래 문구 그대로, 상태는 검수 대기(승인됨 아님), 이력에 승인됨 없음.
    for campaign in (response.json(), client.get(path).json()):
        assert campaign["drafts"] == ORIGINAL
        assert campaign["content"] == "업계 1위 빵"
        assert campaign["status"] == "검수 대기"
    history = statuses(client, path)
    assert "승인됨" not in history
    assert history[-1] == "검수 대기"

    # 사용자가 대체 문구를 적용한 문구로 다시 request-review 해야 문구가 바뀐다.
    def review_applied(self, task, payload, output_type):
        assert task == "review"
        assert payload["texts"] == {"instagram": "인기 빵\n#빵"}
        return output_type(findings=[])

    with monkeypatch.context() as scoped:
        scoped.setattr(LLMClient, "complete", review_applied)
        response = client.post(path + "/request-review", json={"drafts": APPLIED})
    assert response.status_code == 200

    for campaign in (response.json(), client.get(path).json()):
        assert campaign["drafts"] == APPLIED
        assert campaign["content"] == "인기 빵"
        # 경고가 없어져도 LLM·서버가 자동 승인하지 않는다. 승인은 사용자가 /approve를 눌러야 한다.
        assert campaign["status"] == "검수 대기"
    assert "승인됨" not in statuses(client, path)
