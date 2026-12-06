import { ArrowDown, ArrowRight, ArrowUp } from "lucide-react";
import { useState } from "react";
import { NavLink } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useDrivers, useDriversSim } from "../../api/hooks";
import type { SliceSel } from "../../api/client";
import type { Drivers, DriversSim, DriversSimRequest, DrvAdvice, DrvNode } from "../../api/types";
import { compactMoney, integer, monthShort, percent, signed } from "../../format";
import { Drawer } from "../Drawer";
import { Sparkline } from "../KpiCards";
import { C, tip } from "../TrendCharts";
import { useTwinClock } from "../TwinClock";
import { Lever } from "../whatif/Lever";
import { QualityView } from "./QualityView";

// Formatting only: every number is the API's.
const LOWER_IS_BETTER = new Set(["delivery_days", "late_share", "issue_rate"]);
export function fmt(unit: DrvNode["unit"], v: number): string {
  switch (unit) {
    case "BRL": return Math.abs(v) >= 10_000 ? compactMoney(v) : `R$ ${v.toFixed(2)}`;
    case "count": return integer(v);
    case "ratio": return percent(v);
    case "days": return `${v.toFixed(1)} days`;
    case "score": return v.toFixed(2);
    default: return v.toFixed(2);
  }
}
function changeText(n: DrvNode): string {
  if (n.change_kind === "relative") return `${signed(n.change * 100, 1)}%`;
  return n.unit === "ratio" ? `${signed(n.change * 100, 1)} pts` : signed(n.change, 2);
}
function tone(n: DrvNode): string {
  if (Math.abs(n.change) < 0.005) return "none";
  const up = n.change > 0;
  return (LOWER_IS_BETTER.has(n.key) ? !up : up) ? "good" : "bad";
}

/** Which lever a box moves, and how its value reads with the changes. */
const NODE_LEVER: Record<string, SimKey> = { first_orders: "new_customers_pct", repeat_orders: "repeat_pct", items_per_order: "items_pct",
  price_per_item: "price_pct", completion: "completion_pts", delivery_days: "faster_days", issue_rate: "fix_sellers_pct" };
type Sim = DriversSim;
function projected(n: DrvNode, s: Levers, r: Sim | undefined): number | null {
  const pair = (r as unknown as Record<string, unknown> | undefined)?.[n.key] as number[] | null | undefined;
  if (Array.isArray(pair)) return Math.abs(pair[1] - pair[0]) > 1e-9 ? pair[1] : null;
  const lever = NODE_LEVER[n.key];
  const v = lever ? s[lever] : 0;
  if (!v) return null;
  if (n.key === "delivery_days") return Math.max(n.value - v, 0);
  return n.value * (1 + v / 100);
}

function Node({ n, wide = false, s, r, onLever, onOpen }: {
  n: DrvNode; wide?: boolean; s: Levers; r: Sim | undefined; onLever: (k: SimKey, v: number) => void; onOpen: (n: DrvNode) => void;
}) {
  const next = projected(n, s, r);
  const lever = NODE_LEVER[n.key];
  const step = lever === "faster_days" ? 1 : lever === "completion_pts" ? 0.5 : lever === "fix_sellers_pct" ? 10 : 5;
  const lim = lever === "faster_days" ? [0, 10] : lever === "completion_pts" ? [-2, 5] : lever === "fix_sellers_pct" ? [0, 100] : [-30, 30];
  const better = next == null ? null : LOWER_IS_BETTER.has(n.key) ? next < n.value : next > n.value;
  return (
    <article className={`card drv-node${wide ? " wide" : ""}${next != null ? " moved" : ""}`} aria-label={n.name}>
      <button type="button" className="drv-open" onClick={() => onOpen(n)} aria-label={`Open ${n.name}`}>
        <span className="twin-stat-label">{n.name}</span>
        <strong>{fmt(n.unit, n.value)}{next != null && <span className={`drv-next ${better ? "good" : "bad"}`}> → {fmt(n.unit, next) !== fmt(n.unit, n.value) ? fmt(n.unit, next) : `${signed((next / n.value - 1) * 100, 2)}%`}</span>}</strong>
      </button>
      <div className="cal-foot">
        <span className={`chip small ${tone(n)}`}>{changeText(n)}</span>
        <Sparkline values={n.series.map((p) => p.value)} />
      </div>
      {lever && (
        <div className="drv-step" role="group" aria-label={`Change ${n.name}`}>
          <button type="button" aria-label={`Less ${n.name}`} disabled={s[lever] <= lim[0]} onClick={() => onLever(lever, Math.max(lim[0], +(s[lever] - step).toFixed(2)))}>−</button>
          <span>{readout(lever, s[lever])}</span>
          <button type="button" aria-label={`More ${n.name}`} disabled={s[lever] >= lim[1]} onClick={() => onLever(lever, Math.min(lim[1], +(s[lever] + step).toFixed(2)))}>+</button>
        </div>
      )}
    </article>
  );
}

