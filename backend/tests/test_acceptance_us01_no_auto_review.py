"""US-01 인수 조건 (LLM 경계):
초안 생성됨이 되어도 검수 요청은 자동으로 되지 않는다. 다음 상태로는 사장님이 US-02에서 직접 요청해야만 간다.
"""
import pytest

from app.llm import LLMClient
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql

# test_workflow.py의 PLANNING과 같은 입력. 기존 모듈 import 대신 복사해 둔다.
PLANNING = {
    **CAMPAIGN, "product_name": "빵", "product_description": "갓 구운 빵",
    "product_price": 3000, "goal": "판매", "channels": ["instagram"],
}


@pytest.fixture
def provider(monkeypatch):
    """test_workflow.py의 provider 픽스처 복사본. LLM 호출(task, payload)을 기록한다."""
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


def test_us01_draft_generated_does_not_auto_request_review(client, provider):
    """US-01 (LLM 경계): 초안 생성 뒤 검수 요청이 자동으로 일어나지 않고, 사용자가 직접 요청해야만 검수 대기가 된다."""
    response = client.post(BASE, json=PLANNING)
    assert response.status_code == 201
    path = f"{BASE}/{response.json()['id']}"

    # 초안 생성 직후 상태는 초안 생성됨이다.
    draft = client.post(path + "/generate-draft")
    assert draft.status_code == 200
    assert draft.json()["status"] == "초안 생성됨"

    # LLM 호출은 draft 작업 한 번뿐이고 review 호출은 없다.
    assert [task for task, _ in provider] == ["draft"]

    # 상태 기록의 마지막은 초안 생성됨이다(검수 대기로 넘어간 기록이 없다).
    history = client.get(path + "/history").json()
    assert history[-1]["next_status"] == "초안 생성됨"
    assert "검수 대기" not in [row["next_status"] for row in history]

    # 다시 조회해도 검수 대기가 아니고, 조회만으로 LLM이 더 불리지 않는다.
    detail = client.get(path).json()
    assert detail["status"] == "초안 생성됨"
    assert [task for task, _ in provider] == ["draft"]

    # US-02: 사용자가 request-review를 직접 호출했을 때만 검수 대기가 된다.
    requested = client.post(path + "/request-review")
    assert requested.status_code == 200
    assert requested.json()["status"] == "검수 대기"
    assert client.get(path).json()["status"] == "검수 대기"
