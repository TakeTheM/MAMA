import { focusManager, onlineManager } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { CampaignApiProvider } from "../features/campaigns/api-context";
import { CampaignListScreen, PerformanceListScreen } from "../features/campaigns/list/campaign-list";
import { createMockCampaignApi } from "../features/campaigns/mock-api";

import { CAMPAIGN_POLL_MS } from "../lib/query-provider";

afterEach(cleanup);

test("캠페인 목록은 상태 요약과 다음 할 일을 보여 주고 상태로 거른다", async () => {
  render(<CampaignApiProvider api={createMockCampaignApi({ delay: 0 })}><CampaignListScreen /></CampaignApiProvider>);
  expect(screen.getByRole("heading", { name: "캠페인" })).toBeDefined();
  const table = await screen.findByRole("table");
  expect(within(table).getAllByRole("row")).toHaveLength(9);
  expect(screen.getByText("경고 2개 확인하고 승인")).toBeDefined();
  expect(screen.getByRole("link", { name: "제철 사과 선물세트" }).getAttribute("href")).toBe("/campaigns/d/publishing/schedule");
  expect(screen.getByRole("link", { name: "수제 쿠키 박스" }).getAttribute("href")).toBe("/campaigns/f/performance");
  fireEvent.click(screen.getByRole("button", { name: "조치 필요 1" }));
  expect(within(screen.getByRole("table")).getAllByRole("row")).toHaveLength(2);
  expect(screen.getByRole("button", { name: "조치 필요 1" }).getAttribute("aria-pressed")).toBe("true");
});

test("목록을 못 불러오면 다시 시도할 수 있다", async () => {
  render(<CampaignApiProvider api={createMockCampaignApi({ delay: 0, failNext: "load" })}><CampaignListScreen /></CampaignApiProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "다시 시도" }));
  expect(await screen.findByRole("table")).toBeDefined();
});

test("오프라인에서는 연결 안내를 보여 주고 재연결하면 목록을 읽는다", async () => {
  onlineManager.setOnline(false);
  try {
    const api = createMockCampaignApi({ delay: 0 });
    const list = vi.spyOn(api, "listCampaigns");
    render(<CampaignApiProvider api={api}><CampaignListScreen /></CampaignApiProvider>);
    expect(await screen.findByText("인터넷 연결을 확인해 주세요.")).toBeDefined();
    expect(screen.getByRole("button", { name: "다시 시도" })).toBeDefined();
    expect(list).not.toHaveBeenCalled();

    act(() => onlineManager.setOnline(true));
    expect(await screen.findByRole("table")).toBeDefined();
    expect(list).toHaveBeenCalledOnce();
  } finally {
    cleanup();
    onlineManager.setOnline(true);
  }
});

test("성과 기록은 끝난 광고만 ROAS와 함께 보여 준다", async () => {
  render(<CampaignApiProvider api={createMockCampaignApi({ delay: 0 })}><PerformanceListScreen /></CampaignApiProvider>);
  const table = await screen.findByRole("table");
  expect(within(table).getAllByRole("row")).toHaveLength(3);
  expect(screen.getByText("312%")).toBeDefined();
  expect(screen.getByText("성과 숫자 입력")).toBeDefined();
});

test("요약 칸을 누르면 같은 조건으로 거르고, 고른 필터는 주소에 남아 돌아와도 유지된다", async () => {
  window.history.replaceState(null, "", "/");
  const api = createMockCampaignApi({ delay: 0 });
  const view = render(<CampaignApiProvider api={api}><CampaignListScreen /></CampaignApiProvider>);
  await screen.findByRole("table");
  fireEvent.click(screen.getByRole("button", { name: /^성과 입력 대기 \d+개 보기$/ }));
  expect(window.location.search).toBe("?filter=waiting");
  const pill = screen.getByRole("button", { name: /^성과 입력 대기 \d+$/ });
  expect(pill.getAttribute("aria-pressed")).toBe("true");
  view.unmount();
  render(<CampaignApiProvider api={api}><CampaignListScreen /></CampaignApiProvider>);
  await screen.findByText(/성과 숫자 입력|이 조건에 맞는 캠페인이 없어요/);
  expect(screen.getByRole("button", { name: /^성과 입력 대기 \d+$/ }).getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: /^전체 \d+$/ }));
  expect(window.location.search).toBe("");
});

test("목록은 열린 탭에서 주기적으로 갱신하고 탭에 돌아오면 바로 다시 읽는다", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  focusManager.setFocused(true);
  try {
    const api = createMockCampaignApi({ delay: 0 });
    const items = await api.listCampaigns();
    const list = vi.spyOn(api, "listCampaigns");
    list.mockResolvedValueOnce(items);
    render(<CampaignApiProvider api={api}><CampaignListScreen /></CampaignApiProvider>);
    await screen.findByRole("table");

    list.mockResolvedValueOnce(items.map((item, index) => index === 0 ? { ...item, name: "자동 갱신 캠페인" } : item));
    await act(() => vi.advanceTimersByTimeAsync(CAMPAIGN_POLL_MS));
    expect(await screen.findByRole("link", { name: "자동 갱신 캠페인" })).toBeDefined();

    focusManager.setFocused(false);
    const before = list.mock.calls.length;
    await act(() => vi.advanceTimersByTimeAsync(CAMPAIGN_POLL_MS));
    expect(list).toHaveBeenCalledTimes(before);
    await act(async () => { focusManager.setFocused(true); });
    expect(await screen.findByRole("link", { name: items[0].name })).toBeDefined();
  } finally {
    cleanup();
    focusManager.setFocused(undefined);
    vi.useRealTimers();
  }
});
