import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useAutopilot, useControlCompare, useControlSetup } from "../api/hooks";
import type { Autopilot, AutopilotRequest, ControlCompare, ControlSetup, CtlRun } from "../api/types";
import { useTwinClock } from "../components/TwinClock";
import { tick, value } from "../components/TwinAccuracy";
import { C, tip } from "../components/TrendCharts";
import { ErrorState, LoadingState } from "../components/StateViews";
import { monthShort } from "../format";

type Goal = AutopilotRequest["goal"];
const LINE = [C.blue, C.green, C.amber, C.violet, C.cyan, C.red, "#f59e0b", "#10b981", "#ec4899", "#6B7280"];
const num = (v: number | null | undefined, d = 2) => (v == null ? "–" : v.toFixed(d));
const months = (v: number | null) => (v == null ? "Never" : `${v} mo`);

// ------------------------------------------------------------------ family
function Family({ setup, onUse }: { setup: ControlSetup; onUse: (kind: string) => void }) {
  return (
    <section className="section" aria-labelledby="ctl-family">
      <div className="fwd-head"><h2 id="ctl-family">Controller family</h2><span className="chip none">Tuned on the orders loop with {setup.rule}</span></div>
      <div className="ctl-family">
        {setup.family.map((f) => (
          <article key={f.kind} className="card ctl-card" aria-label={f.kind}>
            <div className="ctl-card-head"><span className="ctl-kind">{f.kind}</span><span className="twin-stat-sub">{f.name}</span></div>
            <p className="ctl-plain">{f.plain}</p>
            <p className="ctl-tech">{f.technical}</p>
            <dl className="ctl-gains">
              {f.kp == null ? <div><dt>Gains</dt><dd>Per loop</dd></div> : <>
                <div><dt>Kp</dt><dd>{num(f.kp, 3)}</dd></div>
                <div><dt>Ki</dt><dd>{num(f.ki, 3)}</dd></div>
                {f.kd != null && <div><dt>Kd</dt><dd>{num(f.kd, 3)}</dd></div>}
              </>}
            </dl>
            <button type="button" className="ghost-btn ctl-use" onClick={() => onUse(f.kind)}>Use in Autopilot</button>
          </article>
        ))}
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ comparison
function Compare({ rule }: { rule: string }) {
  const [targetPct, setTargetPct] = useState(10);
  const [shockPct, setShockPct] = useState(-10);
  const [sel, setSel] = useState<string>("PI-AW");
  const { data, error } = useControlCompare({ rule, target_pct: targetPct, shock_pct: shockPct });
  return (
    <section className="section" aria-labelledby="ctl-compare">
      <div className="fwd-head"><h2 id="ctl-compare">Response comparison</h2><span className="chip none">Same target step and shock for every variant</span></div>
      <div className="card fwd-levers ctl-controls">
        <label className="field-label" htmlFor="cmp-target">Target step <strong>{targetPct > 0 ? "+" : ""}{targetPct}%</strong></label>
        <input id="cmp-target" type="range" min={0} max={30} step={1} value={targetPct} onChange={(e) => setTargetPct(Number(e.target.value))} />
        <label className="field-label" htmlFor="cmp-shock">Demand shock <strong>{shockPct > 0 ? "+" : ""}{shockPct}%</strong></label>
        <input id="cmp-shock" type="range" min={-30} max={30} step={1} value={shockPct} onChange={(e) => setShockPct(Number(e.target.value))} />
      </div>
      {error ? <div className="card twin-state" role="alert"><strong>Cannot run the comparison</strong><p>{error.message}</p></div>
        : !data ? <div className="card twin-state" role="status"><strong>Running every variant</strong></div>
          : <CompareView data={data} sel={sel} onSel={setSel} />}
    </section>
  );
}

function CompareView({ data, sel, onSel }: { data: ControlCompare; sel: string; onSel: (k: string) => void }) {
  const chosen = data.variants.find((v) => v.kind === sel) ?? data.variants[0];
  const rows = useMemo(() => data.months.map((m, i) => {
    const r: Record<string, number | string> = { month: m, target: data.target[i] };
    data.variants.forEach((v) => { r[v.kind] = v.orders_index[i]; r[`${v.kind}_u`] = v.discount[i]; });
    return r;
  }), [data]);
  const color = (k: string) => LINE[data.variants.findIndex((v) => v.kind === k) % LINE.length];
  return (
    <>
      <div className="card fwd-chart">
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid stroke={C.grid} vertical={false} />
            <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} fontSize={12} />
            <YAxis stroke={C.axis} fontSize={12} tickFormatter={(v: number) => v.toFixed(2)} domain={["auto", "auto"]} width={48} />
            <Tooltip contentStyle={tip} labelFormatter={(m) => monthShort(String(m))} formatter={(v: number, n: string) => [v.toFixed(3), n]} />
            <ReferenceLine x={data.target_month} stroke={C.axis} strokeDasharray="2 4" label={{ value: "Target", fontSize: 11, fill: C.axis, position: "insideTopLeft" }} />
            <ReferenceLine x={data.shock_month} stroke={C.red} strokeDasharray="2 4" label={{ value: "Shock", fontSize: 11, fill: C.red, position: "insideTopLeft" }} />
            <Line dataKey="target" name="Target" stroke="#111827" strokeDasharray="6 4" dot={false} strokeWidth={1.5} isAnimationActive={false} />
            {data.variants.map((v) => (
              <Line key={v.kind} dataKey={v.kind} name={v.kind} stroke={color(v.kind)} dot={false} isAnimationActive={false}
                strokeWidth={v.kind === chosen.kind ? 3 : 1.2} strokeOpacity={v.kind === chosen.kind ? 1 : 0.35} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="ctl-split">
        <table className="card ytable ctl-table" aria-label="Variants ranked">
          <thead><tr><th>#</th><th>Variant</th><th>Tracking error</th><th>Overshoot</th><th>Settles</th><th>Recovers</th><th>At limit</th><th>Effort</th></tr></thead>
          <tbody>
            {data.variants.map((v: CtlRun) => (
              <tr key={v.kind} className={v.kind === chosen.kind ? "sel" : undefined} aria-selected={v.kind === chosen.kind} onClick={() => onSel(v.kind)}>
                <td>{v.rank}</td>
                <td><button type="button" className="linkish" onClick={() => onSel(v.kind)}><span className="ctl-dot" style={{ background: color(v.kind) }} />{v.kind}</button><span className="twin-stat-sub ctl-sub">{v.name}</span></td>
                <td>{v.itae.toFixed(2)}</td>
                <td>{v.overshoot.toFixed(1)}%</td>
                <td>{months(v.settling)}</td>
                <td>{months(v.recovery)}</td>
                <td>{v.saturated.toFixed(0)}%</td>
                <td>{v.effort.toFixed(1)} pts</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="card fwd-chart ctl-path" aria-label={`${chosen.kind} discount path`}>
          <div className="fwd-head"><h3>{chosen.kind} discount</h3><span className="chip none">{chosen.name}</span></div>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={rows} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
              <CartesianGrid stroke={C.grid} vertical={false} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} fontSize={11} />
              <YAxis stroke={C.axis} fontSize={11} unit="%" width={44} />
              <Tooltip contentStyle={tip} labelFormatter={(m) => monthShort(String(m))} formatter={(v: number) => [`${v.toFixed(1)}%`, "Discount"]} />
              <Line dataKey={`${chosen.kind}_u`} stroke={color(chosen.kind)} strokeWidth={2.5} dot={false} isAnimationActive={false} type="stepAfter" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>
    </>
  );
}

// ------------------------------------------------------------------ autopilot
const TARGET_DEFAULT: Record<Goal, number | null> = { orders: null, on_time: 0.96, satisfaction: 4.4 };

function Autopilot({ setup, rule, kind, onKind }: { setup: ControlSetup; rule: string; kind: string; onKind: (k: string) => void }) {
  const { asOf } = useTwinClock();
  const [goal, setGoal] = useState<Goal>("orders");
  const [target, setTarget] = useState<number | null>(null);
  const [draft, setDraft] = useState("");
  const [maxDays, setMaxDays] = useState(10);
  const [maxDiscount, setMaxDiscount] = useState(20);
  const g = setup.goals.find((x) => x.id === goal)!;
  const kinds = setup.family.filter((f) => f.goals.includes(goal));
  const usable = kinds.some((f) => f.kind === kind) ? kind : "PI-AW";
  const req: AutopilotRequest = { as_of: asOf, goal, target, kind: usable, rule, max_days: maxDays, max_discount: maxDiscount };
  const { data, error, isFetching } = useAutopilot(req);
  // The server sets a sensible target when none is given; keep the box in step with it.
  useEffect(() => { if (data && data.goal === goal && target === null) setDraft(shown(goal, data.target)); }, [data, goal, target]);

  const pickGoal = (next: Goal) => { setGoal(next); setTarget(TARGET_DEFAULT[next]); setDraft(TARGET_DEFAULT[next] == null ? "" : shown(next, TARGET_DEFAULT[next]!)); };
  const commit = () => {
    const v = parse(goal, draft);
    if (v !== null && v >= g.min && v <= g.max) setTarget(v);
  };
  const bad = draft !== "" && (() => { const v = parse(goal, draft); return v === null || v < g.min || v > g.max; })();

  return (
    <section className="section" aria-labelledby="ctl-auto">
      <div className="fwd-head"><h2 id="ctl-auto">Autopilot{data ? ` from ${data.clock.now_label}` : ""}</h2>{isFetching && <span className="chip none">Updating</span>}</div>
      <div className="card fwd-levers">
        <div className="seg" role="radiogroup" aria-label="Goal">
          {setup.goals.map((x) => (
            <label key={x.id} className={x.id === goal ? "on" : undefined}>
              <input type="radio" name="goal" value={x.id} checked={x.id === goal} onChange={() => pickGoal(x.id)} />{x.label}
            </label>
          ))}
        </div>
        <div className="fwd-lever-row">
          <div>
            <label className="field-label" htmlFor="ap-target">Target {goal === "on_time" ? "(%)" : ""}</label>
            <input id="ap-target" type="number" inputMode="decimal" value={draft} aria-invalid={bad}
              onChange={(e) => setDraft(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && commit()} />
            {bad && <span className="plan-error" role="alert">Between {shown(goal, g.min)} and {shown(goal, g.max)}</span>}
          </div>
          <div>
            <label className="field-label" htmlFor="ap-kind">Controller</label>
            <select id="ap-kind" value={usable} onChange={(e) => onKind(e.target.value)}>
              {kinds.map((f) => <option key={f.kind} value={f.kind}>{f.kind}, {f.name.toLowerCase()}</option>)}
            </select>
          </div>
          <div>
            <span className="field-label">Lever</span>
            <strong className="ctl-lever">{g.lever}{goal !== "orders" && <span className="tag asm">Assumption</span>}</strong>
          </div>
          {goal === "orders" && (
            <div>
              <label className="field-label" htmlFor="ap-maxd">Largest discount allowed <strong>{maxDiscount}%</strong></label>
              <input id="ap-maxd" type="range" min={1} max={20} step={1} value={maxDiscount} onChange={(e) => setMaxDiscount(Number(e.target.value))} />
            </div>
          )}
          {goal !== "orders" && (
            <div>
              <label className="field-label" htmlFor="ap-max">Most days faster <strong>{maxDays}</strong></label>
              <input id="ap-max" type="range" min={1} max={10} step={1} value={maxDays} onChange={(e) => setMaxDays(Number(e.target.value))} />
            </div>
          )}
        </div>
      </div>
      {error ? <div className="card twin-state" role="alert"><strong>Cannot steer from this month</strong><p>{error.message}</p></div>
        : !data ? <div className="card twin-state" role="status"><strong>Syncing the twin</strong></div>
          : <AutopilotView d={data} />}
    </section>
  );
}

const shown = (goal: Goal, v: number) => (goal === "on_time" ? String(+(v * 100).toFixed(1)) : goal === "orders" ? String(Math.round(v)) : v.toFixed(2));
function parse(goal: Goal, s: string): number | null {
  const v = Number(s);
  if (s.trim() === "" || !Number.isFinite(v)) return null;
  return goal === "on_time" ? v / 100 : v;
}

function AutopilotView({ d }: { d: Autopilot }) {
  const s = d.summary;
  const lever = (v: number) => (d.lever_unit === "%" ? `${v.toFixed(1)}%` : `${v.toFixed(1)} days`);
  const rows = d.rows.map((r) => ({ ...r, target: d.target }));
  const vals = d.rows.flatMap((r) => [r.value, r.baseline]).concat(d.target);
  const lo = Math.min(...vals), hi = Math.max(...vals), pad = (hi - lo) * 0.15 || Math.abs(hi) * 0.02;
  const step = d.unit === "count" ? 100 : d.unit === "ratio" ? 0.01 : 0.05;
  const domain = [Math.floor((lo - pad) / step) * step, Math.ceil((hi + pad) / step) * step];
  return (
    <>
      <div className="twin-stats fwd-summary">
        <article className="card twin-stat"><span className="twin-stat-label">Target</span><strong>{value(d.unit, d.target)}</strong><span className="twin-stat-sub">{d.kind}</span></article>
        <article className={`card twin-stat${s.settle_label ? "" : " alert"}`}><span className="twin-stat-label">Reaches target</span><strong>{s.settle_label ?? "Not within 12 months"}</strong><span className="twin-stat-sub">{s.months_at_limit ? `${s.months_at_limit} months at the lever limit` : "Lever within limits"}</span></article>
        <article className="card twin-stat"><span className="twin-stat-label">{d.lever_name}, average</span><strong>{lever(s.lever_avg)}</strong><span className="twin-stat-sub">Last month {lever(s.lever_last)}</span></article>
        {s.net_sales_change != null
          ? <article className="card twin-stat"><span className="twin-stat-label">Net sales vs outlook</span><strong>{s.net_sales_change >= 0 ? "+" : ""}{(s.net_sales_change * 100).toFixed(1)}%</strong><span className="twin-stat-sub">After the discount</span></article>
          : <article className="card twin-stat"><span className="twin-stat-label">On time and stars, average</span><strong>{value("ratio", s.on_time_avg ?? 0)}, {num(s.stars_avg)}</strong><span className="twin-stat-sub">Next 12 months</span></article>}
      </div>
      <div className="ctl-split ctl-auto">
        <div className="card fwd-chart" aria-label={`${d.goal_label} path`}>
          <div className="twin-legend" aria-hidden="true"><span><i className="sw" style={{ borderTopColor: C.blue }} />With Autopilot</span><span><i className="sw dash" />Outlook</span><span><i className="sw dash" style={{ borderTopColor: "#111827" }} />Target</span></div>
          <ResponsiveContainer width="100%" height={260}>
            <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
              <CartesianGrid stroke={C.grid} vertical={false} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} fontSize={12} />
              <YAxis stroke={C.axis} fontSize={12} tickFormatter={tick(d.unit)} domain={domain} width={56} />
              <Tooltip contentStyle={tip} labelFormatter={(m) => monthShort(String(m))} formatter={(v: number, n: string) => [value(d.unit, v), n]} />
              <Line dataKey="target" name="Target" stroke="#111827" strokeDasharray="6 4" dot={false} isAnimationActive={false} />
              <Line dataKey="baseline" name="Outlook" stroke={C.axis} strokeDasharray="3 3" dot={false} isAnimationActive={false} />
              <Line dataKey="value" name="With Autopilot" stroke={C.blue} strokeWidth={2.5} dot={{ r: 2 }} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
        <div className="card fwd-chart" aria-label={`${d.lever_name} by month`}>
          <div className="twin-legend" aria-hidden="true"><span><i className="sw band" style={{ background: C.green, opacity: 1 }} />{d.lever_name}</span><span><i className="sw band" style={{ background: C.red, opacity: 1 }} />At limit</span></div>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={d.rows} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
              <CartesianGrid stroke={C.grid} vertical={false} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} fontSize={11} />
              <YAxis stroke={C.axis} fontSize={11} unit={d.lever_unit === "%" ? "%" : "d"} width={40} />
              <Tooltip contentStyle={tip} labelFormatter={(m) => monthShort(String(m))} formatter={(v: number) => [lever(v), d.lever_name]} />
              <Bar dataKey="lever" isAnimationActive={false}>{d.rows.map((r) => <Cell key={r.month} fill={r.at_limit ? C.red : C.green} />)}</Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </>
  );
}

// ------------------------------------------------------------------ page
export function ControlPage() {
  const [rule, setRule] = useState("SIMC");
  const [kind, setKind] = useState("PI-AW");
  const { data: setup, error, refetch } = useControlSetup(rule);
  if (error) {
    return error.kind === "preparing" ? <LoadingState preparing subject="PI control" />
      : <ErrorState error={error} onRetry={() => void refetch()} short="PI control" />;
  }
  if (!setup) return <LoadingState preparing={false} subject="PI control" />;
  const use = (k: string) => { setKind(k); document.getElementById("ctl-auto")?.scrollIntoView({ behavior: "smooth", block: "start" }); };
  return (
    <>
      <header className="page-head">
        <div>
          <h1>PI Control</h1>
          <p className="page-sub">Steer orders, delivery and reviews toward a target</p>
        </div>
        <div className="ctl-rule">
          <label className="field-label" htmlFor="ctl-rule">Tuning</label>
          <select id="ctl-rule" value={rule} onChange={(e) => setRule(e.target.value)}>
            {setup.rules.map((r) => <option key={r.id} value={r.id}>{r.label}: {r.plain}</option>)}
          </select>
        </div>
      </header>
      <Autopilot setup={setup} rule={rule} kind={kind} onKind={setKind} />
      <Compare rule={rule} />
      <Family setup={setup} onUse={use} />
    </>
  );
}
