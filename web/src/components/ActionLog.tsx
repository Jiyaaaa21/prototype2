import { X } from "lucide-react";
import { Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useActionCheck } from "../api/hooks";
import type { ActionCheck } from "../api/types";
import { monthLabel, monthShort } from "../format";
import type { Plan } from "./storedPlans";
import { floorTo, tick, value } from "./TwinAccuracy";
import { C, tip } from "./chartTheme";
import { readout } from "./whatif/levers";

const VERDICT: Record<ActionCheck["verdict"]["kind"], [string, string]> = {
  worked: ["Worked", "good"],
  no_effect: ["No clear effect", "none"],
  other_way: ["Went the other way", "bad"],
  too_early: ["Too early", "none"],
  not_started: ["Not started", "none"],
};
const COLOR: Record<string, string> = { orders: C.blue, net_gmv: C.green, on_time_rate: C.cyan, satisfaction: C.amber };

/** The plan's changes in the same words the levers use. Formatting only. */
export function planChanges(p: Plan): string[] {
  const s = p.settings;
  const out: string[] = [];
  if (s.price_change_pct) out.push(`Price ${readout({ key: "price_change_pct", default: 0 }, s.price_change_pct)}`);
  if (s.discount_pct) out.push(readout({ key: "discount_pct", default: 0 }, s.discount_pct));
  if (s.freight_change_pct) out.push(`Delivery charge ${readout({ key: "freight_change_pct", default: 0 }, s.freight_change_pct)}`);
  if (s.faster_days) out.push(`${s.faster_days} days faster`);
  if (s.fix_sellers_pct) out.push(`Problem sellers ${s.fix_sellers_pct}% fixed`);
  return out;
}

function PlanCard({ plan, asOf, onRemove }: { plan: Plan; asOf: string | null; onRemove: () => void }) {
  const { data, error } = useActionCheck({ ...plan.settings, made_at: plan.made_at, as_of: asOf, goal: plan.goal });
  const v = data?.verdict;
  const [label, tone] = v ? VERDICT[v.kind] : ["", "none"];
  const color = COLOR[plan.goal] ?? C.blue;
  // The [low, high] pair is the API's own range, reshaped for the chart.
  const rows = data?.rows.map((r) => ({ ...r, range: [r.low, r.high] })) ?? [];
  return (
    <article className="card plan" aria-label={plan.name}>
      <div className="plan-head">
        <div>
          <h4>{plan.name}</h4>
          <div className="plan-chips">
            <span className="chip none">Logged {plan.made_at === "latest" ? "at Latest" : monthLabel(plan.made_at)}</span>
            {planChanges(plan).map((c) => <span key={c} className="chip none">{c}</span>)}
          </div>
        </div>
        <button type="button" className="icon-btn" aria-label={`Remove ${plan.name}`} onClick={onRemove}><X size={16} aria-hidden="true" /></button>
      </div>
      {error && error.kind !== "preparing" ? (
        <p className="row check-bad" role="alert">{error.message}</p>
      ) : data && v ? (
        <>
          <div className="plan-verdict">
            <span className={`chip ${tone}`}>{label}</span>
            <span className="twin-stat-sub">
              {data.goal_name}
              {v.kind === "too_early" && `, ${v.months} of 3 months in`}
              {v.actual !== null && v.low !== null && v.high !== null &&
                `: ${value(data.unit, v.actual)} a month vs ${value(data.unit, v.low)} to ${value(data.unit, v.high)} expected`}
            </span>
          </div>
          <div style={{ width: "100%", height: 170 }}>
            <ResponsiveContainer>
              <ComposedChart data={rows} margin={{ top: 6, right: 6, left: 0, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke={C.grid} />
                <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} fontSize={11} />
                <YAxis tickFormatter={tick(data.unit)} stroke={C.axis} width={data.unit === "BRL" ? 72 : 56} fontSize={11}
                  domain={data.unit === "ratio" ? [floorTo(0.05), 1] : ["auto", "auto"]} allowDataOverflow={data.unit === "ratio"} />
                <Tooltip labelFormatter={monthLabel} contentStyle={tip}
                  formatter={(x: number | number[], n: string) => [Array.isArray(x) ? `${value(data.unit, x[0])} to ${value(data.unit, x[1])}` : value(data.unit, x), n]} />
                <Area dataKey="range" name="Expected range" stroke="none" fill={color} fillOpacity={0.12} isAnimationActive={false} />
                <Line dataKey="baseline" name="As things were" stroke={color} strokeWidth={1.5} strokeDasharray="5 4" dot={false} isAnimationActive={false} />
                <Line dataKey="changed" name="Plan" stroke={color} strokeWidth={2.2} dot={false} isAnimationActive={false} />
                <Line dataKey="actual" name="What happened" stroke={C.axis} strokeWidth={2.2} dot={{ r: 2.5 }} connectNulls={false} isAnimationActive={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </>
      ) : (
        <p className="twin-stat-sub" role="status">Checking…</p>
      )}
    </article>
  );
}

/** Logged plans, each judged at the current twin clock month. */
export function ActionLog({ plans, asOf, onChange }: { plans: Plan[]; asOf: string | null; onChange: (next: Plan[]) => void }) {
  if (plans.length === 0) return null;
  return (
    <div className="actions-log" role="group" aria-labelledby="log-title">
      <div className="fwd-head">
        <h3 id="log-title">Action log</h3>
        <span className="chip none">{plans.length}</span>
        <button type="button" className="ghost-btn push" onClick={() => onChange([])}>Clear all</button>
      </div>
      <div className="plan-grid">
        {plans.map((p) => <PlanCard key={p.id} plan={p} asOf={asOf} onRemove={() => onChange(plans.filter((x) => x.id !== p.id))} />)}
      </div>
    </div>
  );
}
