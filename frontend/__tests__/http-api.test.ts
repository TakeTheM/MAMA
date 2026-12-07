import { afterEach, expect, test, vi } from "vitest";
import { type CampaignOut, createHttpCampaignApi, toCampaign } from "../features/campaigns/http-api";
import { createHttpPublishingAdapter } from "../features/publishing/http-adapter";
import { apiFetch } from "../lib/api/http";
import { navigation } from "../lib/api/login-path";
import { authSession } from "../lib/supabase/browser";

// backend/app/schemas.py CampaignOut 모양
function campaignOut(overrides: Partial<CampaignOut> = {}): CampaignOut {
  return {
    id: 7, owner_id: 1, content: "국산 귀리로 구운 그래놀라",
    product_name: "수제 그래놀라", product_description: "국산 귀리로 구운 그래놀라", product_category: "식품", product_price: 12900,
    goal: "구매 늘리기", target_audience: null, channels: ["instagram", "x"],
    drafts: { instagram: { caption: "100% 효과 그래놀라", hashtags: ["#그래놀라"] }, x: { caption: "[광고] 그래놀라", hashtags: ["#광고"] } },
    reference_campaign_id: null, revision: 3, status: "검수 대기",
    initial_budget_amount: 70000, initial_budget_days: 7, scheduled_at: null, budget_amount: null, budget_days: null,
    published_at: null, ended_at: null, created_at: "2026-11-01T00:00:00Z", updated_at: "2026-11-02T00:00:00Z",
    allowed_actions: ["approve", "request-review"], warnings: [], rejection_reason: null,
    review: { status: "passed", findings: [{ channel: "instagram", start: 0, end: 6, quote: "100% 효과", rule: "R3", reason: "효과를 단정하는 표현입니다.", evidence_url: "https://www.law.go.kr/법령/표시ㆍ광고의공정화에관한법률/제3조", suggestion: "효과를 단정하지 말고 확인할 수 있는 특징을 써 주세요", replacement: "꼼꼼하게 만든" }] },
    ...overrides,
  };
}
const json = (status: number, body: unknown) => new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
type Handler = (url: string, init: RequestInit) => Response | Promise<Response>;
let calls: { url: string; init: RequestInit }[] = [];
function stub(handler: Handler) {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => { calls.push({ url, init }); return handler(url, init); }));
}
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

test("로그인했으면 Supabase access token을 Authorization 헤더로 붙인다", async () => {
  vi.spyOn(authSession, "accessToken").mockResolvedValue("token-abc");
  stub(() => json(200, { items: [], total: 0 }));
  await apiFetch("/api/v1/campaigns");
  expect((calls[0].init.headers as Record<string, string>).Authorization).toBe("Bearer token-abc");
});

test("세션을 읽지 못해도 요청은 헤더 없이 보낸다(백엔드가 401로 답한다)", async () => {
  vi.spyOn(authSession, "accessToken").mockRejectedValue(new Error("storage"));
  stub(() => json(200, { items: [], total: 0 }));
  await apiFetch("/api/v1/campaigns");
  expect((calls[0].init.headers as Record<string, string>).Authorization).toBeUndefined();
});

test("로그인 세션이 없으면 인증 헤더 없이 부르고, 401이면 보던 경로를 기억해 로그인 화면으로 한 번만 보낸다", async () => {
  const go = vi.spyOn(navigation, "go").mockImplementation(() => undefined);
  navigation.redirecting = false;
  window.history.replaceState(null, "", "/campaigns/3/review?tab=x");
  stub(() => json(401, { detail: "로그인이 필요합니다" }));
  const api = createHttpCampaignApi();
  await expect(api.listCampaigns()).rejects.toMatchObject({ code: "unauthorized" });
  await expect(api.getCampaign("3")).rejects.toMatchObject({ code: "unauthorized" });
  expect((calls[0].init.headers as Record<string, string>).Authorization).toBeUndefined();
  expect(go).toHaveBeenCalledOnce();
  expect(go).toHaveBeenCalledWith("/login?next=%2Fcampaigns%2F3%2Freview%3Ftab%3Dx");
  go.mockRestore();
  navigation.redirecting = false;
  window.history.replaceState(null, "", "/");
});

