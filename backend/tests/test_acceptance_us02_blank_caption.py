"""US-02 인수 조건 (실패):
고른 채널 중 캡션이 비어 있는 채널이 하나라도 있으면 검수 요청을 거절하고 상태는 초안 생성됨 그대로다.

거절 상태 코드 422의 근거(인수 조건은 "거절"만 정한다):
- 빈 캡션 "": app/schemas.py:10 `Content = ... min_length=1` (ChannelDraft.caption)
- 공백만: app/schemas.py:43-49 ChannelDraft.reject_blank
- 채널 초안 누락: app/reviews.py:57 HTTPException(422, "선택한 모든 채널의 초안이 필요합니다")
- 기존 테스트 test_workflow.py:57 (drafts={} → 422)
"""
import pytest

from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql

CHANNELS = ["instagram", "x"]
# test_workflow.py의 PLANNING과 같은 입력에서 채널만 2개로 바꿨다. 기존 모듈 import 대신 복사해 둔다.
PLANNING = {
    **CAMPAIGN, "product_name": "빵", "product_description": "갓 구운 빵",
    "product_price": 3000, "goal": "판매", "channels": CHANNELS,
}
GOOD = {"caption": "갓 구운 빵", "hashtags": ["#빵"]}


@pytest.fixture
def provider(monkeypatch):
    """test_workflow.py의 provider 픽스처를 채널 2개용으로 복사. LLM 호출(task, payload)을 기록한다."""
    calls = []

    def complete(self, task, payload, output_type):
        calls.append((task, payload))
        if task == "draft":
            return output_type(drafts={channel: GOOD for channel in CHANNELS})
        if task == "review":
            return output_type(findings=[])
        return output_type(summary="빵 광고 성과 요약", suggestion="다음에는 사진을 바꿔 보세요")

    monkeypatch.setattr(LLMClient, "complete", complete)
    return calls


def drafted(client):
    response = client.post(BASE, json=PLANNING)
    assert response.status_code == 201
    path = f"{BASE}/{response.json()['id']}"
    draft = client.post(path + "/generate-draft")
    assert draft.status_code == 200
    assert draft.json()["status"] == "초안 생성됨"
    return path


@pytest.mark.parametrize("drafts", [
    pytest.param({"instagram": {"caption": "", "hashtags": ["#빵"]}, "x": GOOD}, id="empty-caption"),
    pytest.param({"instagram": {"caption": " \n\t", "hashtags": ["#빵"]}, "x": GOOD}, id="whitespace-caption"),
    pytest.param({"instagram": GOOD, "x": {"caption": "", "hashtags": ["#빵"]}}, id="empty-caption-second-channel"),
    pytest.param({"instagram": GOOD}, id="missing-channel-draft"),
])
def test_us02_blank_caption_rejects_review_request(client, provider, drafts):
    """US-02 (실패): 고른 채널 중 하나라도 캡션이 비면 검수 요청을 거절하고 초안 생성됨에 머문다."""
    path = drafted(client)
    history_before = len(client.get(path + "/history").json())
    calls_before = len(provider)

    response = client.post(path + "/request-review", json={"drafts": drafts})
    assert response.status_code == 422

    assert client.get(path).json()["status"] == "초안 생성됨"
    assert len(client.get(path + "/history").json()) == history_before
    # 거절된 요청은 검수 LLM을 부르지 않는다.
    assert len(provider) == calls_before
    assert "review" not in [task for task, _ in provider]


def test_us02_one_char_caption_is_accepted(client, provider):
    """US-02 경계(대비): 캡션이 1글자라도 있으면 비어 있지 않으므로 검수 요청이 받아들여진다."""
    path = drafted(client)
    history_before = len(client.get(path + "/history").json())

    drafts = {"instagram": {"caption": "빵", "hashtags": ["#빵"]}, "x": GOOD}
    response = client.post(path + "/request-review", json={"drafts": drafts})
    assert response.status_code == 200
    assert response.json()["status"] == "검수 대기"
    assert len(client.get(path + "/history").json()) == history_before + 1
    assert [task for task, _ in provider].count("review") == 1
