import { useState } from "react";
import { CartesianGrid, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts";
import { Tabs } from "./Tabs";
import { useExplain } from "./PageGuide";
import { Sentences } from "./Sentences";
import { compactMoney, integer, monthLabel, signed } from "../format";
import type { Lens, MonthlyPoint, RankedKPI, TopKPIs } from "../api/types";

const TABS: { id: Lens; label: string }[] = [
  { id: "overall", label: "What moves net sales" },
  { id: "satisfaction", label: "What moves customer satisfaction" },
];
const IMPACT: Record<string, string> = { High: "hi", Medium: "md", Low: "lo" };
const NO_EFFECT = "No measurable effect";          // the card stays and the details still explain it; the title row just does not announce it
const EVIDENCE: Record<string, string> = { "Empirically validated": "obs", "Model-based estimate": "ext", "Insufficient evidence": "asm" };

export function RankedCard({ r }: { r: RankedKPI }) {
  const explain = useExplain();
  return (
    <article className="card rank-card" aria-label={`${r.rank}. ${r.name}`}>
      <div className="card-head">
        <span className="num" aria-hidden="true">{r.rank}</span>
        <h3>{r.name}</h3>
        {r.impact_level !== NO_EFFECT && <span className={`badge ${IMPACT[r.impact_level] ?? "lo"}`} title={explain(r.impact_level)}>{r.impact_level}</span>}
        <span className="push">{r.current_value}</span>
      </div>
      {(r.impact_level !== NO_EFFECT || r.direction !== "No measurable direction") && <p className="dir">{r.direction}</p>}
      <details>
        <summary>Why, evidence and suggested action</summary>
        {r.measure_plain && <div className="row"><b>What the data shows</b><p>{r.measure_plain}</p></div>}
        <div className="row"><b>Why</b><Sentences text={r.explanation} /></div>
        <div className="row"><b>Suggested action</b><Sentences text={r.recommended_action} /></div>
        <p className="meta"><b>Parts of the business affected:</b> {r.affected_components.join(", ")}</p>
        <span className={`tag ${EVIDENCE[r.evidence] ?? "asm"}`} title={explain(r.evidence)}>{r.evidence}</span>
      </details>
    </article>
  );
}

// ---------------------------------------------------------------- how strong is each link
type Kind = { heading: string; down: string; up: string; show: (v: number) => string };
const KINDS: Record<string, Kind> = {
  "share of month-to-month variance in net GMV": { heading: "How much of the ups and downs in net sales each factor explains", down: "Moves against sales", up: "Moves with sales", show: (v) => `${Math.round(v * 100)}%` },
  "standardised effect on review score": { heading: "How each factor changes customer satisfaction", down: "Lowers satisfaction", up: "Raises satisfaction", show: (v) => signed(v, 2) },
  "difference in 180-day repeat rate": { heading: "Effect on customers buying again within 6 months", down: "Fewer repeat buyers", up: "More repeat buyers", show: (v) => signed(v, 3) },
};
const real = (r: RankedKPI) => r.measure.ci[0] > 0 || r.measure.ci[1] < 0;       // the likely range excludes zero

function groupsOf(rows: RankedKPI[]) {
  const by = new Map<string, RankedKPI[]>();
  for (const r of rows.filter(real)) by.set(r.measure.quantity, [...(by.get(r.measure.quantity) ?? []), r]);
  return [...by.entries()];
}

export function StrengthBars({ rows }: { rows: RankedKPI[] }) {
  const groups = groupsOf(rows);
  if (groups.reduce((n, [, g]) => n + g.length, 0) < 2) return null;              // one bar alone says nothing a card does not
  return (
    <section className="card strength" aria-labelledby="strength-title">
      <h3 id="strength-title">How strongly each factor moves it</h3>
      {groups.map(([q, g]) => {
        const k = KINDS[q] ?? { heading: q, down: "Lowers it", up: "Raises it", show: (v: number) => signed(v, 2) };
        const top = Math.max(...g.map((r) => Math.abs(r.measure.estimate)));
        return (
          <div key={q} className="sgroup" role="group" aria-label={k.heading}>
            <h4>{k.heading}</h4>
            <div className="shead"><span>{"◀"} {k.down}</span><span>{k.up} {"▶"}</span></div>
            {g.map((r) => {
              const e = r.measure.estimate;
              return (
                <div key={r.key} className="srow" title={`Likely range ${k.show(r.measure.ci[0])} to ${k.show(r.measure.ci[1])}`}>
                  <span className="sname">{r.name}</span>
                  <div className="saxis"><i className={e < 0 ? "neg" : "pos"} style={{ width: `${(Math.abs(e) / top) * 50}%` }} /></div>
                  <b className={e < 0 ? "neg" : "pos"}>{k.show(e)}</b>
                </div>
              );
            })}
          </div>
        );
      })}
    </section>
  );
}

// ---------------------------------------------------------------- month by month
type Dot = { month: string; x: number; y: number };
const SCATTER = {
  overall: { title: "Sales rise and fall with the number of orders", x: "orders" as const, y: "net_gmv" as const, xName: "Orders in the month", yName: "Net sales", fx: integer, fy: compactMoney, vx: integer, vy: (v: number) => `R$ ${integer(v)}` },
  satisfaction: { title: "Months with more on-time deliveries score higher", x: "on_time_rate" as const, y: "satisfaction" as const, xName: "Orders delivered on time", yName: "Average review score", fx: (v: number) => `${Math.round(v * 100)}%`, fy: (v: number) => v.toFixed(1), vx: (v: number) => `${(v * 100).toFixed(1)}%`, vy: (v: number) => `${v.toFixed(2)} out of 5` },
};

export function MonthScatter({ lens, monthly, latest }: { lens: Lens; monthly: MonthlyPoint[]; latest: number }) {
  const c = lens === "satisfaction" ? SCATTER.satisfaction : SCATTER.overall;
  const rows = monthly.filter((m) => m.in_window);
  const dots: Dot[] = rows.flatMap((m) => (m[c.x] === null || m[c.y] === null ? [] : [{ month: m.month, x: m[c.x] as number, y: m[c.y] as number }]));
  const recent = new Set(rows.slice(-latest).map((m) => m.month));
  const old = dots.filter((d) => !recent.has(d.month));
  const now = dots.filter((d) => recent.has(d.month));
  return (
    <figure className="card chart scatter" role="group" aria-label={c.title}>
      <h3>{c.title}</h3>
      <div style={{ width: "100%", height: 300 }}>
        <ResponsiveContainer>
          <ScatterChart margin={{ top: 8, right: 16, left: 8, bottom: 24 }}>
            <CartesianGrid stroke="#E5E7EB" />
            <XAxis type="number" dataKey="x" name={c.xName} tickFormatter={c.fx} stroke="#6B7280" domain={lens === "overall" ? [0, "auto"] : ["auto", "auto"]} label={{ value: c.xName, position: "insideBottom", offset: -14, fill: "#a6acbb" }} />
            <YAxis type="number" dataKey="y" name={c.yName} tickFormatter={c.fy} stroke="#6B7280" width={72} domain={lens === "overall" ? [0, "auto"] : ["auto", "auto"]} />
            <Tooltip cursor={{ strokeDasharray: "3 3" }} contentStyle={{ background: "#FFFFFF", border: "1px solid #E5E7EB", borderRadius: 8 }}
              content={({ payload }) => {
                const d = payload?.[0]?.payload as Dot | undefined;
                return d ? <div className="tt"><b>{monthLabel(d.month)}</b><div>{c.vx(d.x)}</div><div>{c.vy(d.y)}</div></div> : null;
              }} />
            <Scatter name="Earlier months" data={old} fill="#5b8cff" fillOpacity={0.8} />
            <Scatter name="Latest months" data={now} fill="#f2c14e" />
          </ScatterChart>
        </ResponsiveContainer>
      </div>
      <figcaption className="legend"><span className="key earlier">Each dot is one month</span><span className="key latest-dot">Latest {latest} months</span></figcaption>
    </figure>
  );
}

export function TopKpis({ data, monthly, latest }: { data: TopKPIs; monthly: MonthlyPoint[]; latest: number }) {
  const [lens, setLens] = useState<Lens>("overall");
  const rows = data.lenses[lens];
  const bars = groupsOf(rows).reduce((n, [, g]) => n + g.length, 0) >= 2;
  return (
    <section className="section" aria-labelledby="top-title">
      <div className="section-head">
        <h2 id="top-title">What drives the business</h2>
        <Tabs tabs={TABS} value={lens} onChange={setLens} label="Ranking view" idPrefix="tab" panelId="top-panel" />
      </div>
      <div className="takeaways">{data.headline.map((h) => <p key={h} className="headline">{h}</p>)}</div>
      <div id="top-panel" role="tabpanel" aria-labelledby={`tab-${lens}`} className="stack grid2 drivers">
        {rows.map((r) => <RankedCard key={r.key} r={r} />)}
      </div>
      <div className={`visual${bars ? " two" : ""}`}>
        <MonthScatter lens={lens} monthly={monthly} latest={latest} />
        <StrengthBars rows={rows} />
      </div>
    </section>
  );
}
