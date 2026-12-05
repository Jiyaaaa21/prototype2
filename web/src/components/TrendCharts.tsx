import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { compactMoney, integer, money, monthLabel, monthShort } from "../format";
import type { MonthlyPoint } from "../api/types";

export const C = { blue: "#5b8cff", cyan: "#5ad1e6", amber: "#f2c14e", green: "#4fd1a1", red: "#f28b8b", violet: "#a78bfa", grid: "#E5E7EB", axis: "#6B7280" };
/** Every month in the data, narrowed to one calendar year when `year` is given. */
export const inYear = (monthly: MonthlyPoint[], year: number | null | undefined) =>
  monthly.filter((m) => year == null || m.month.startsWith(String(year)));
/** Measures that are rates or averages: in a month with very few orders they say too little to compare, so the chart draws them faint. */
export const RATE_LIKE: ReadonlySet<string> = new Set(["aov", "cancellation_rate", "on_time_rate", "satisfaction"]);
const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

export function Chart({ title, caption, children }: { title: string; caption: string; children: React.ReactNode }) {
  return (
    <figure className="card chart" role="group" aria-label={title}>
      <h3>{title}</h3>
      <div style={{ width: "100%", height: 300 }}>{children}</div>
      {caption && <figcaption>{caption}</figcaption>}
    </figure>
  );
}

const SEGMENTS = [["gmv", "Sales"], ["orders", "Orders"], ["on_time_rate", "On-time"], ["satisfaction", "Satisfaction"]] as const;
export type Metric = { title: string; color: string; tick: (v: number) => string; value: (v: number) => string; domain?: [number | string, number | string] };
export const METRICS: Record<string, Metric> = {
  gmv: { title: "Sales (GMV), monthly", color: C.green, tick: compactMoney, value: (v) => money(v) },
  orders: { title: "Orders, monthly", color: C.blue, tick: integer, value: integer },
  aov: { title: "Average order value, monthly", color: C.violet, tick: (v) => `R$ ${v.toFixed(0)}`, value: (v) => `R$ ${v.toFixed(2)}` },
  cancellation_rate: { title: "Cancellation rate, monthly", color: C.red, tick: (v) => `${(v * 100).toFixed(1)}%`, value: (v) => `${(v * 100).toFixed(2)}%` },
  on_time_rate: { title: "On-time delivery, monthly", color: C.cyan, tick: (v) => `${Math.round(v * 100)}%`, value: pct, domain: ["auto", 1] },
  satisfaction: { title: "Customer satisfaction, monthly", color: C.amber, tick: (v) => v.toFixed(1), value: (v) => `${v.toFixed(2)} out of 5`, domain: [3.5, 5] },
};
export const tip = { background: "#FFFFFF", border: "1px solid #E5E7EB", borderRadius: 8 };

/**
 * One monthly measure over the reliable period. A key number or the switch above the chart chooses which; `year` narrows it to one year.
 * Clicking a month that has a same-month-last-year comparison opens it (`canOpen` says which do).
 */
export function MetricChart({ monthly, metric, onMetric, year = null, canOpen, onOpen }: {
  monthly: MonthlyPoint[]; metric: string; onMetric: (key: string) => void; year?: number | null;
  canOpen?: (month: string) => boolean; onOpen?: (month: string) => void;
}) {
  const m = METRICS[metric] ?? METRICS.gmv;
  const key = (METRICS[metric] ? metric : "gmv") as "gmv";
  const thinOnes = RATE_LIKE.has(key);
  const rows = inYear(monthly, year).map((r) => ({ ...r, main: thinOnes && r.sparse ? null : r[key], thin: thinOnes && r.sparse ? r[key] : null }));
  const hasThin = rows.some((r) => r.thin !== null);
  const open = (s: { activeLabel?: string | number } | null | undefined) => {
    const month = s?.activeLabel === undefined ? null : String(s.activeLabel);
    if (month && canOpen?.(month)) onOpen?.(month);
  };
  return (
    <figure className="card chart" role="group" aria-label={m.title}>
      <div className="chart-head">
        <h3>{m.title}</h3>
        <div className="seg" role="group" aria-label="Measure shown on the chart">
          {SEGMENTS.map(([k, label]) => <button key={k} type="button" aria-pressed={k === metric} onClick={() => onMetric(k)}>{label}</button>)}
        </div>
      </div>
      <div style={{ width: "100%", height: 300 }}>
        <ResponsiveContainer>
          <AreaChart data={rows} margin={{ top: 8, right: 8, left: 8, bottom: 8 }} onClick={open} style={onOpen ? { cursor: "pointer" } : undefined}>
            <defs><linearGradient id="fill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor={m.color} stopOpacity={0.35} /><stop offset="1" stopColor={m.color} stopOpacity={0} /></linearGradient></defs>
            <CartesianGrid vertical={false} stroke={C.grid} />
            <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
            <YAxis tickFormatter={m.tick} domain={m.domain} stroke={C.axis} width={70} />
            <Tooltip labelFormatter={monthLabel} formatter={(v: number, n: string) => [m.value(v), n]} separator=" " contentStyle={tip} />
            <Area dataKey="main" name="" stroke={m.color} strokeWidth={2.4} fill="url(#fill)" />
            <Line dataKey="thin" name="Very few orders" stroke="none" dot={{ r: 3.5, fill: m.color, fillOpacity: 0.35, stroke: m.color, strokeOpacity: 0.5 }} activeDot={{ r: 4 }} isAnimationActive={false} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      {(onOpen || hasThin) && (
        <figcaption>
          {onOpen && <>Select a month to see it against the same month last year. </>}
          {hasThin && <>Faint dots are months with very few orders; their rates are too uncertain to compare.</>}
        </figcaption>
      )}
    </figure>
  );
}

/** Sales value taken out each month by canceled and unavailable orders. `note` is the API's own sentence about the total. */
export function RemovedChart({ monthly, note }: { monthly: MonthlyPoint[]; note: string | null | undefined }) {
  const rows = monthly;
  return (
    <figure className="card chart" role="group" aria-label="Sales removed by canceled and unavailable orders">
      <h3>Sales removed by canceled and unavailable orders</h3>
      <div style={{ width: "100%", height: 260 }}>
        <ResponsiveContainer>
          <BarChart data={rows} margin={{ top: 8, right: 8, left: 8, bottom: 8 }}>
            <CartesianGrid vertical={false} stroke={C.grid} />
            <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
            <YAxis tickFormatter={compactMoney} stroke={C.axis} width={70} />
            <Tooltip labelFormatter={monthLabel} formatter={(v: number) => [money(v), "Removed"]} contentStyle={tip} cursor={{ fill: "rgba(15,23,42,.06)" }} />
            <Bar dataKey="removed_gmv" fill={C.red} radius={[3, 3, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      {note && <figcaption>{note}</figcaption>}
    </figure>
  );
}
