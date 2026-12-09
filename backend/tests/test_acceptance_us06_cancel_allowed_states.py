"""US-06 인수 조건 (정상):
기획중·초안 생성됨·게시 예약됨 캠페인에서 사장님이 '캠페인 취소'를 누르면 상태가 취소로 바뀐다.
상태 기록에 이전 상태가 남는다.

게시 예약됨 → 취소는 test_workflow.py::test_scheduled_cancel_is_terminal_and_records_prior_state 에 있으므로
여기서는 기획중 → 취소, 초안 생성됨 → 취소만 다룬다.
"""
import pytest

from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql

# 초안 생성(generate-draft)에 필요한 상품 정보·채널. test_workflow.py의 PLANNING과 같은 값.
PLANNING = {
    **CAMPAIGN, "product_name": "빵", "product_description": "갓 구운 빵",
    "product_price": 3000, "goal": "판매", "channels": ["instagram"],
}


@pytest.fixture
def provider(monkeypatch):
    """실제 LLM 대신 고정 초안을 돌려준다(test_workflow.py의 provider 픽스처를 복사)."""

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


def to_planning(client):
    return create(client)


def to_drafted(client):
    path = create(client, PLANNING)
    assert client.post(path + "/generate-draft").status_code == 200
    return path


@pytest.mark.parametrize(
    ("prepare", "prior_status"),
    [(to_planning, "기획중"), (to_drafted, "초안 생성됨")],
    ids=["planning", "drafted"],
)
def test_us06_cancel_from_allowed_state_records_prior_status(client, provider, prepare, prior_status):
    """US-06 (정상): 기획중·초안 생성됨 캠페인에서 '캠페인 취소'를 누르면 상태가 취소로 바뀌고 이력에 이전 상태가 남는다."""
    path = prepare(client)
    assert client.get(path).json()["status"] == prior_status
    before = client.get(path + "/history").json()

    response = client.post(path + "/cancel")

    # 성공 코드 200: 근거 backend/tests/test_workflow.py:212-213 (취소 응답 JSON에 status가 담김), 다른 전이 엔드포인트와 동일.
    assert response.status_code == 200
    assert response.json()["status"] == "취소"
    assert client.get(path).json()["status"] == "취소"

    after = client.get(path + "/history").json()
    assert len(after) == len(before) + 1
    assert (after[-1]["previous_status"], after[-1]["next_status"]) == (prior_status, "취소")
