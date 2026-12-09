"""US-01 인수 조건 (실패) 한 줄을 옮긴 테스트.

> (실패) 필수 입력이 하나라도 비어 있거나 예산 금액·기간이 0 이하이면 LLM을 부르지 않고 빈 항목을 표시한다.
> 상태는 기획중 그대로다.

필수 입력은 같은 US-01 (정상) 줄의 "상품명·상품 특징·가격·광고 목표·채널(1개 이상)·예산(금액, 기간)"으로 본다.
구현 기준: backend/app/drafts.py:18-23 (product_name, product_description, goal, channels는 falsy면,
product_price는 None이면 누락. 누락이 있으면 422, detail = "초안 생성에 필요한 입력: " + 쉼표로 이은 필드 이름).
"""
import pytest

from app.llm import get_llm
from main import app

pytestmark = pytest.mark.mysql
BASE = "/api/v1/campaigns"
# test_drafts.py의 PRODUCT와 같은 값. 기존 모듈의 픽스처가 끌려오지 않게 복사해 둔다.
PRODUCT = {
    "product_name": "동네 빵", "product_description": "매일 굽는 빵",
    "product_category": "식품", "product_price": 3000, "goal": "방문 늘리기",
    "target_audience": "동네 주민", "channels": ["instagram", "x"],
    "initial_budget_amount": 100000, "initial_budget_days": 7,
}
# 초안 생성 전에 서버가 비어 있는지 검사하는 필수 상품 입력 (drafts.py:18-21).
REQUIRED_PRODUCT_FIELDS = ["product_name", "product_description", "product_price", "goal", "channels"]
TEXT_FIELDS = ["product_name", "product_description", "goal"]
MISSING_PREFIX = "초안 생성에 필요한 입력: "  # drafts.py:23


class FakeLLM:
    """호출을 기록만 한다. 이 파일의 모든 테스트는 호출이 0번이어야 한다."""

    def __init__(self):
        self.calls = []

    def complete(self, task, payload, output_type):
        self.calls.append((task, payload))
        raise AssertionError("US-01: 필수 입력이 비어 있으면 LLM을 부르면 안 된다")


@pytest.fixture
def fake_llm():
    fake = FakeLLM()
    app.dependency_overrides[get_llm] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_llm, None)


def assert_still_planning(client, campaign_id):
    """상태가 기획중 그대로이고, 상태 기록은 생성 때의 1줄뿐이다."""
    detail = client.get(f"{BASE}/{campaign_id}").json()
    assert detail["status"] == "기획중"
    assert detail["drafts"] == {}
    history = client.get(f"{BASE}/{campaign_id}/history").json()
    assert [row["next_status"] for row in history] == ["기획중"]


# --- 경곗값: 필수 입력 하나만 빠진 채로 만든 캠페인 ---

@pytest.mark.parametrize("field,body_change", [
    ("product_name", "omit"),
    ("product_description", "omit"),
    ("product_price", "omit"),
    ("goal", "omit"),
    ("channels", "omit"),
    ("channels", []),  # 빈 채널 목록 (채널은 1개 이상이어야 한다)
])
def test_us01_generate_draft_rejects_single_missing_required_input(client, fake_llm, field, body_change):
    body = {key: value for key, value in PRODUCT.items() if key != field}
    if body_change != "omit":
        body[field] = body_change
    created = client.post(BASE, json=body)
    assert created.status_code == 201
    campaign_id = created.json()["id"]

    result = client.post(f"{BASE}/{campaign_id}/generate-draft")

    # 거절 코드 422: drafts.py:23, 기존 test_drafts.py:76과 같다.
    assert result.status_code == 422
    # 빈 항목 표시: 하나만 비었으므로 그 필드 이름 하나만 알려 준다 (drafts.py:19-23).
    assert result.json()["detail"] == MISSING_PREFIX + field
    assert fake_llm.calls == []
    assert_still_planning(client, campaign_id)


