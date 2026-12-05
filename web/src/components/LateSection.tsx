import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useLate } from "../api/hooks";
import type { Late } from "../api/types";
import { Drawer } from "./Drawer";
import { LateCheck } from "./LateCheck";
import { useExplain } from "./PageGuide";
import { BarList, Panel } from "./Product";
import { Facts } from "./SalesCustomers";
import { ErrorState, LoadingState } from "./StateViews";

const SHADE = ["#5ad1e6", "#5b8cff", "#f2c14e", "#f28b8b"];
const n = (v: number) => v.toLocaleString("en-US");

function Tag({ label }: { label: string }) {
  const explain = useExplain();
  return <span className="tag obs" title={explain(label)}>{label}</span>;
}

function BandChart({ bands, onOpen }: { bands: Late["bands"]; onOpen: (label: string) => void }) {
  return (
    <Panel title="Orders that were late, by risk group" height={260}>
      <ResponsiveContainer>
        <BarChart data={bands} margin={{ top: 8, right: 8, left: 8, bottom: 8 }}>
          <CartesianGrid vertical={false} stroke="#E5E7EB" />
          <XAxis dataKey="label" stroke="#6B7280" />
          <YAxis tickFormatter={(v: number) => `${(v * 100).toFixed(0)}%`} stroke="#6B7280" width={50} />
          <Tooltip cursor={{ fill: "rgba(15,23,42,.06)" }} contentStyle={{ background: "#FFFFFF", border: "1px solid #E5E7EB", borderRadius: 8 }}
            formatter={(_v: number, _n: string, item: { payload?: Late["bands"][number] }) => [item.payload ? `${item.payload.rate_text} (${item.payload.range_text}) of ${n(item.payload.orders)} orders` : "", "Late"]} />
          <Bar dataKey="rate" name="Late" isAnimationActive={false} radius={[4, 4, 0, 0]} style={{ cursor: "pointer" }} onClick={(d: { label?: string }) => d.label && onOpen(d.label)}>
            {bands.map((_, i) => <Cell key={i} fill={SHADE[i % SHADE.length]} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </Panel>
  );
}

/** The detail behind the risk model: its other sentence, the scores, how it was tested and what to keep in mind. */
function Reliability({ d, onClose }: { d: Late; onClose: () => void }) {
  return (
    <Drawer title="How reliable is this?" onClose={onClose}>
      {d.headline.slice(1).map((t, i) => <p key={i}>{t}</p>)}
      <div className="dpart"><h3>What counts as late</h3><p>{d.definition}</p></div>
      {d.scores && <p>The model rated a late order riskier {d.scores.model} of the time; the route table {d.scores.baseline}. The gain is {d.scores.gain}.</p>}
      {d.probability_note && <p>{d.probability_note}</p>}
      <div className="dpart"><h3>How it was tested</h3><p>{d.how}</p></div>
      <Facts rows={d.periods.map((p) => [p.name, `${p.span} · ${n(p.orders)} orders · ${p.late_rate} late`] as [string, string])} />
      <div className="dpart"><h3>What to keep in mind</h3><ul>{d.caveats.map((c, i) => <li key={i}>{c}</li>)}</ul></div>
    </Drawer>
  );
}

function Rankings({ rankings }: { rankings: Late["rankings"] }) {
  const [id, setId] = useState(rankings[0].id);
  const [open, setOpen] = useState<string | null>(null);
  const r = rankings.find((x) => x.id === id) ?? rankings[0];
  const row = r.rows.find((x) => x.label === open);
  return (
    <div className="card" role="group" aria-label={r.title}>
      <div className="chart-head">
        <h3>{r.title}</h3>
        <div className="seg" role="group" aria-label="Ranking shown">
          {rankings.map((x) => <button key={x.id} type="button" aria-pressed={x.id === r.id} onClick={() => { setId(x.id); setOpen(null); }}>{x.id === "routes" ? "Routes" : x.id === "sellers" ? "Sellers" : "Categories"}</button>)}
        </div>
      </div>
      <p className="caption">{r.caption}</p>
      <BarList label={`${r.title}, by late rate`} tone="red" onOpen={setOpen}
        rows={r.rows.map((x) => ({ id: x.label, label: x.label, value: x.rate, text: x.rate_text }))} />
      {row && (
        <Drawer title={row.label} kicker={row.detail ? <span className="caption">{row.detail}</span> : undefined} onClose={() => setOpen(null)}>
          <Facts rows={[["Orders", n(row.orders)], ["Late", n(row.late)], ["Late rate", row.rate_text], ["Likely range", row.range_text], ["Latest 3 months", row.recent_text]]} />
        </Drawer>
      )}
    </div>
  );
}

export function LateSection() {
  const { data, error, isPending, refetch } = useLate();
  const [why, setWhy] = useState(false);
  const [band, setBand] = useState<string | null>(null);
  if (error) {
    return error.kind === "preparing"
      ? <LoadingState preparing subject="late-delivery risk" />
      : <ErrorState error={error} onRetry={() => void refetch()} short="late-delivery risk" />;
  }
  if (isPending || !data) return <LoadingState preparing={false} subject="late-delivery risk" />;
  const b = data.bands.find((x) => x.label === band);

  return (
    <section className="section" aria-labelledby="late-title">
      <h2 id="late-title">Late-delivery risk <Tag label={data.evidence_model} /></h2>
      <div className="card hero">
        <p className="pred-main">{data.headline[0]}</p>
        <button type="button" className="ghost-btn" onClick={() => setWhy(true)}>How reliable is this?</button>
      </div>
      {data.status === "validated" && data.scores && (
        <>
          <div className="grid2">
            <BandChart bands={data.bands} onOpen={setBand} />
            <section className="card" aria-labelledby="bands-title">
              <h3 id="bands-title">Risk groups</h3>
              <BarList label="Risk groups by late rate" tone="amber" onOpen={setBand}
                rows={data.bands.map((x) => ({ id: x.label, label: x.label, value: x.rate, text: x.rate_text }))} />
              <p className="caption">Observed rates <Tag label={data.evidence_observed} /></p>
            </section>
          </div>
          {data.calculator && <LateCheck calc={data.calculator} bands={data.bands} />}
        </>
      )}
      <h2 className="late-sub">Where late deliveries have happened <Tag label={data.evidence_observed} /></h2>
      <Rankings rankings={data.rankings} />
      {why && <Reliability d={data} onClose={() => setWhy(false)} />}
      {b && (
        <Drawer title={`${b.label} risk group`} onClose={() => setBand(null)}>
          <Facts rows={[["Orders", n(b.orders)], ["Late", n(b.late)], ["Late rate", b.rate_text], ["Likely range", b.range_text]]} />
        </Drawer>
      )}
    </section>
  );
}
