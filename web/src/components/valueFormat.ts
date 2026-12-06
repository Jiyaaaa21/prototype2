import type { TwinKpi } from "../api/types";
import { compactMoney, integer, percent } from "../format";

/** A figure in its unit, as the twin writes it. */
export const value = (unit: TwinKpi["unit"], v: number) =>
  unit === "count" ? integer(v) : unit === "BRL" ? compactMoney(v) : unit === "ratio" ? percent(v) : v.toFixed(2);
export const tick = (unit: TwinKpi["unit"]) => (v: number) =>
  unit === "count" ? integer(v) : unit === "BRL" ? compactMoney(v) : unit === "ratio" ? `${Math.round(v * 100)}%` : v.toFixed(2);