# --- 경곗값: 이미 입력한 필수 항목을 수정으로 비운 뒤 초안 생성 ---

@pytest.mark.parametrize("field,cleared", [
    ("product_name", None),
    ("product_description", None),
    ("product_price", None),
    ("goal", None),
    ("channels", []),
])
def test_us01_generate_draft_rejects_input_cleared_by_edit(client, fake_llm, field, cleared):
    campaign_id = client.post(BASE, json=PRODUCT).json()["id"]
    # 기획중 PATCH는 null로 상품 입력을 비울 수 있다 (schemas.py:14-21, campaign_service.py:109-113).
    edited = client.patch(f"{BASE}/{campaign_id}", json={field: cleared})
    assert edited.status_code == 200

    result = client.post(f"{BASE}/{campaign_id}/generate-draft")

    assert result.status_code == 422
    assert result.json()["detail"] == MISSING_PREFIX + field
    assert fake_llm.calls == []
    assert_still_planning(client, campaign_id)


def test_us01_generate_draft_lists_every_missing_input(client, fake_llm):
    """빈 항목이 여럿이면 모두 표시한다. 표시 순서는 인수 조건에 없으므로 집합으로만 비교한다."""
    body = {key: value for key, value in PRODUCT.items() if key not in REQUIRED_PRODUCT_FIELDS}
    campaign_id = client.post(BASE, json=body).json()["id"]

    result = client.post(f"{BASE}/{campaign_id}/generate-draft")

    assert result.status_code == 422
    detail = result.json()["detail"]
    assert detail.startswith(MISSING_PREFIX)
    assert set(detail.removeprefix(MISSING_PREFIX).split(", ")) == set(REQUIRED_PRODUCT_FIELDS)
    assert fake_llm.calls == []
    assert_still_planning(client, campaign_id)


# --- 경곗값: 빈 문자열·공백만 있는 텍스트 입력 ---
# 서버는 빈 문자열을 초안 생성 단계까지 보내지 않고 입력 단계에서 422로 거절한다 (schemas.py:15-28).

@pytest.mark.parametrize("field", TEXT_FIELDS)
@pytest.mark.parametrize("blank", ["", " \n\t"])
def test_us01_blank_text_input_is_rejected_on_create(client, fake_llm, field, blank):
    assert client.post(BASE, json={**PRODUCT, field: blank}).status_code == 422
    assert client.get(BASE).json()["items"] == []
    assert fake_llm.calls == []


@pytest.mark.parametrize("field", TEXT_FIELDS)
@pytest.mark.parametrize("blank", ["", " \n\t"])
def test_us01_blank_text_input_is_rejected_on_edit(client, fake_llm, field, blank):
    campaign_id = client.post(BASE, json=PRODUCT).json()["id"]
    assert client.patch(f"{BASE}/{campaign_id}", json={field: blank}).status_code == 422
    assert client.get(f"{BASE}/{campaign_id}").json()[field] == PRODUCT[field]
    assert fake_llm.calls == []
    assert_still_planning(client, campaign_id)


# --- 경곗값: 예산 금액·기간 0 이하 ---
# 생성 시 0·-1 거절은 test_campaigns.py::test_invalid_campaign_inputs가 이미 확인한다.
# 여기서는 기획중 캠페인을 수정해 0 이하로 바꾸는 경로를 확인한다 (schemas.py:8-9, 101-102).

@pytest.mark.parametrize("field", ["initial_budget_amount", "initial_budget_days"])
@pytest.mark.parametrize("value", [0, -1])
def test_us01_non_positive_budget_is_rejected_on_edit(client, fake_llm, field, value):
    campaign_id = client.post(BASE, json=PRODUCT).json()["id"]
    assert client.patch(f"{BASE}/{campaign_id}", json={field: value}).status_code == 422
    assert client.get(f"{BASE}/{campaign_id}").json()[field] == PRODUCT[field]
    assert fake_llm.calls == []
    assert_still_planning(client, campaign_id)
