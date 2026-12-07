"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

export const CAMPAIGN_POLL_MS = 10_000;

export function QueryProvider({ children }: { children: ReactNode }) {
  const [client] = useState(() => new QueryClient({
    defaultOptions: {
      mutations: { networkMode: "always" },
      queries: {
        retry: false,
        staleTime: CAMPAIGN_POLL_MS,
        refetchInterval: CAMPAIGN_POLL_MS,
        refetchIntervalInBackground: false,
        refetchOnWindowFocus: "always",
        refetchOnReconnect: "always",
      },
    },
  }));
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
