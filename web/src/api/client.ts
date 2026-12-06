import type { ExFilters, ExMonth, ExPeriod, OutlookDetail, Autopilot, AutopilotRequest, ControlCompare, ControlCompareRequest, ControlSetup, Drivers, DriversSim, DriversSimRequest, Twin, TwinForward, TwinForwardRequest, ActionCheck, ActionCheckRequest, AskAnswer, AskCatalog, AskRequest, AdviceRequest, AdviceResult, CompareRequest, CompareResult, RobustResult, DynamicRequest, DynamicResult, DynSetup, ExpertsRequest, ExpertsResult, ImpactRequest, ImpactResult, Late, LateCheckRequest, LateCheckResult, Overview, Performance, Predictive, Status, WhatIfPortfolio, WhatIfProduct, WhatIfReport, WhatIfRequest, WhatIfResult, WhatIfSetup } from "./types";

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
    throw new ApiError("network", "Cannot reach the CostTwin API.");
  }
  if (res.status >= 500) {
    // The API answers 503 "preparing" or 500 "failed" with a Status body. Anything else
    // (for example the dev proxy failing because the API is not running) means it is unreachable.
    const status = await readStatus(res);
    if (status?.state === "preparing") throw new ApiError("preparing", "The data is still being prepared.");
    if (status?.state === "failed") throw new ApiError("failed", status.detail ?? "The API could not prepare the data.");
    throw new ApiError("network", "Cannot reach the CostTwin API.");
  }
  if (!res.ok) {
    const detail = await readDetail(res);
    throw new ApiError("http", detail ?? `Unexpected response from the API (HTTP ${res.status}).`);
  }
  return (await res.json()) as T;
}

const getJson = <T,>(url: string) => request<T>(url);
const postJson = <T,>(url: string, body: unknown) => request<T>(url, { method: "POST", body });

/** "?as_of=YYYY-MM" for a twin-clock month; nothing for the latest view. */
const asOfQuery = (asOf?: string | null) => (asOf ? `?as_of=${encodeURIComponent(asOf)}` : "");
export const fetchOverview = (asOf?: string | null) => getJson<Overview>(`/api/overview${asOfQuery(asOf)}`);
export const fetchTwin = (asOf?: string | null) => getJson<Twin>(`/api/twin${asOfQuery(asOf)}`);
export const runForward = (req: TwinForwardRequest) => postJson<TwinForward>("/api/twin/forward", req);
/** A Business Performance slice; empty fields mean everything. */
export type SliceSel = { category?: string | null; customer_state?: string | null; seller_state?: string | null };
export const sliceQuery = (s: SliceSel | undefined, first: boolean) => {
  const q = Object.entries(s ?? {}).filter(([, v]) => v).map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&");
  return q ? `${first ? "?" : "&"}${q}` : "";
};
export const fetchDrivers = (asOf?: string | null, slice?: SliceSel) =>
  getJson<Drivers>(`/api/performance/drivers${asOfQuery(asOf)}${sliceQuery(slice, !asOf)}`);
export const fetchExploreMonth = (month: string, asOf?: string | null) =>
  getJson<ExMonth>(`/api/explore/month?month=${month}${asOf ? `&as_of=${encodeURIComponent(asOf)}` : ""}`);
export const fetchExplorePeriod = (start: string, end: string, asOf?: string | null) =>
  getJson<ExPeriod>(`/api/explore/period?start=${start}&end=${end}${asOf ? `&as_of=${encodeURIComponent(asOf)}` : ""}`);
export const fetchExploreFilters = () => getJson<ExFilters>("/api/explore/filters");
export const runDriversSim = (req: DriversSimRequest) => postJson<DriversSim>("/api/performance/drivers-sim", req);
export const fetchOutlookDetail = (asOf?: string | null) => getJson<OutlookDetail>(`/api/predictive/outlook${asOfQuery(asOf)}`);
export const fetchControlSetup = (rule: string) => getJson<ControlSetup>(`/api/control/setup?rule=${encodeURIComponent(rule)}`);
export const runControlCompare = (req: ControlCompareRequest) => postJson<ControlCompare>("/api/control/compare", req);
export const runAutopilot = (req: AutopilotRequest) => postJson<Autopilot>("/api/control/autopilot", req);
export const checkAction = (req: ActionCheckRequest) => postJson<ActionCheck>("/api/twin/action-check", req);
export const fetchPerformance = (slice?: SliceSel) => getJson<Performance>(`/api/performance${sliceQuery(slice, true)}`);
export const fetchPredictive = () => getJson<Predictive>("/api/predictive");
export const fetchLate = () => getJson<Late>("/api/predictive/late");
export const runLateCheck = (req: LateCheckRequest) => postJson<LateCheckResult>("/api/predictive/late-check", req);
export const fetchAskCatalog = () => getJson<AskCatalog>("/api/ask");
export const askTwin = (req: AskRequest) => postJson<AskAnswer>("/api/ask", req);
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