test("일반 목록은 성과를 따로 요청하지 않고 참고 캠페인은 최근 평가 완료 건의 성과만 조회한다", async () => {
  const older = campaignOut({ id: 7, status: "성과 평가 완료" });
  const latest = campaignOut({ id: 8, status: "성과 평가 완료", updated_at: "2026-12-03T00:00:00Z" });
  stub((url) => url.endsWith("/performance") ? json(200, { roas: 2.58 }) : json(200, { items: [older, latest] }));
  const api = createHttpCampaignApi();

  expect((await api.listCampaigns(false)).map((item) => item.id)).toEqual(["8", "7"]);
  expect(calls.map(({ url }) => url)).toEqual(["/api/v1/campaigns?limit=100"]);
  await expect(api.getLatestEvaluated()).resolves.toMatchObject({ id: "8", roas: 258 });
  expect(calls.slice(1).map(({ url }) => url)).toEqual(["/api/v1/campaigns?limit=100", "/api/v1/campaigns/8/performance"]);
});

test("응답을 화면 모델로 옮긴다: 채널 이름, 경고, 승인 가능, 기록", () => {
  const campaign = toCampaign(campaignOut(), {
    history: [
      { id: 1, previous_status: null, next_status: "기획중", changed_by: 1, recorded_at: "2026-11-01T00:00:00Z", snapshot: {} },
      { id: 2, previous_status: "기획중", next_status: "초안 생성됨", changed_by: 1, recorded_at: "2026-11-01T01:00:00Z", snapshot: {} },
    ],
  });
  expect(campaign.plan.channels).toEqual(["인스타그램", "X"]);
  expect(campaign.drafts.인스타그램?.caption).toBe("100% 효과 그래놀라");
  expect(campaign.findings[0]).toMatchObject({ channel: "인스타그램", rule: "R3", ruleLabel: "거짓·과장", quote: "100% 효과", replacement: "꼼꼼하게 만든", suggestion: "효과를 단정하지 말고 확인할 수 있는 특징을 써 주세요" });
  expect(campaign.canApprove).toBe(true);
  expect(campaign.allowedActions).toEqual(expect.arrayContaining(["approve", "request-review"]));
  expect(campaign.history).toEqual([{ from: "기획중", to: "초안 생성됨", at: "2026-11-01T01:00:00Z", actor: "사장님" }]);
  expect(toCampaign(campaignOut({ review: { status: "failed", findings: [] }, allowed_actions: ["request-review"] })).reviewError).toBeDefined();
});

test("새 캠페인 초안: 만든 뒤 초안을 요청하고, 초안이 실패하면 만든 id를 알려 준다", async () => {
  stub((url, init) => {
    if (url === "/api/v1/campaigns" && init.method === "POST") return json(201, campaignOut({ status: "기획중", allowed_actions: ["edit", "cancel"], review: null }));
    if (url.endsWith("/generate-draft")) return json(503, { detail: "LLM_API_KEY, LLM_BASE_URL, LLM_MODEL을 설정해 주세요" });
    return json(404, { detail: "없음" });
  });
  const api = createHttpCampaignApi();
  const plan = { productName: "수제 그래놀라", productDescription: "국산 귀리", price: "12,900", category: "식품" as const, goal: "구매 늘리기" as const, channels: ["인스타그램" as const], budgetAmount: "70000", budgetDays: "7" };
  await expect(api.generateDraft(null, plan)).rejects.toMatchObject({ code: "llm", campaignId: "7" });
  expect(JSON.parse(calls[0].init.body as string)).toMatchObject({ product_name: "수제 그래놀라", product_price: 12900, channels: ["instagram"], initial_budget_amount: 70000, initial_budget_days: 7, content: "국산 귀리" });
});

test("기존 기획에서 카테고리와 목표를 해제하면 저장 후에도 비어 있다", async () => {
  const original = campaignOut({ status: "기획중", review: null });
  const saved = { ...original, product_category: null, goal: null };
  stub((url) => url.endsWith("/history") ? json(200, []) : json(200, saved));
  const api = createHttpCampaignApi();

  const result = await api.savePlan("7", { ...toCampaign(original).plan, category: "", goal: "" });

  expect(calls[0].init.method).toBe("PATCH");
  expect(JSON.parse(calls[0].init.body as string)).toMatchObject({ product_category: null, goal: null });
  expect(result.plan).toMatchObject({ category: "", goal: "" });
});

