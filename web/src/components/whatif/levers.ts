import type { WhatIfSlider } from "../../api/types";

/** The words shown next to a lever. Formatting only; the API supplies every range, default and explanation. */
export function readout(s: Pick<WhatIfSlider, "key" | "default">, v: number): string {
  const n = (x: number) => String(Number(x.toFixed(2)));
  switch (s.key) {
    case "price_change_pct":
      return v === 0 ? "No change" : `${v > 0 ? "+" : ""}${n(v)}%`;
    case "discount_pct":
      return v === 0 ? "No discount" : `${n(v)}% off`;
    case "freight_change_pct":
      return v === 0 ? "No change" : v <= -100 ? "Free delivery" : `${v > 0 ? "+" : ""}${n(v)}%`;
    case "commission_pct":
      return v === s.default ? `${n(v)}% (as today)` : `${n(v)}% (today: ${n(s.default)}%)`;
    case "seller_cost_pct":
      return v === s.default ? `${n(v)}% (general estimate)` : `${n(v)}% (estimate: ${n(s.default)}%)`;
    case "elasticity":
      return v === 0 ? "0: customers do not react" : n(v);
    default:
      return n(v);
  }
}
