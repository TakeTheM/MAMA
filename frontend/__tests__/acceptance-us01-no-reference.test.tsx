// US-01 인수 조건 (정상, 피드백 루프) 중 프론트 화면 부분:
// "초안 화면에 참고한 캠페인을 표시한다. 없으면 참고 없이 만들고 아무것도 표시하지 않는다."
// 참고 캠페인이 있을 때의 표시는 draft-screen.test.tsx 첫 테스트가 확인한다. 여기서는 없을 때만 다룬다.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { CampaignApiProvider } from "../features/campaigns/api-context";
import { DraftScreen } from "../features/campaigns/draft/draft-screen";
import { createMockCampaignApi } from "../features/campaigns/mock-api";
import type { CampaignApi } from "../features/campaigns/model";

const { push } = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }) }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });

/** mock api의 캠페인 조회를 감싸 reference(참고 캠페인)를 비운 캠페인을 돌려준다. */
function apiWithoutReference(): CampaignApi {
  const api = createMockCampaignApi({ delay: 0 });
  return {
    ...api,
    async getCampaign(id) {
      const campaign = await api.getCampaign(id);
      return { ...campaign, reference: undefined };
    },
  };
}

test("US-01 참고 캠페인이 없는 초안이면 초안 화면에 참고한 캠페인을 표시하지 않는다", async () => {
  render(<CampaignApiProvider api={apiWithoutReference()}><DraftScreen campaignId="c" /></CampaignApiProvider>);
  // 초안 편집 화면이 실제로 그려졌는지 먼저 확인한다(로딩 중이라 비어 있는 것과 구분).
  expect(await screen.findByLabelText("캡션")).toBeDefined();
  expect(screen.getByRole("tab", { name: /인스타그램/ })).toBeDefined();
  expect(screen.queryByText(/참고한 캠페인/)).toBeNull();
});
