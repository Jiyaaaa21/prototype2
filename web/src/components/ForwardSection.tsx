import { ArrowRight } from "lucide-react";
import { useState } from "react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useForward } from "../api/hooks";
import { ActionLog } from "./ActionLog";
import { useStoredPlans } from "./storedPlans";
import type { Goal } from "./storedPlans";
import type { ForwardKpi, TwinForward, TwinForwardRequest } from "../api/types";
import { integer, monthLabel, monthShort, percent, signed } from "../format";
import { useTwinClock } from "./TwinClock";
import { floorTo, tick, value } from "./TwinAccuracy";
import { C, tip } from "./chartTheme";
import { Lever } from "./whatif/Lever";
import { readout } from "./whatif/levers";

type Settings = Omit<TwinForwardRequest, "as_of">;
const START: Settings = { price_change_pct: 0, discount_pct: 0, freight_change_pct: 0, faster_days: 0, fix_sellers_pct: 0, repeat_link: "measured" };
const COLOR: Record<string, string> = { orders: C.blue, net_gmv: C.green, on_time_rate: C.cyan, satisfaction: C.amber };

/** Formatting only: the change the API computed, as a share for totals and in points for averages. */
function changeText(k: ForwardKpi): string {
  if (k.change_kind === "relative") return `${signed(k.change * 100, 1)}%`;
  return k.unit === "ratio" ? `${signed(k.change * 100, 1)} pts` : signed(k.change, 2);
}
const tone = (k: ForwardKpi) => (Math.abs(k.change) < 1e-6 ? "none" : k.change > 0 ? "good" : "bad");

function Summary({ k }: { k: ForwardKpi }) {
  return (
    <div className="card twin-stat">
      <span className="twin-stat-label fwd-name">{k.name}</span>
      <span className="twin-stat-sub">{k.summary === "total" ? "6-month total" : "6-month average"}</span>
      <strong>{value(k.unit, k.changed)}</strong>
      <span className="twin-stat-sub"><span className={`chip small ${tone(k)}`}>{changeText(k)}</span> vs {value(k.unit, k.baseline)}</span>
    </div>
  );
}

function Projection({ data, metric, onMetric }: { data: TwinForward; metric: string; onMetric: (k: string) => void }) {
  const k = data.kpis.find((x) => x.key === metric) ?? data.kpis[0];
  const color = COLOR[k.key] ?? C.blue;
  // The [low, high] pair is the API's own range, reshaped for the chart.
  // At "now" the projection starts from the last actual value, so the lines join instead of leaving a gap.
  const rows = k.rows.map((r) => {
    const start = r.month === data.clock.now && r.actual !== null && r.baseline === null;
    return { ...r, baseline: start ? r.actual : r.baseline, changed: start ? r.actual : r.changed,
             range: r.low !== null && r.high !== null ? [r.low, r.high] : start ? [r.actual, r.actual] : null };
  });
  return (
    <figure className="card chart fwd-chart" role="group" aria-label="Next 6 months chart">
      <div className="twin-kpi-head">
        <div className="seg" role="group" aria-label="Measure shown">
          {data.kpis.map((x) => <button key={x.key} type="button" aria-pressed={x.key === k.key} onClick={() => onMetric(x.key)}>{x.name}</button>)}
        </div>
      </div>
      <div style={{ width: "100%", height: 280 }}>
        <ResponsiveContainer>
          <ComposedChart data={rows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke={C.grid} />
            <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} fontSize={11} />
            <YAxis tickFormatter={tick(k.unit)} stroke={C.axis} width={k.unit === "BRL" ? 72 : 56} fontSize={11}
              domain={k.unit === "ratio" ? [floorTo(0.05), 1] : ["auto", "auto"]} allowDataOverflow={k.unit === "ratio"} />
            <Tooltip labelFormatter={monthLabel} contentStyle={tip}
              formatter={(v: number | number[], n: string) => [Array.isArray(v) ? `${value(k.unit, v[0])} to ${value(k.unit, v[1])}` : value(k.unit, v), n]} />
            <ReferenceLine x={data.clock.now} stroke={C.axis} strokeDasharray="2 3" label={{ value: "Now", position: "insideTopLeft", fontSize: 11, fill: C.axis }} />
            <Area dataKey="range" name="Likely range" stroke="none" fill={color} fillOpacity={0.12} isAnimationActive={false} />
            <Line dataKey="actual" name="What happened" stroke={C.axis} strokeWidth={2} dot={false} connectNulls={false} isAnimationActive={false} />
            <Line dataKey="baseline" name="As things are" stroke={color} strokeWidth={1.6} strokeDasharray="5 4" dot={false} isAnimationActive={false} />
            <Line dataKey="changed" name="With your changes" stroke={color} strokeWidth={2.6} dot={{ r: 2.5 }} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="twin-legend" aria-hidden="true">
        <span><i className="sw line" style={{ borderColor: C.axis }} />What happened</span><span><i className="sw dash" style={{ borderColor: color }} />As things are</span>
        <span><i className="sw line" style={{ borderColor: color }} />With your changes</span><span><i className="sw band" style={{ background: color }} />Likely range</span>
      </div>
    </figure>
  );
}

