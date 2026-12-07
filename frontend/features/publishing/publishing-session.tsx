"use client";

import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useRef, useState, type ReactNode } from "react";
import { campaignKeys, refreshCampaignViews } from "@/lib/campaign-query";
import { QueryProvider } from "@/lib/query-provider";
import { type Campaign, type Mutation, type PublishingAdapter, PublishingError } from "./model";
import { createHttpPublishingAdapter } from "./http-adapter";
import { createMockAdapter, type Scenario } from "./mock-adapter";

type Session = {
  campaignId: string;
  campaign: Campaign | null;
  loadError: PublishingError | null;
  error: PublishingError | null;
  pending: boolean;
  notice: string;
  warning: string;
  reload: () => void;
  mutate: (command: Mutation) => Promise<boolean>;
};
const SessionContext = createContext<Session | null>(null);
const DemoContext = createContext<{ scenario: Scenario; changeScenario: (value: Scenario) => void } | null>(null);

/**
 * 게시 화면 데이터. 기본은 FastAPI를 부르고, adapter를 넣으면(테스트) 그것을 쓴다.
 * demo를 켜면 시나리오를 바꿔 볼 수 있는 mock으로 움직인다.
 */
export function PublishingProvider({ campaignId, children, adapter, demo = false }: {
  campaignId: string; children: ReactNode; adapter?: PublishingAdapter; demo?: boolean;
}) {
  const [scenario, setScenario] = useState<Scenario>("approved");
  const [http] = useState(() => (adapter || demo ? null : createHttpPublishingAdapter()));
  const source = adapter ?? http ?? undefined;
  const session = <SessionProvider key={`${campaignId}:${scenario}`} campaignId={campaignId} scenario={scenario} adapter={source}>
    {children}
  </SessionProvider>;
  return <DemoContext.Provider value={demo && !adapter ? { scenario, changeScenario: setScenario } : null}>
    {adapter || demo ? <QueryProvider key={`${campaignId}:${scenario}`}>{session}</QueryProvider> : session}
  </DemoContext.Provider>;
}

function SessionProvider({ campaignId, scenario, adapter, children }: {
  campaignId: string; scenario: Scenario; adapter?: PublishingAdapter; children: ReactNode;
}) {
  const [source] = useState(() => adapter ?? createMockAdapter({ scenario }));
  const client = useQueryClient();
  const queryKey = campaignKeys.publishing(campaignId);
  const mutationKey = campaignKeys.change(campaignId);
  const changing = useIsMutating({ mutationKey }) > 0;
  const query = useQuery({ queryKey, queryFn: () => source.getCampaign(campaignId), enabled: !changing });
  const lock = useRef(false);
  const change = useMutation({
    mutationKey,
    mutationFn: (command: Mutation) => source.mutate(campaignId, command),
    onMutate: () => client.cancelQueries({ queryKey: campaignKeys.entity(campaignId) }),
    onSuccess: (result) => {
      client.setQueryData(queryKey, result.campaign);
      refreshCampaignViews(client, campaignKeys.detail(campaignId));
    },
    onError: () => {
      refreshCampaignViews(client, campaignKeys.detail(campaignId));
      void client.invalidateQueries({ queryKey });
    },
  });

  async function mutate(command: Mutation) {
    if (lock.current || changing) return false;
    lock.current = true;
    try {
      await change.mutateAsync(command);
      return true;
    } catch {
      return false;
    } finally {
      lock.current = false;
    }
  }

  const queryError = query.error ? asError(query.error) : null;
  const offline = !query.data && query.fetchStatus === "paused";
  const loadError = offline ? new PublishingError("network", "인터넷 연결을 확인해 주세요.") : queryError && (
    ["unauthorized", "forbidden", "not_found"].includes(queryError.code) || (!query.data && !query.isFetching)
  ) ? queryError : null;
  return <SessionContext.Provider value={{
    campaignId, campaign: query.data ?? null, loadError, mutate,
    error: change.error ? asError(change.error) : null, pending: change.isPending,
    notice: change.data ? `${change.data.campaign.status} 상태로 기록했습니다.` : "",
    warning: change.data?.warning ?? "",
    reload: () => { void query.refetch(); },
  }}>{children}</SessionContext.Provider>;
}

export function usePublishingSession() {
  const session = useContext(SessionContext);
  if (!session) throw new Error("PublishingProvider is required");
  return session;
}
export function useDemoScenario() { return useContext(DemoContext); }
function asError(value: unknown) {
  return value instanceof PublishingError ? value : new PublishingError("network", "요청을 처리하지 못했습니다. 다시 시도해 주세요.");
}
