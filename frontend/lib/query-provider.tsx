"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

export const CAMPAIGN_POLL_MS = 60_000;

export function QueryProvider({ children }: { children: ReactNode }) {
  const [client] = useState(() => new QueryClient({
    defaultOptions: {
      mutations: { networkMode: "always" },
      queries: {
        retry: false,
        staleTime: 30_000,
        refetchInterval: CAMPAIGN_POLL_MS,
        refetchIntervalInBackground: false,
        refetchOnWindowFocus: "always",
        refetchOnReconnect: "always",
      },
    },
  }));
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
