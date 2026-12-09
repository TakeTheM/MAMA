"""US-02 인수 조건 (정상) 한 줄을 옮긴 인수 테스트.

"(정상) 검수 대기가 되면 그 시점에 저장된 문구로 US-03의 검수가 시작된다. 고치지 않고 바로 요청해도 같다."

검수 LLM 입력 형식 근거: backend/app/reviews.py:59-62
  texts[channel] = "\n".join([caption, *hashtags])
"""

import pytest

from app.llm import LLMClient

pytestmark = pytest.mark.mysql

# test_campaigns.py·test_workflow.py와 같은 값. 기존 모듈의 autouse 픽스처를 끌어오지 않도록 복사해 둔다.
BASE = "/api/v1/campaigns"
PLANNING = {
    "content": "오늘 구운 빵 🍞 #광고", "initial_budget_amount": 100000, "initial_budget_days": 7,
    "product_name": "빵", "product_description": "갓 구운 빵",
    "product_price": 3000, "goal": "판매", "channels": ["instagram", "x"],
}
GENERATED = {
    "instagram": {"caption": "갓 구운 빵", "hashtags": ["#빵", "#동네빵"]},
    "x": {"caption": "오늘 아침 빵 나왔어요", "hashtags": ["#빵"]},
}
EDITED = {
    "instagram": {"caption": "주말에만 굽는 빵", "hashtags": ["#주말빵"]},
    "x": {"caption": "주말 한정 빵", "hashtags": ["#한정", "#빵"]},
}


@pytest.fixture
def review_inputs(monkeypatch):
    """LLM 호출을 가로채 검수(task="review") 입력만 모은다."""
    inputs = []

    def complete(self, task, payload, output_type):
        if task == "draft":
            return output_type(drafts=GENERATED)
        if task == "review":
            inputs.append(payload)
            return output_type(findings=[])
        raise AssertionError(f"예상하지 못한 LLM 작업: {task}")

    monkeypatch.setattr(LLMClient, "complete", complete)
    return inputs


def drafted(client):
    response = client.post(BASE, json=PLANNING)
    assert response.status_code == 201
    path = f"{BASE}/{response.json()['id']}"
    result = client.post(path + "/generate-draft")
    assert result.status_code == 200
    assert result.json()["status"] == "초안 생성됨"
    return path


def joined(drafts):
    # reviews.py:59-62와 같은 조합: 캡션 다음 줄에 해시태그를 한 줄씩.
    return {channel: "\n".join([draft["caption"], *draft["hashtags"]]) for channel, draft in drafts.items()}


def test_us02_review_without_edit_uses_saved_generated_drafts(client, review_inputs):
    """US-02 (정상): 고치지 않고 바로(본문 없이) 검수를 요청해도 그 시점에 저장된 초안으로 검수가 시작된다."""
    path = drafted(client)
    saved = client.get(path).json()["drafts"]
    assert saved == GENERATED

    response = client.post(path + "/request-review")

    assert response.status_code == 200
    assert response.json()["status"] == "검수 대기"
    assert len(review_inputs) == 1
    assert review_inputs[0]["texts"] == joined(saved)
    assert review_inputs[0]["texts"] == {
        "instagram": "갓 구운 빵\n#빵\n#동네빵",
        "x": "오늘 아침 빵 나왔어요\n#빵",
    }


def test_us02_review_after_patch_uses_saved_edited_drafts(client, review_inputs):
    """US-02 (정상): PATCH로 고쳐 저장한 뒤 본문 없이 검수를 요청하면 저장된 수정본으로 검수가 시작된다."""
    path = drafted(client)
    patched = client.patch(path, json={"drafts": EDITED})
    assert patched.status_code == 200
    saved = client.get(path).json()["drafts"]
    assert saved == EDITED

    response = client.post(path + "/request-review")

    assert response.status_code == 200
    assert response.json()["status"] == "검수 대기"
    assert len(review_inputs) == 1
    assert review_inputs[0]["texts"] == joined(saved)
    assert review_inputs[0]["texts"] == {
        "instagram": "주말에만 굽는 빵\n#주말빵",
        "x": "주말 한정 빵\n#한정\n#빵",
    }
    # 생성 당시 초안이 아니라 저장된 수정본이 들어갔는지 확인
    assert review_inputs[0]["texts"] != joined(GENERATED)