/** Delivery -> on time -> satisfaction -> repeat buyers -> orders, before and after the change. Every figure is the API's. */
function Chain({ data }: { data: TwinForward }) {
  const c = data.chain;
  const orders = data.kpis.find((k) => k.key === "orders")!;
  const steps: Array<[string, string, string]> = [
    ["Delivery", c.faster_days ? "today's speed" : "As today", c.faster_days ? `${integer(c.faster_days)} days faster` : "As today"],
    ["On time", percent(c.on_time[0]), percent(c.on_time[1])],
    ["Satisfaction", c.satisfaction[0].toFixed(2), c.satisfaction[1].toFixed(2)],
    ["Repeat buyers", percent(c.repeat_rate[0], 2), percent(c.repeat_rate[1], 2)],
    ["Orders, 6 months", integer(orders.baseline), integer(orders.changed)],
  ];
  return (
    <ol className="fwd-chain" aria-label="How a delivery change flows through to orders">
      {steps.map(([name, a, b], i) => (
        <li key={name} className={`card fwd-step${a !== b ? " moved" : ""}`}>
          <span className="twin-stat-label">{name}</span>
          <strong>{b}</strong>
          <span className="twin-stat-sub">{a === b ? "No change" : `from ${a}`}</span>
          {i < steps.length - 1 && <ArrowRight className="fwd-arrow" size={16} aria-hidden="true" />}
        </li>
      ))}
    </ol>
  );
}

/** The next six months from the twin clock month: as things are, and with the owner's changes. */
export function ForwardSection() {
  const { asOf } = useTwinClock();
  const [s, setS] = useState<Settings>(START);
  const [metric, setMetric] = useState("orders");
  const [plans, setPlans] = useStoredPlans();
  const [planName, setPlanName] = useState("");
  const [goal, setGoal] = useState<Goal>("orders");
  const [logError, setLogError] = useState<string | null>(null);
  const changed = s.price_change_pct !== 0 || s.discount_pct !== 0 || s.freight_change_pct !== 0 || s.faster_days !== 0 || !!s.fix_sellers_pct;
  const logPlan = () => {
    const name = planName.trim();
    if (!changed) { setLogError("Change at least one lever first."); return; }
    if (!name) { setLogError("Name the plan first."); return; }
    setLogError(null);
    setPlanName("");
    setPlans([{ id: `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`, name: name.slice(0, 40), made_at: asOf ?? "latest", goal, settings: { ...s } }, ...plans].slice(0, 20));
  };
  const { data, error, isPlaceholderData } = useForward({ ...s, as_of: asOf });
  const failed = error && error.kind !== "preparing";
  const set = (key: keyof Settings, v: number | string) => setS({ ...s, [key]: v });

  return (
    <section className="section fwd" aria-labelledby="fwd-title" aria-busy={isPlaceholderData}>
      <div className="fwd-head">
        <h2 id="fwd-title">Next 6 months</h2>
        {data && !failed && <span className="chip none">From {data.clock.now_label}</span>}
      </div>
      {failed ? (
        <div className="card twin-state" role="alert"><strong>Cannot look ahead from this month</strong><p>{error.message}</p></div>
      ) : !data ? (
        <div className="card twin-state" role="status" aria-live="polite"><strong>Syncing the twin</strong></div>
      ) : (
        <>
          <div className="card fwd-levers">
            <div className={`fwd-lever-row${data.levers.length === 5 ? " five" : ""}`}>
              {data.levers.map((l) => (
                <Lever key={l.key} slider={l} value={s[l.key as keyof Settings] as number} onChange={(v) => set(l.key as keyof Settings, v)}
                  format={l.key === "faster_days" ? (v) => (v === 0 ? "As today" : `${v} days faster`)
                    : l.key === "fix_sellers_pct" ? (v) => (v === 0 ? "As today" : `${v}% fixed`) : (v) => readout(l, v)} />
              ))}
            </div>
            <div className="fwd-lever-foot">
              <label htmlFor="fwd-link" className="field-label">If late deliveries cost repeat buyers</label>
              <select id="fwd-link" value={s.repeat_link} onChange={(e) => set("repeat_link", e.target.value)}>
                {data.links.map((l) => <option key={l.id} value={l.id}>{l.label}{l.effect ? ` (${signed(l.effect * 100, 1)}%)` : ""}</option>)}
              </select>
              <button type="button" className="ghost-btn" onClick={() => setS(START)}>Reset</button>
            </div>
            <div className="fwd-lever-foot fwd-log">
              <label htmlFor="plan-name" className="field-label">Log this plan</label>
              <input id="plan-name" type="text" maxLength={40} placeholder="Spring discount" value={planName}
                aria-invalid={logError !== null} aria-describedby={logError ? "plan-error" : undefined}
                onChange={(e) => { setPlanName(e.target.value); setLogError(null); }} />
              <label htmlFor="plan-goal" className="sr-only">Goal</label>
              <select id="plan-goal" value={goal} onChange={(e) => setGoal(e.target.value as Goal)}>
                {data.kpis.map((k) => <option key={k.key} value={k.key}>Goal: {k.name}</option>)}
              </select>
              <button type="button" className="secondary" onClick={logPlan}>Log this plan</button>
              {logError && <span id="plan-error" className="check-bad plan-error" role="alert">{logError}</span>}
            </div>
          </div>
          <div className="fwd-summary">{data.kpis.map((k) => <Summary key={k.key} k={k} />)}</div>
          <Projection data={data} metric={metric} onMetric={setMetric} />
          <Chain data={data} />
          <ActionLog plans={plans} asOf={asOf} onChange={setPlans} />
        </>
      )}
    </section>
  );
}
