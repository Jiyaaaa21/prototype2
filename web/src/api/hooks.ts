import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import type { SliceSel } from "./client";
import { ApiError, fetchExploreFilters, fetchExploreMonth, fetchExplorePeriod, fetchOutlookDetail, fetchControlSetup, runControlCompare, runAutopilot, fetchTwin, runForward, checkAction, fetchDrivers, runDriversSim, askTwin, fetchAskCatalog, fetchDynamicSetup, fetchOverview, fetchLate, fetchPerformance, fetchPredictive, runLateCheck, fetchWhatIfProduct, fetchWhatIfSetup, makeWhatIfReport, runAdvice, runCompare, runRobust, runDynamic, runExperts, runImpact, runWhatIf, runWhatIfPortfolio } from "./client";
import type { ExFilters, ExMonth, ExPeriod, OutlookDetail, Autopilot, AutopilotRequest, ControlCompare, ControlCompareRequest, ControlSetup, Drivers, DriversSim, DriversSimRequest, Twin, TwinForward, TwinForwardRequest, ActionCheck, ActionCheckRequest, AskAnswer, AskCatalog, AskRequest, AdviceRequest, AdviceResult, CompareRequest, CompareResult, RobustResult, DynamicRequest, ExpertsRequest, ExpertsResult, ImpactRequest, ImpactResult, Late, LateCheckRequest, LateCheckResult, DynamicResult, DynSetup, Overview, Performance, Predictive, WhatIfPortfolio, WhatIfProduct, WhatIfReport, WhatIfRequest, WhatIfResult, WhatIfSetup } from "./types";

export const PREPARING_POLL_MS = 1500;

/** The Overview, at a twin-clock month or (null) the latest. While the API is still preparing it, poll until it is ready.
 * Moving the clock keeps the previous month on screen until the next one arrives. */
