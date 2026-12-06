import { useCallback, useState } from "react";
import type { TwinForwardRequest } from "../api/types";

const KEY = "biztwin.twin.plans";
const GOALS = ["orders", "net_gmv", "on_time_rate", "satisfaction"] as const;
const LINKS = ["measured", "olist", "literature"] as const;
export type Goal = (typeof GOALS)[number];
export type PlanSettings = Omit<TwinForwardRequest, "as_of">;
export type Plan = { id: string; name: string; made_at: string; goal: Goal; settings: PlanSettings };

const num = (v: unknown, lo: number, hi: number) => typeof v === "number" && Number.isFinite(v) && v >= lo && v <= hi;

/** Only well-formed plans are accepted from the browser's storage; anything else is dropped. */
export function parsePlans(raw: string | null): Plan[] {
  if (!raw) return [];
  try {
    const v: unknown = JSON.parse(raw);
    if (!Array.isArray(v)) return [];
    return v.filter((p): p is Plan => {
      if (typeof p !== "object" || p === null) return false;
      const x = p as Plan, s = x.settings as PlanSettings | undefined;
      return typeof x.id === "string" && typeof x.name === "string" && x.name.trim().length > 0 && x.name.length <= 40 &&
        typeof x.made_at === "string" && /^(\d{4}-\d{2}|latest)$/.test(x.made_at) && (GOALS as readonly string[]).includes(x.goal) &&
        !!s && num(s.price_change_pct, -30, 30) && num(s.discount_pct, 0, 30) && num(s.freight_change_pct, -100, 100) &&
        num(s.faster_days, 0, 10) && (s.fix_sellers_pct === undefined || num(s.fix_sellers_pct, 0, 100)) && (LINKS as readonly string[]).includes(s.repeat_link ?? "measured");
    }).map((p) => ({ ...p, settings: { ...p.settings, fix_sellers_pct: p.settings.fix_sellers_pct ?? 0 } })).slice(0, 20);
  } catch {
    return [];
  }
}

function read(): Plan[] {
  try { return parsePlans(window.localStorage.getItem(KEY)); } catch { return []; }
}

/** Plans the owner logs. They live in this browser only; if storage is unavailable they last until the page is closed. */
export function useStoredPlans() {
  const [plans, setPlans] = useState<Plan[]>(read);
  const save = useCallback((next: Plan[]) => {
    setPlans(next);
    try { window.localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* storage blocked: keep in memory */ }
  }, []);
  return [plans, save] as const;
}
