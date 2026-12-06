import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useLate } from "../api/hooks";
import type { Late } from "../api/types";
import { Drawer } from "./Drawer";
import { LateCheck } from "./LateCheck";
import { useExplain } from "./PageGuide";
import { Panel } from "./Product";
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


/** Each row: its likely range as a faint band and its late rate as a marker, on one shared scale, with its order count. */
function RangeList({ label, rows, onOpen }: { label: string; rows: Late["rankings"][number]["rows"]; onOpen: (id: string) => void }) {
  const top = Math.max(...rows.map((r) => r.high ?? r.rate), 0.0001);
  const pct = (v: number) => `${(v / top) * 100}%`;
  return (
    <ol className="range-list" aria-label={label}>
      {rows.map((r) => (
        <li key={r.label}>
          <button type="button" className="row-btn range-row" onClick={() => onOpen(r.label)} aria-label={`${r.label}: ${r.rate_text} of ${n(r.orders)} orders`}>
            <span className="range-label">{r.label}</span>
            <span className="range-track" aria-hidden="true">
              {r.low !== null && r.high !== null && r.low !== undefined && r.high !== undefined && <i className="range-band" style={{ left: pct(r.low), width: pct(r.high - r.low) }} />}
              <i className="range-dot" style={{ left: pct(r.rate) }} />
            </span>
            <span className="range-value">{r.rate_text}<small>{n(r.orders)} orders</small></span>
          </button>
        </li>
      ))}
    </ol>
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
      <RangeList label={`${r.title}, by late rate`} rows={r.rows} onOpen={setOpen} />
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
      </div>
      {data.status === "validated" && data.scores && (
        <>
          <BandChart bands={data.bands} onOpen={setBand} />
          {data.calculator && <LateCheck calc={data.calculator} bands={data.bands} />}
        </>
      )}
      <h2 className="late-sub">Where late deliveries have happened <Tag label={data.evidence_observed} /></h2>
      <Rankings rankings={data.rankings} />
      {b && (
        <Drawer title={`${b.label} risk group`} onClose={() => setBand(null)}>
          <Facts rows={[["Orders", n(b.orders)], ["Late", n(b.late)], ["Late rate", b.rate_text], ["Likely range", b.range_text]]} />
        </Drawer>
      )}
    </section>
  );
}
