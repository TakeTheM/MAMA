"""US-02 인수 조건 (접근 범위) 테스트.

backlog.md US-02:
  "(접근 범위) 공유 작업공간의 사용자가 문구를 고치고 검수를 요청할 수 있다.
   검수 처리 중에는 문구 변경을 거절한다."

- 앞 문장(공유 작업공간의 사용자가 고치고 요청할 수 있다): 미정.
  배포본은 로그인 필수라(conftest.py `client` 픽스처가 셀러 토큰을 붙임) 접근 범위 기대값이 애매하므로 테스트하지 않는다.
- 뒤 문장(검수 처리 중에는 문구 변경을 거절한다)만 옮긴다.
  거절 상태 코드는 인수 조건에 없으므로 구현에서 확인한 409를 쓴다.
    PATCH: backend/app/campaign_service.py:107-108 (검수 대기에는 "edit" 동작이 없음)
    request-review + drafts: backend/app/reviews.py:45-46 (review.status == "pending"이면 409)
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql

PLANNING = {
    **CAMPAIGN, "product_name": "빵", "product_description": "갓 구운 빵",
    "product_price": 3000, "goal": "판매", "channels": ["instagram"],
}
CHANGED_DRAFTS = {"instagram": {"caption": "검수 중에 바꾼 문구", "hashtags": ["#바꿈"]}}


@pytest.fixture
def provider(monkeypatch):
    # test_workflow.py의 provider 픽스처를 복사했다(기존 모듈 import 시 autouse 픽스처가 끌려오지 않게).
    calls = []

    def complete(self, task, payload, output_type):
        calls.append((task, payload))
        if task == "draft":
            return output_type(drafts={"instagram": {"caption": "갓 구운 빵", "hashtags": ["#빵"]}})
        if task == "review":
            return output_type(findings=[])
        return output_type(summary="빵 광고 성과 요약", suggestion="다음에는 사진을 바꿔 보세요")

    monkeypatch.setattr(LLMClient, "complete", complete)
    return calls


def create(client, data=CAMPAIGN):
    response = client.post(BASE, json=data)
    assert response.status_code == 201
    return f"{BASE}/{response.json()['id']}"


def test_us02_edit_rejected_while_review_in_progress(client, api, monkeypatch, provider):
    """US-02 (접근 범위) 검수 처리 중에는 문구 변경을 거절한다."""
    path = create(client, PLANNING)
    assert client.post(path + "/generate-draft").status_code == 200
    before = client.get(path).json()
    assert before["status"] == "초안 생성됨"
    saved_content, saved_drafts = before["content"], before["drafts"]

    # test_workflow.py test_late_provider_response_cannot_replace_current_state와 같은 방식으로
    # 검수 LLM 호출을 멈춰 둔다.
    original = LLMClient.complete
    started, release = Event(), Event()

    def delayed(self, task, payload, output_type):
        if task == "review" and not started.is_set():
            started.set()
            assert release.wait(10)
        return original(self, task, payload, output_type)

    monkeypatch.setattr(LLMClient, "complete", delayed)
    other = api[0]()
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(other.post, path + "/request-review")
        try:
            assert started.wait(10)
            pending = client.get(path).json()
            assert pending["status"] == "검수 대기" and pending["review"]["status"] == "pending"

            # 다른 요청으로 문구를 바꾸려 하면 거절된다.
            assert client.patch(path, json={"content": "검수 중에 바꾼 문구"}).status_code == 409
            assert client.patch(path, json={"drafts": CHANGED_DRAFTS}).status_code == 409
            assert client.post(path + "/request-review", json={"drafts": CHANGED_DRAFTS}).status_code == 409

            during = client.get(path).json()
            assert during["content"] == saved_content and during["drafts"] == saved_drafts
        finally:
            release.set()
        future.result(timeout=10)

    # 진행 중이던 검수가 끝난 뒤에도 저장된 문구는 바뀌지 않았다.
    after = client.get(path).json()
    assert after["content"] == saved_content and after["drafts"] == saved_drafts
