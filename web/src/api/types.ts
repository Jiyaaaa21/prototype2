import type { components } from "./schema";

type S = components["schemas"];
export type Overview = S["Overview"];
export type KPI = S["KPI"];
export type Compare = S["Compare"];
export type MonthlyPoint = S["MonthlyPoint"];
export type RankedKPI = S["RankedKPI"];
export type TopKPIs = S["TopKPIs"];
export type Health = S["Health"];
export type Insight = S["Insight"];
export type Action = S["Action"];
export type Status = S["Status"];
export type Lens = keyof TopKPIs["lenses"];
