import type { QueryClient } from "@tanstack/react-query";

export const campaignKeys = {
  summaries: ["campaigns", "summaries"] as const,
  performanceList: ["campaigns", "summaries", "performance"] as const,
  reference: ["campaigns", "reference"] as const,
  entity: (id: string | null) => ["campaigns", "by-id", id] as const,
  detail: (id: string) => [...campaignKeys.entity(id), "detail"] as const,
  publishing: (id: string) => [...campaignKeys.entity(id), "publishing"] as const,
  change: (id: string | null) => [...campaignKeys.entity(id), "change"] as const,
};

export function refreshCampaignViews(client: QueryClient, otherView: ReturnType<typeof campaignKeys.detail> | ReturnType<typeof campaignKeys.publishing>) {
  void client.invalidateQueries({ queryKey: campaignKeys.summaries });
  void client.invalidateQueries({ queryKey: otherView });
}
