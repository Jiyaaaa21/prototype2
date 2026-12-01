import { useQuery } from "@tanstack/react-query";
import { ApiError, fetchOverview } from "./client";
import type { Overview } from "./types";

export const PREPARING_POLL_MS = 1500;

/** The Overview. While the API is still preparing it, poll until it is ready. */
export function useOverview() {
  return useQuery<Overview, ApiError>({
    queryKey: ["overview"],
    queryFn: fetchOverview,
    retry: false,
    staleTime: 60_000,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}
