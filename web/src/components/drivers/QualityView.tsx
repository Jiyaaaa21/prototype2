import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Drivers } from "../../api/types";
import { integer, percent } from "../../format";
import { C, tip } from "../TrendCharts";

type Q = Drivers["quality"];
type Spots = Q["sellers"];

// Formatting only: every number is the API's.
function Split({ q }: { q: Q }) {
  const s = q.split;
  const total = s.low_late + s.low_on_time;
  const onPct = total ? (s.low_on_time / total) * 100 : 0;
  return (
    <div className="card q-split" role="group" aria-label="Where 1-2 star reviews come from">
      <span className="twin-stat-label">{integer(total)} reviews with 1 or 2 stars</span>
      <div className="q-bar" aria-hidden="true">
        <i className="q-on" style={{ width: `${onPct}%` }} />
        <i className="q-late" style={{ width: `${100 - onPct}%` }} />
      </div>
      <div className="q-bar-legend">
        <span><b className="q-on" />On-time orders <strong>{percent(s.share_on_time)}</strong></span>
        <span><b className="q-late" />Late orders <strong>{percent(1 - s.share_on_time)}</strong></span>
      </div>
      <div className="q-rates">
        <div><span className="twin-stat-sub">Low reviews, on-time orders</span><strong>{s.issue_rate == null ? "–" : percent(s.issue_rate)}</strong></div>
        <div><span className="twin-stat-sub">Low reviews, late orders</span><strong>{s.late_low_rate == null ? "–" : percent(s.late_low_rate)}</strong></div>
      </div>
    </div>
  );
}

function Reasons({ q }: { q: Q }) {
  const r = q.reasons;
  const rows = [...r.reasons.map((x) => ({ name: x.label, v: x.orders, other: false })),
    { name: "Other reasons", v: r.other, other: true }, { name: "No comment", v: r.no_comment, other: true }];
  return (
    <figure className="card chart q-reasons" role="group" aria-label="Complaint reasons">
      <h3>Why on-time orders got 1-2 stars</h3>
      <ResponsiveContainer width="100%" height={rows.length * 34 + 10}>
        <BarChart data={rows} layout="vertical" margin={{ top: 0, right: 48, bottom: 0, left: 0 }}>
          <XAxis type="number" hide />
          <YAxis type="category" dataKey="name" width={170} stroke={C.axis} fontSize={12} tickLine={false} axisLine={false} />
          <Tooltip contentStyle={tip} cursor={{ fill: "rgba(0,0,0,.03)" }} formatter={(v: number) => [`${integer(v)} orders (${percent(v / Math.max(r.low_on_time, 1))})`, "Reviews"]} />
          <Bar dataKey="v" radius={[0, 4, 4, 0]} isAnimationActive={false}>
            {rows.map((x) => <Cell key={x.name} fill={x.other ? "#D1D5DB" : C.amber} />)}
            <LabelList dataKey="v" position="right" fontSize={12} fill={C.axis} formatter={(v: number) => integer(v)} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
      <figcaption>{integer(r.low_on_time)} reviews, {integer(r.with_comment)} with a comment</figcaption>
    </figure>
  );
}

function Hotspots({ title, spots, typical, unit }: { title: string; spots: Spots; typical: number; unit: string }) {
  return (
    <figure className="card q-spots" role="group" aria-label={title}>
      <div className="fwd-head"><h3>{title}</h3>
        <span className="chip none">{spots.flagged ? `${spots.flagged} ${unit}: ${percent(spots.order_share)} of orders, ${percent(spots.low_share)} of low reviews` : "None stand out"}</span>
      </div>
      {spots.rows.length > 0 && (
        <table className="ytable" aria-label={title}>
          <thead><tr><th>Name</th><th>On-time orders</th><th>Low reviews</th><th>Extra vs typical</th></tr></thead>
          <tbody>
            {spots.rows.map((r) => (
              <tr key={r.id}>
                <td>{r.name}</td>
                <td>{integer(r.orders)}</td>
                <td><span className="q-rate"><span className="q-track"><i style={{ width: `${Math.min(r.rate / Math.max(...spots.rows.map((x) => x.rate)), 1) * 100}%` }} /></span><em>{percent(r.rate)}</em></span></td>
                <td>+{integer(r.excess)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <figcaption>Typical: {percent(typical)} of on-time orders get 1-2 stars</figcaption>
    </figure>
  );
}

/** Product and seller quality: low reviews that delivery does not explain, why, and where they concentrate. */
export function QualityView({ q }: { q: Q }) {
  return (
    <section className="section" aria-labelledby="quality-title" id="quality">
      <div className="fwd-head">
        <h2 id="quality-title">Product and seller quality</h2>
        <span className="chip none">{q.period}</span>
      </div>
      <div className="q-top">
        <Split q={q} />
        <Reasons q={q} />
      </div>
      <div className="grid2 q-hot">
        <Hotspots title="Sellers with more low reviews" spots={q.sellers} typical={q.typical_rate} unit="sellers" />
        <Hotspots title="Categories with more low reviews" spots={q.categories} typical={q.typical_rate} unit="categories" />
      </div>
    </section>
  );
}
