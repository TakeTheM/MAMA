"use client";

import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useRef, useState, type ReactNode } from "react";
import { campaignKeys, refreshCampaignViews } from "@/lib/campaign-query";
import { CAMPAIGN_POLL_MS, QueryProvider } from "@/lib/query-provider";
import { createHttpCampaignApi } from "./http-api";
import { type Campaign, type CampaignApi, ApiError } from "./model";

// 실제 화면은 FastAPI(/api/v1/campaigns)를 부른다. 테스트는 CampaignApiProvider로 mock을 넣는다.
let httpApi: CampaignApi | null = null;
function defaultApi() {
  httpApi ??= createHttpCampaignApi();
  return httpApi;
}

const ApiContext = createContext<CampaignApi | null>(null);
/** 다른 구현(테스트용 mock 등)을 넣을 때 쓴다. */
export function CampaignApiProvider({ api, children }: { api: CampaignApi; children: ReactNode }) {
  return <QueryProvider><ApiContext.Provider value={api}>{children}</ApiContext.Provider></QueryProvider>;
}
export function useCampaignApi(): CampaignApi {
  return useContext(ApiContext) ?? defaultApi();
}

export function asApiError(value: unknown) {
  return value instanceof ApiError ? value : new ApiError("network", "요청을 처리하지 못했습니다. 다시 시도해 주세요.");
}

/** 검수 진행 중에는 일반 캠페인보다 자주 결과를 확인한다. */
export const REVIEW_POLL_MS = 3_000;

export function useCampaign(id: string) {
  const api = useCampaignApi();
  const client = useQueryClient();
  const queryKey = campaignKeys.detail(id);
  const mutationKey = campaignKeys.change(id);
  const changing = useIsMutating({ mutationKey }) > 0;
  const query = useQuery({
    queryKey,
    queryFn: () => api.getCampaign(id),
    enabled: !changing,
    refetchInterval: (query) => query.state.data?.reviewPending ? REVIEW_POLL_MS : CAMPAIGN_POLL_MS,
  });
  const [notice, setNotice] = useState("");
  const lock = useRef(false);
  const change = useMutation({
    mutationKey,
    mutationFn: (request: (api: CampaignApi) => Promise<Campaign>) => request(api),
    onMutate: () => client.cancelQueries({ queryKey: campaignKeys.entity(id) }),
    onSuccess: (next) => {
      client.setQueryData(queryKey, next);
      refreshCampaignViews(client, campaignKeys.publishing(id));
      if (next.status === "성과 평가 완료") void client.invalidateQueries({ queryKey: campaignKeys.reference });
    },
    onError: () => {
      refreshCampaignViews(client, campaignKeys.publishing(id));
      // 검수 실패처럼 오류 응답과 함께 서버 상태가 바뀌기도 한다.
      void client.invalidateQueries({ queryKey });
    },
  });

  async function run(request: (api: CampaignApi) => Promise<Campaign>, success?: string) {
    if (lock.current || changing) return null;
    lock.current = true;
    setNotice("");
    try {
      const next = await change.mutateAsync(request);
      if (success) setNotice(success);
      return next;
    } catch {
      return null;
    } finally {
      lock.current = false;
    }
  }

  const queryError = query.error ? asApiError(query.error) : null;
  const offline = !query.data && query.fetchStatus === "paused";
  const loadError = offline ? new ApiError("network", "인터넷 연결을 확인해 주세요.") : queryError && (
    ["unauthorized", "forbidden", "not_found"].includes(queryError.code) || (!query.data && !query.isFetching)
  ) ? queryError : null;
  return {
    campaign: query.data ?? null, loadError,
    error: change.error ? asApiError(change.error) : null,
    pending: change.isPending, notice, run,
    reload: async () => { await query.refetch(); },
  };
}
