import type { AskAnswer, AskCatalog, AskRequest, PricingIdea, PricingRequest, PricingSetup, ActionsRequest, ActionsResult, ActionsSetup, AdviceRequest, AdviceResult, CompareRequest, CompareResult, RobustResult, Components, DynamicRequest, DynamicResult, DynSetup, ExpertsRequest, ExpertsResult, ImpactRequest, ImpactResult, Late, LateCheckRequest, LateCheckResult, Overview, Performance, Predictive, Status, WhatIfPortfolio, WhatIfProduct, WhatIfReport, WhatIfRequest, WhatIfResult, WhatIfSetup } from "./types";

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

/** The reason the API gave for a 4xx answer, in its own words, when it gave one. */
async function readDetail(res: Response): Promise<string | null> {
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail) && body.detail.length) {
      const first = body.detail[0] as { msg?: string; loc?: unknown[] };
      const field = Array.isArray(first.loc) ? first.loc[first.loc.length - 1] : null;
      return first.msg ? `${field ? `${String(field)}: ` : ""}${first.msg}` : null;
    }
  } catch { /* no readable body */ }
  return null;
}

async function request<T>(url: string, init?: { method: "POST"; body: unknown }): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, init
      ? { method: "POST", headers: { Accept: "application/json", "Content-Type": "application/json" }, body: JSON.stringify(init.body) }
      : { headers: { Accept: "application/json" } });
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
  if (!res.ok) {
    const detail = await readDetail(res);
    throw new ApiError("http", detail ?? `Unexpected response from the API (HTTP ${res.status}).`);
  }
  return (await res.json()) as T;
}

const getJson = <T,>(url: string) => request<T>(url);
const postJson = <T,>(url: string, body: unknown) => request<T>(url, { method: "POST", body });

export const fetchOverview = () => getJson<Overview>("/api/overview");
export const fetchPerformance = () => getJson<Performance>("/api/performance");
export const fetchComponents = () => getJson<Components>("/api/components");
export const fetchPredictive = () => getJson<Predictive>("/api/predictive");
export const fetchLate = () => getJson<Late>("/api/predictive/late");
export const runLateCheck = (req: LateCheckRequest) => postJson<LateCheckResult>("/api/predictive/late-check", req);
export const fetchActions = () => getJson<ActionsSetup>("/api/optimization/late");
export const runActions = (req: ActionsRequest) => postJson<ActionsResult>("/api/optimization/late-scenario", req);
export const fetchAskCatalog = () => getJson<AskCatalog>("/api/ask");
export const askTwin = (req: AskRequest) => postJson<AskAnswer>("/api/ask", req);
export const fetchPricing = () => getJson<PricingSetup>("/api/optimization/pricing");
export const runPricing = (req: PricingRequest) => postJson<PricingIdea>("/api/optimization/pricing-check", req);
export const fetchWhatIfSetup = () => getJson<WhatIfSetup>("/api/whatif/setup");
export const fetchWhatIfProduct = (id: string) => getJson<WhatIfProduct>(`/api/whatif/product/${encodeURIComponent(id)}`);
export const runWhatIf = (req: WhatIfRequest) => postJson<WhatIfResult>("/api/whatif/run", req);
export const runWhatIfPortfolio = (req: WhatIfRequest) => postJson<WhatIfPortfolio>("/api/whatif/portfolio", req);
export const makeWhatIfReport = (req: WhatIfRequest) => postJson<WhatIfReport>("/api/whatif/report", req);
export const fetchDynamicSetup = () => getJson<DynSetup>("/api/dynamic/setup");
export const runDynamic = (req: DynamicRequest) => postJson<DynamicResult>("/api/dynamic/run", req);
export const runImpact = (req: ImpactRequest) => postJson<ImpactResult>("/api/dynamic/impact", req);
export const runExperts = (req: ExpertsRequest) => postJson<ExpertsResult>("/api/dynamic/experts", req);
export const runAdvice = (req: AdviceRequest) => postJson<AdviceResult>("/api/dynamic/advice", req);
export const runCompare = (req: CompareRequest) => postJson<CompareResult>("/api/dynamic/compare", req);
export const runRobust = (req: AdviceRequest) => postJson<RobustResult>("/api/dynamic/robust", req);