/** A box opened: its months, and the boxes under it that moved it. */
function NodePanel({ n, d, onClose }: { n: DrvNode; d: Drivers; onClose: () => void }) {
  const kids = d.nodes.filter((k) => k.parent === n.key);
  const rows = n.series.map((p) => ({ month: p.month, v: p.value }));
  return (
    <Drawer title={n.name} onClose={onClose}>
      <p className="mp-lead"><strong>{fmt(n.unit, n.value)}</strong> <span className={`chip ${tone(n)}`}>{changeText(n)}</span> against {fmt(n.unit, n.previous)} in {n.service ? d.periods.svc_prev : d.periods.prev}</p>
      <div style={{ width: "100%", height: 220 }}>
        <ResponsiveContainer>
          <LineChart data={rows} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke={C.grid} />
            <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} fontSize={11} />
            <YAxis tickFormatter={(v: number) => fmt(n.unit, v)} stroke={C.axis} fontSize={11} width={70} domain={["auto", "auto"]} />
            <Tooltip contentStyle={tip} labelFormatter={(m) => monthShort(String(m))} formatter={(v: number) => [fmt(n.unit, v), n.name]} />
            <Line dataKey="v" stroke={C.blue} strokeWidth={2.2} dot={{ r: 2 }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      {n.key === "net_sales" ? (
        <div className="mp-block"><h3>What moved it</h3>
          <ul className="mp-list">{d.moved.bars.map((b) => <li key={b.key}><span>{b.name}</span><b className={b.points >= 0 ? "good" : "bad"}>{signed(b.points * 100, 1)} pts</b></li>)}</ul>
        </div>
      ) : kids.length > 0 && (
        <div className="mp-block"><h3>What it is made of</h3>
          <ul className="mp-list">{kids.map((k) => <li key={k.key}><span>{k.name}</span><b className={tone(k)}>{changeText(k)}</b></li>)}</ul>
        </div>
      )}
    </Drawer>
  );
}

function Tree({ d, s, r, onLever, onReset }: { d: Drivers; s: Levers; r: Sim | undefined; onLever: (k: SimKey, v: number) => void; onReset: () => void }) {
  const [open, setOpen] = useState<DrvNode | null>(null);
  const by = (k: string) => d.nodes.find((x) => x.key === k)!;
  // a function, not a component: the boxes keep their identity (and focus) as values change
  const N = (k: string, wide = false) => <Node key={k} n={by(k)} wide={wide} s={s} r={r} onLever={onLever} onOpen={setOpen} />;
  const changed = Object.values(s).some((v) => v !== 0);
  return (
    <section className="section" aria-labelledby="tree-title">
      <div className="fwd-head">
        <h2 id="tree-title">Driver tree</h2>
        <span className="chip none">{d.periods.cur} vs {d.periods.prev}</span>
        {changed && <button type="button" className="ghost-btn drv-reset" onClick={onReset}>Reset changes</button>}
      </div>
      <div className="drv-tree">
        <div className="drv-sales">
          {N("net_sales", true)}
          <div className="drv-eq" aria-hidden="true">= orders × completed × order value</div>
          <div className="drv-row3">
            <div className="drv-col">{N("orders")}<div className="drv-sub">{N("first_orders")}{N("repeat_orders")}</div></div>
            <div className="drv-col">{N("completion")}</div>
            <div className="drv-col">{N("order_value")}<div className="drv-sub">{N("items_per_order")}{N("price_per_item")}</div></div>
          </div>
        </div>
        <div className="drv-service" role="group" aria-label="Service and quality">
          <span className="twin-stat-label">Service and quality, {d.periods.svc_cur}</span>
          {N("delivery_days")}
          <ArrowDown size={16} className="drv-arrow" aria-hidden="true" />
          {N("late_share")}
          <ArrowDown size={16} className="drv-arrow" aria-hidden="true" />
          {N("stars")}
          <ArrowUp size={16} className="drv-arrow" aria-hidden="true" />
          {N("issue_rate")}
        </div>
      </div>
      {open && <NodePanel n={open} d={d} onClose={() => setOpen(null)} />}
    </section>
  );
}