export function useOverview(asOf: string | null = null) {
  return useQuery<Overview, ApiError>({
    queryKey: asOf ? ["overview", asOf] : ["overview"],
    queryFn: () => fetchOverview(asOf),
    retry: false,
    staleTime: 60_000,
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}

/** The next six months from the twin clock month, with the owner's changes. Fast, so it follows the settings; polls while preparing. */
export function useForward(req: TwinForwardRequest) {
  return useQuery<TwinForward, ApiError>({
    queryKey: ["twin", "forward", req],
    queryFn: () => runForward(req),
    retry: false,
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}

/** What drives sales at a twin-clock month. Polls while the data is loading. */
export function useDrivers(asOf: string | null, slice?: SliceSel) {
  return useQuery<Drivers, ApiError>({
    queryKey: ["drivers", asOf ?? "latest", slice ?? {}],
    queryFn: () => fetchDrivers(asOf, slice),
    retry: false,
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}

/** The driver simulator: fast, so it follows the sliders. */
export function useDriversSim(req: DriversSimRequest) {
  return useQuery<DriversSim, ApiError>({
    queryKey: ["drivers", "sim", req],
    queryFn: () => runDriversSim(req),
    retry: false,
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
  });
}

/** One month in detail, as known at the clock month. */
export function useExploreMonth(month: string | null, asOf: string | null) {
  return useQuery<ExMonth, ApiError>({
    queryKey: ["explore", "month", month, asOf ?? "latest"],
    queryFn: () => fetchExploreMonth(month!, asOf),
    enabled: month !== null,
    retry: false,
    staleTime: 5 * 60_000,
  });
}

/** The key numbers for a chosen period against the period before it. */
export function useExplorePeriod(range: [string, string] | null, asOf: string | null) {
  return useQuery<ExPeriod, ApiError>({
    queryKey: ["explore", "period", range, asOf ?? "latest"],
    queryFn: () => fetchExplorePeriod(range![0], range![1], asOf),
    enabled: range !== null,
    retry: false,
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
  });
}

/** The categories and states a Business Performance slice can use. */
export function useExploreFilters() {
  return useQuery<ExFilters, ApiError>({
    queryKey: ["explore", "filters"],
    queryFn: fetchExploreFilters,
    retry: false,
    staleTime: Infinity,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}

/** The detailed 6-month outlook at a twin-clock month. Polls while the data is loading. */
export function useOutlookDetail(asOf: string | null) {
  return useQuery<OutlookDetail, ApiError>({
    queryKey: ["outlook", asOf ?? "latest"],
    queryFn: () => fetchOutlookDetail(asOf),
    retry: false,
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}

/** PI Control: the family with its tuned gains. Polls while the data is loading. */
export function useControlSetup(rule: string) {
  return useQuery<ControlSetup, ApiError>({
    queryKey: ["control", "setup", rule],
    queryFn: () => fetchControlSetup(rule),
    retry: false,
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}

/** Every variant on the same target step and shock. Fast, so it follows the settings. */
export function useControlCompare(req: ControlCompareRequest) {
  return useQuery<ControlCompare, ApiError>({
    queryKey: ["control", "compare", req],
    queryFn: () => runControlCompare(req),
    retry: false,
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
  });
}

/** The Autopilot from the twin clock month. Follows the settings and the clock. */
export function useAutopilot(req: AutopilotRequest | null) {
  return useQuery<Autopilot, ApiError>({
    queryKey: ["control", "autopilot", req],
    queryFn: () => runAutopilot(req!),
    enabled: req !== null,
    retry: false,
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
  });
}

/** A logged plan seen from the current clock month. Cheap, so it follows the clock. */
export function useActionCheck(req: ActionCheckRequest) {
  return useQuery<ActionCheck, ApiError>({
    queryKey: ["twin", "action", req],
    queryFn: () => checkAction(req),
    retry: false,
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}

/** The live twin at a clock month (null: latest): clock stops, this month's sync and the forecast record. */
export function useTwin(asOf: string | null = null) {
  return useQuery<Twin, ApiError>({
    queryKey: ["twin", asOf ?? "latest"],
    queryFn: () => fetchTwin(asOf),
    retry: false,
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}

/** Business Performance. Same behaviour: poll while the API is still preparing it. */
export function usePerformance(slice?: SliceSel) {
  return useQuery<Performance, ApiError>({
    queryKey: ["performance", slice ?? {}],
    queryFn: () => fetchPerformance(slice),
    placeholderData: keepPreviousData,
    retry: false,
    staleTime: 60_000,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}

/** Predictive Insights. Same behaviour: poll while the API is still preparing it. */
export function usePredictive() {
  return useQuery<Predictive, ApiError>({
    queryKey: ["predictive"],
    queryFn: fetchPredictive,
    retry: false,
    staleTime: 60_000,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}

/** Late-delivery risk. The model is fitted and tested in the background: poll until it is ready. */
export function useLate() {
  return useQuery<Late, ApiError>({
    queryKey: ["predictive", "late"],
    queryFn: fetchLate,
    retry: false,
    staleTime: 60_000,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}
/** Place one order in a risk group. Runs only when asked. */
export const useLateCheck = () => useMutation<LateCheckResult, ApiError, LateCheckRequest>({ mutationFn: runLateCheck });

/** Ask Your Business Twin: the list of questions the twin can answer (needs no data, so it is ready at once). */
export const useAskCatalog = () => useQuery<AskCatalog, ApiError>({ queryKey: ["ask", "catalog"], queryFn: fetchAskCatalog, retry: false, staleTime: 5 * 60_000 });
/** One question, asked on demand: typed words or the id of a listed question. */
export const useAsk = () => useMutation<AskAnswer, ApiError, AskRequest>({ mutationFn: askTwin });

/** What-If set-up (levers, presets, products, glossary). Polls while the API is still loading the data. */
export function useWhatIfSetup() {
  return useQuery<WhatIfSetup, ApiError>({
    queryKey: ["whatif", "setup"],
    queryFn: fetchWhatIfSetup,
    retry: false,
    staleTime: 5 * 60_000,
    refetchInterval: (query) => (query.state.error instanceof ApiError && query.state.error.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}

export function useWhatIfProduct(id: string | null) {
  return useQuery<WhatIfProduct, ApiError>({ queryKey: ["whatif", "product", id], queryFn: () => fetchWhatIfProduct(id as string), enabled: id !== null, retry: false, staleTime: 5 * 60_000 });
}

export const useRunWhatIf = () => useMutation<WhatIfResult, ApiError, WhatIfRequest>({ mutationFn: runWhatIf });
export const usePortfolio = () => useMutation<WhatIfPortfolio, ApiError, WhatIfRequest>({ mutationFn: runWhatIfPortfolio });
export const useWhatIfReport = () => useMutation<WhatIfReport, ApiError, WhatIfRequest>({ mutationFn: makeWhatIfReport });

/** Dynamic Twin set-up (sliders, controllers, sources). Polls while the API is still loading the data. */
export function useDynamicSetup() {
  return useQuery<DynSetup, ApiError>({
    queryKey: ["dynamic", "setup"],
    queryFn: fetchDynamicSetup,
    retry: false,
    staleTime: 5 * 60_000,
    refetchInterval: (query) => (query.state.error instanceof ApiError && query.state.error.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}

export const useRunDynamic = () => useMutation<DynamicResult, ApiError, DynamicRequest>({ mutationFn: runDynamic });

/** The driver ranking: cheap, so it follows its inputs. */
export const useImpact = (req: ImpactRequest) =>
  useQuery<ImpactResult, ApiError>({ queryKey: ["dynamic", "impact", req], queryFn: () => runImpact(req), retry: false, staleTime: 5 * 60_000, placeholderData: keepPreviousData });
/** The expert panel: cheap, so it follows the experts the owner has added. */
export const useExperts = (req: ExpertsRequest) =>
  useQuery<ExpertsResult, ApiError>({ queryKey: ["dynamic", "experts", req], queryFn: () => runExperts(req), retry: false, staleTime: 5 * 60_000, placeholderData: keepPreviousData });
export const useAdvice = () => useMutation<AdviceResult, ApiError, AdviceRequest>({ mutationFn: runAdvice });

/** The adjuster comparison: about a second, so it follows the settings on the first tab. */
export const useCompare = (req: CompareRequest) =>
  useQuery<CompareResult, ApiError>({ queryKey: ["dynamic", "compare", req], queryFn: () => runCompare(req), retry: false, staleTime: 5 * 60_000, placeholderData: keepPreviousData });
/** The robust-design search: several seconds, so it runs only when asked. */
export const useRobust = () => useMutation<RobustResult, ApiError, AdviceRequest>({ mutationFn: runRobust });
