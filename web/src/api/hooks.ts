import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { ApiError, askTwin, fetchAskCatalog, fetchPricing, runPricing, fetchActions, runActions, fetchComponents, fetchDynamicSetup, fetchOverview, fetchLate, fetchPerformance, fetchPredictive, runLateCheck, fetchWhatIfProduct, fetchWhatIfSetup, makeWhatIfReport, runAdvice, runCompare, runRobust, runDynamic, runExperts, runImpact, runWhatIf, runWhatIfPortfolio } from "./client";
import type { AskAnswer, AskCatalog, AskRequest, PricingIdea, PricingRequest, PricingSetup, ActionsRequest, ActionsResult, ActionsSetup, AdviceRequest, AdviceResult, CompareRequest, CompareResult, RobustResult, Components, DynamicRequest, ExpertsRequest, ExpertsResult, ImpactRequest, ImpactResult, Late, LateCheckRequest, LateCheckResult, DynamicResult, DynSetup, Overview, Performance, Predictive, WhatIfPortfolio, WhatIfProduct, WhatIfReport, WhatIfRequest, WhatIfResult, WhatIfSetup } from "./types";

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

/** Business Performance. Same behaviour: poll while the API is still preparing it. */
export function usePerformance() {
  return useQuery<Performance, ApiError>({
    queryKey: ["performance"],
    queryFn: fetchPerformance,
    retry: false,
    staleTime: 60_000,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}

/** Business Components. Same behaviour: poll while the API is still preparing it. */
export function useComponents() {
  return useQuery<Components, ApiError>({
    queryKey: ["components"],
    queryFn: fetchComponents,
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

/** Optimization: where to act on late deliveries. Polls while the API is still preparing it. */
export function useActions() {
  return useQuery<ActionsSetup, ApiError>({
    queryKey: ["optimization", "late"],
    queryFn: fetchActions,
    retry: false,
    staleTime: 60_000,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}
/** One scenario for the owner's stated effect. Runs only when asked. */
export const useActionsScenario = () => useMutation<ActionsResult, ApiError, ActionsRequest>({ mutationFn: runActions });

/** Ask Your Business Twin: the list of questions the twin can answer (needs no data, so it is ready at once). */
export const useAskCatalog = () => useQuery<AskCatalog, ApiError>({ queryKey: ["ask", "catalog"], queryFn: fetchAskCatalog, retry: false, staleTime: 5 * 60_000 });
/** One question, asked on demand: typed words or the id of a listed question. */
export const useAsk = () => useMutation<AskAnswer, ApiError, AskRequest>({ mutationFn: askTwin });

/** Optimization: the pricing ideas, judged once. Polls while the API is still preparing them. */
export function usePricing() {
  return useQuery<PricingSetup, ApiError>({
    queryKey: ["optimization", "pricing"],
    queryFn: fetchPricing,
    retry: false,
    staleTime: 60_000,
    refetchInterval: (query) => (query.state.error?.kind === "preparing" ? PREPARING_POLL_MS : false),
  });
}
/** The owner's own price, discount and delivery-charge change. Runs only when asked. */
export const usePricingCheck = () => useMutation<PricingIdea, ApiError, PricingRequest>({ mutationFn: runPricing });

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
