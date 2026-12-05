import type { DynSetup } from "../../api/types";

const n = (x: number) => String(Number(x.toFixed(2)));

/** The words shown next to a Dynamic Twin lever. Formatting only; the API supplies ranges, defaults and the month names. */
export function dynReadout(key: string, v: number, monthLabels: string[]): string {
  switch (key) {
    case "orders_target_pct":
      return v === 0 ? "Same as plan" : v > 0 ? `${n(v)}% more orders` : `${n(-v)}% fewer orders`;
    case "target_month":
    case "shock_month":
      return `Month ${v}: ${monthLabels[v] ?? "outside the data"}`;
    case "shock_pct":
      return v === 0 ? "No change in demand" : v > 0 ? `Demand up ${n(v)}%` : `Demand down ${n(-v)}%`;
    case "lag_months":
    case "dead_time_months":
      return `${n(v)} months`;
    case "noise_pct":
      return v === 0 ? "None" : `${n(v)}%`;
    case "true_elasticity":
    case "assumed_elasticity":
      return n(v);
    default:
      return n(v);
  }
}

export const sliderGroup = (setup: DynSetup, group: "target" | "market" | "controller") => setup.sliders.filter((s) => s.group === group);
