"""US-03 인수 조건 (근거 자료) 한 줄을 옮긴 테스트.

인수 조건(docs/requirements/backlog.md US-03):
  "(근거 자료) 서버의 허용 목록에 없는 링크는 표시하지 않는다.
   기사 자동 수집·RAG는 구현 범위 밖이며 자료·업종 확장은 고객 확인 뒤 정한다."

이미 있는 것: 허용 목록 밖 링크(https://example.invalid)는 None
  (tests/test_workflow.py test_review_findings_warn_and_allow_approval).
여기서 더하는 경곗값:
  1) 허용 목록(app/llm.py REVIEW_EVIDENCE)의 링크는 그 규칙의 finding에서 그대로 남는다.
  2) 다른 규칙 번호에 허용된 링크는 지운다(규칙별 허용 목록).
  3) 허용 링크와 한 글자·한 조각 다른 URL은 지운다.

비교 방식 근거: app/reviews.py:25
  `if finding.evidence_url not in REVIEW_EVIDENCE[finding.rule]:` -> evidence_url=None
  REVIEW_EVIDENCE 값은 문자열 tuple(app/llm.py:11-19)이므로 해당 규칙의 tuple에 대한
  정확한 문자열 일치(==)다. URL 정규화(끝 슬래시·쿼리·대소문자·퍼센트 인코딩)는 하지 않는다.
  ReviewFinding.evidence_url은 `str | None`(app/schemas.py:183)이라 pydantic도 URL을 정규화하지 않는다.

"표시하지 않는다"는 응답의 finding.evidence_url이 None인 것으로 확인한다
  (기존 test_workflow.py:102와 같은 기대값). finding 자체는 남는다(경고는 유지).
"""
import pytest

from app.llm import LLMClient, REVIEW_EVIDENCE
from test_campaigns import BASE, CAMPAIGN

pytestmark = pytest.mark.mysql

# CAMPAIGN은 채널 없는 기존 문자열 캠페인이다. 기획중에서 본문 없이 검수 요청하면
# texts={"legacy": content}로 검수한다(app/reviews.py:63-66, backlog US-02 호환 경로).
# content "오늘 구운 빵 🍞 #광고"에는 서버 고정 표현(FIXED_PHRASES)이 없어 추가 finding이 생기지 않는다.
QUOTE = "오늘 구운 빵"
assert CAMPAIGN["content"].startswith(QUOTE)

ALLOWED = [(rule, url) for rule, urls in REVIEW_EVIDENCE.items() for url in urls]

R1_URL = REVIEW_EVIDENCE["R1"][0]
R3_URL = REVIEW_EVIDENCE["R3"][0]
R4_URL = REVIEW_EVIDENCE["R4"][0]


def create(client):
    response = client.post(BASE, json=CAMPAIGN)
    assert response.status_code == 201
    return f"{BASE}/{response.json()['id']}"


def review_with(client, monkeypatch, rule, evidence_url):
    """LLM이 finding 1개(rule, evidence_url)를 돌려준다고 두고 검수를 요청한다."""
    path = create(client)

    def review(self, task, payload, output_type):
        assert task == "review"
        assert payload["texts"] == {"legacy": CAMPAIGN["content"]}
        return output_type(findings=[{
            "channel": "legacy", "start": 0, "end": len(QUOTE), "quote": QUOTE, "rule": rule,
            "reason": "검토 필요", "evidence_url": evidence_url, "suggestion": "표현을 확인해 주세요",
        }])

    with monkeypatch.context() as scoped:
        scoped.setattr(LLMClient, "complete", review)
        response = client.post(path + "/request-review")
    assert response.status_code == 200
    findings = response.json()["review"]["findings"]
    assert [(item["rule"], item["quote"]) for item in findings] == [(rule, QUOTE)]
    # 화면은 다시 조회한 캠페인으로도 표시하므로 저장된 값도 같은지 확인한다.
    stored = client.get(path).json()["review"]["findings"]
    assert stored[0]["evidence_url"] == findings[0]["evidence_url"]
    return findings[0]["evidence_url"]


# 1) 허용 목록에 있는 링크는 같은 규칙 finding에서 그대로 남는다.
@pytest.mark.parametrize("rule,url", ALLOWED)
def test_us03_evidence_allowed_link_for_same_rule_is_kept(client, monkeypatch, rule, url):
    assert review_with(client, monkeypatch, rule, url) == url


# 2) 다른 규칙에 허용된 링크는 지운다. R5는 허용 목록이 비어 있어(app/llm.py:18) 어떤 링크도 남지 않는다.
@pytest.mark.parametrize("rule,url", [
    ("R1", R3_URL),
    ("R3", R1_URL),
    ("R3", R4_URL),
    ("R4", R3_URL),
    ("R5", R1_URL),
])
def test_us03_evidence_link_allowed_for_other_rule_is_hidden(client, monkeypatch, rule, url):
    assert review_with(client, monkeypatch, rule, url) is None


# 3) 허용 링크와 조금 다른 URL은 정확히 일치하지 않으므로 지운다(app/reviews.py:25).
@pytest.mark.parametrize("variant", [
    R3_URL + "/",               # 끝에 슬래시 한 글자
    R3_URL + "?a=1",            # 쿼리 추가
    R3_URL + "#본문",            # 프래그먼트 추가
    R3_URL.replace("https://", "http://", 1),  # 스킴 한 글자 차이
    R3_URL[:-1],                # 끝 한 글자 누락
])
def test_us03_evidence_near_miss_of_allowed_link_is_hidden(client, monkeypatch, variant):
    assert variant != R3_URL
    assert review_with(client, monkeypatch, "R3", variant) is None