function Moved({ d }: { d: Drivers }) {
  const rows = [...d.moved.bars.map((b) => ({ name: b.name, v: b.points * 100 })), { name: "Net sales", v: d.moved.change * 100 }];
  return (
    <figure className="card chart" role="group" aria-label="What moved net sales">
      <h3>What moved net sales</h3>
      <div style={{ width: "100%", height: 220 }}>
        <ResponsiveContainer>
          <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 24, left: 8, bottom: 4 }}>
            <CartesianGrid horizontal={false} stroke={C.grid} />
            <XAxis type="number" tickFormatter={(v: number) => `${v.toFixed(0)} pts`} stroke={C.axis} fontSize={11} />
            <YAxis type="category" dataKey="name" width={130} stroke={C.axis} fontSize={12} />
            <ReferenceLine x={0} stroke={C.axis} />
            <Tooltip contentStyle={tip} formatter={(v: number) => [`${signed(v, 1)} pts`, "Change"]} />
            <Bar dataKey="v" isAnimationActive={false} radius={[3, 3, 3, 3]}>
              {rows.map((r, i) => <Cell key={r.name} fill={r.v >= 0 ? C.green : C.red} fillOpacity={i === rows.length - 1 ? 1 : 0.75} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <figcaption>Points of the {signed(d.moved.change * 100, 1)}% change in net sales</figcaption>
    </figure>
  );
}

const TONE: Record<DrvAdvice["tone"], string> = { bad: "Needs action", watch: "Watch", good: "Going well", info: "Opportunity" };
function Advice({ d }: { d: Drivers }) {
  return (
    <section className="section" aria-labelledby="advice-title">
      <h2 id="advice-title">Current condition</h2>
      <div className="drv-advice">
        {d.advice.map((a) => (
          <article key={a.id} className={`card adv ${a.tone}`} aria-label={a.title}>
            <div className="adv-head">
              <span className={`chip small ${a.tone === "bad" ? "bad" : a.tone === "good" ? "good" : "none"}`}>{TONE[a.tone]}</span>
              <span className="tag obs">{a.evidence}</span>
            </div>
            <h3>{a.title}</h3>
            <p className="adv-finding">{a.finding}</p>
            <p className="adv-action"><ArrowRight size={14} aria-hidden="true" /> {a.action}</p>
            {a.link && <NavLink className="link-button" to={a.link.path}>{a.link.label}</NavLink>}
            {a.source && <p className="adv-source">{a.source}</p>}
          </article>
        ))}
      </div>
    </section>
  );
}

type SimKey = Exclude<keyof DriversSimRequest, "as_of" | "category" | "customer_state" | "seller_state">;
type Levers = Record<SimKey, number>;
const START: Levers = { new_customers_pct: 0, repeat_pct: 0, items_pct: 0, price_pct: 0, completion_pts: 0, faster_days: 0, fix_sellers_pct: 0 };
const readout = (key: string, v: number) =>
  key === "faster_days" && v === 0 ? "No change" : v === 0 ? "0%" : key === "faster_days" ? `${v} days faster` : key === "fix_sellers_pct" ? `${v}% fixed` : key === "completion_pts" ? `${signed(v, 1)} pts` : `${signed(v, 0)}%`;

