import type { Overview, Performance, Status } from "./types";

export type ApiErrorKind = "network" | "preparing" | "failed" | "http";

export class ApiError extends Error {
  constructor(public kind: ApiErrorKind, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

async function readStatus(res: Response): Promise<Status | null> {
  try {
    const body = (await res.json()) as Status;
    return body && typeof body.state === "string" ? body : null;
  } catch {
    return null;
  }
}

async function getJson<T>(url: string): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, { headers: { Accept: "application/json" } });
  } catch {
    throw new ApiError("network", "Cannot reach the BizTwin API.");
  }
  if (res.status >= 500) {
    // The API answers 503 "preparing" or 500 "failed" with a Status body. Anything else
    // (for example the dev proxy failing because the API is not running) means it is unreachable.
    const status = await readStatus(res);
    if (status?.state === "preparing") throw new ApiError("preparing", "The data is still being prepared.");
    if (status?.state === "failed") throw new ApiError("failed", status.detail ?? "The API could not prepare the data.");
    throw new ApiError("network", "Cannot reach the BizTwin API.");
  }
  if (!res.ok) throw new ApiError("http", `Unexpected response from the API (HTTP ${res.status}).`);
  return (await res.json()) as T;
}

export const fetchOverview = () => getJson<Overview>("/api/overview");
export const fetchPerformance = () => getJson<Performance>("/api/performance");