test("422 검사 오류를 입력칸 이름과 한국어 문구로 바꾼다", async () => {
  stub(() => json(422, { detail: [
    { loc: ["body", "initial_budget_days"], msg: "Input should be greater than 0", type: "greater_than", input: 0, ctx: { gt: 0 } },
    { loc: ["body", "initial_budget_amount"], msg: "Input should be a valid integer", type: "int_type", input: null },
    { loc: ["body", "product_price"], msg: "Input should be a valid integer, unable to parse string as an integer", type: "int_parsing", input: "abc" },
    { loc: ["body", "product_name"], msg: "Value error, 상품명을 입력해 주세요", type: "value_error", input: "" },
    { loc: ["body", "goal"], msg: "Input should be 'a' or 'b'", type: "something_new", input: "x" },
  ] }));
  const api = createHttpCampaignApi();
  const plan = { productName: "", productDescription: "b", price: "abc", category: "식품" as const, goal: "구매 늘리기" as const, channels: [], budgetAmount: "", budgetDays: "0" };
  await expect(api.savePlan(null, plan)).rejects.toMatchObject({ code: "validation", fields: {
    budgetDays: "0보다 큰 숫자를 입력해 주세요",
    budgetAmount: "입력해 주세요",
    price: "숫자만 입력해 주세요",
    productName: "상품명을 입력해 주세요",
    goal: "값을 확인해 주세요",
  } });
});

test("게시 화면: 예약 요청 본문과 24시간 경고, 반려 후 다시 고치기 연결", async () => {
  const scheduled = campaignOut({ status: "게시 예약됨", allowed_actions: ["publish", "reject", "cancel"], scheduled_at: "2026-11-10T01:00:00Z", budget_amount: 50000, budget_days: 5, warnings: ["플랫폼 심사에 24시간 여유가 없습니다"], review: null });
  stub((url) => {
    if (url.endsWith("/schedule")) return json(200, scheduled);
    if (url.endsWith("/history")) return json(200, []);
    if (url.endsWith("/request-revision")) return json(409, { detail: "현재 상태에서는 요청한 작업을 할 수 없습니다" });
    return json(200, scheduled);
  });
  const adapter = createHttpPublishingAdapter();
  const result = await adapter.mutate("7", { action: "schedule", schedule: { scheduledAt: "2026-11-10T01:00:00.000Z", amount: 50000, days: 5 } });
  expect(JSON.parse(calls[0].init.body as string)).toEqual({ scheduled_at: "2026-11-10T01:00:00.000Z", budget_amount: 50000, budget_days: 5 });
  expect(result.warning).toBe("플랫폼 심사에 24시간 여유가 없습니다");
  expect(result.campaign.allowedActions).toEqual(["publish", "reject", "cancel"]);
  await expect(adapter.mutate("7", { action: "revise" })).rejects.toMatchObject({ code: "conflict" });
  expect(calls.at(-1)?.url).toBe("/api/v1/campaigns/7/request-revision");
});

test("서버 오류(500)는 연결 실패와 구분해 상태 코드와 함께 알려 준다", async () => {
  stub(() => new Response("Internal Server Error", { status: 500 }));
  await expect(apiFetch("/api/v1/campaigns", { method: "POST", body: {} })).rejects.toMatchObject({ status: 500, message: expect.stringContaining("서버에서 오류가 났어요 (500)") });
  vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("fetch failed"); }));
  await expect(apiFetch("/api/health")).rejects.toMatchObject({ status: 0, message: expect.stringContaining("연결하지 못했어요") });
});

test("기획 화면의 가격·예산도 쉼표 위치가 틀리면 숫자로 바꾸지 않고 그대로 보내 백엔드가 칸을 알려 주게 한다", async () => {
  stub(() => json(201, campaignOut({ status: "기획중" })));
  const api = createHttpCampaignApi();
  const plan = { productName: "a", productDescription: "b", price: "12,900", category: "식품" as const, goal: "구매 늘리기" as const, channels: [], budgetAmount: "50,00", budgetDays: "1,5" };
  await api.savePlan(null, plan).catch(() => undefined);
  expect(JSON.parse(calls[0].init.body as string)).toMatchObject({ product_price: 12900, initial_budget_amount: "50,00", initial_budget_days: "1,5" });
});