function Simulator({ d, s, setS, r }: { d: Drivers; s: Levers; setS: (s: Levers) => void; r: DriversSim | undefined }) {
  const tiles: Array<[string, DrvNode["unit"], number[] | undefined, boolean]> = [
    ["Net sales, 3 months", "BRL", r?.net_sales, false], ["Orders", "count", r?.orders, false],
    ["Order value", "BRL", r?.order_value, false], ["Late deliveries", "ratio", r?.late_share, true], ["Review stars", "score", r?.stars, false],
    ["Low reviews, on-time", "ratio", r?.issue_rate ?? undefined, true],
  ];
  return (
    <section className="section" aria-labelledby="sim-title">
      <div className="fwd-head">
        <h2 id="sim-title">Change a driver</h2>
        <span className="chip none">{d.periods.cur}</span>
      </div>
      <div className="card fwd-levers">
        <div className="fwd-lever-row drv-levers">
          {d.levers.map((l) => (
            <Lever key={l.key} slider={l} value={s[l.key as SimKey]} onChange={(v) => setS({ ...s, [l.key]: v })} format={(v) => readout(l.key, v)} />
          ))}
        </div>
        <div className="fwd-lever-foot"><button type="button" className="ghost-btn" onClick={() => setS(START)}>Reset</button></div>
      </div>
      <div className="drv-results" role="group" aria-label="With your changes">
        {tiles.map(([name, unit, pair, lower]) => {
          const ch = pair ? (unit === "ratio" || unit === "score" ? pair[1] - pair[0] : pair[0] ? pair[1] / pair[0] - 1 : 0) : 0;
          const good = lower ? ch < 0 : ch > 0;
          const text = unit === "ratio" ? `${signed(ch * 100, 1)} pts` : unit === "score" ? signed(ch, 2) : `${signed(ch * 100, 1)}%`;
          return (
            <div key={name} className="card twin-stat">
              <span className="twin-stat-label fwd-name">{name}</span>
              <strong>{pair ? fmt(unit, pair[1]) : "–"}</strong>
              <span className="twin-stat-sub"><span className={`chip small ${Math.abs(ch) < 1e-6 ? "none" : good ? "good" : "bad"}`}>{text}</span> vs {pair ? fmt(unit, pair[0]) : "–"}</span>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function Worth({ d }: { d: Drivers }) {
  const sens = d.sensitivity.map((x) => ({ ...x, v: x.net_change * 100 }));
  return (
    <figure className="card chart" role="group" aria-label="What a typical change is worth">
        <h3>What a typical change is worth</h3>
        <ol className="drv-sens">
          {sens.map((x) => {
            const top = Math.max(...sens.map((y) => Math.abs(y.v)), 0.01);
            return (
              <li key={x.key}>
                <span className="drv-sens-label">{x.label}</span>
                <span className="drv-sens-track"><i className={x.v >= 0 ? "up" : "down"} style={{ width: `${(Math.abs(x.v) / top) * 100}%` }} /></span>
                <span className="drv-sens-value">{x.key === "faster" ? `${signed(x.stars_change, 2)} stars` : `${signed(x.v, 1)}%`}</span>
                <span className="tag obs">{x.evidence}</span>
              </li>
            );
          })}
        </ol>
        <figcaption>Effect on net sales over {d.periods.cur}; price reaction {d.elasticity.toFixed(2)}</figcaption>
      </figure>
  );
}

/** "What drives sales": the driver tree, what moved, current condition and the driver simulator, at the twin-clock month. */
export function DriversView({ slice }: { slice?: SliceSel }) {
  const { asOf } = useTwinClock();
  const { data, error } = useDrivers(asOf, slice);
  const [s, setS] = useState<Levers>(START);
  const changed = Object.values(s).some((v) => v !== 0);
  const { data: r } = useDriversSim({ ...s, as_of: asOf, ...slice });
  if (error && error.kind !== "preparing") return <div className="card twin-state" role="alert"><strong>Cannot show the drivers</strong><p>{error.message}</p></div>;
  if (!data) return <div className="card twin-state" role="status" aria-live="polite"><strong>Working out what drives sales</strong></div>;
  return (
    <div className="stack">
      {data.slice?.few && <p className="slice-note" role="status">Only {data.slice.orders_recent.toLocaleString("en-US")} orders in the latest 3 months for {data.slice.label}: changes this small can be chance.</p>}
      <Tree d={data} s={s} r={changed ? r : undefined} onLever={(k, v) => setS({ ...s, [k]: v })} onReset={() => setS(START)} />
      <Advice d={data} />
      <div className="grid2 drv-mid">
        <Moved d={data} />
        <Worth d={data} />
      </div>
      <QualityView q={data.quality} />
      <Simulator d={data} s={s} setS={setS} r={r} />
    </div>
  );
}
