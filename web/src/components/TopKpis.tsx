import { useState } from "react";
import { Tabs } from "./Tabs";
import { signed } from "../format";
import type { Lens, RankedKPI, TopKPIs } from "../api/types";

const TABS: { id: Lens; label: string }[] = [
  { id: "overall", label: "What moves net sales" },
  { id: "satisfaction", label: "What moves customer satisfaction" },
];
const IMPACT: Record<string, string> = { High: "hi", Medium: "md", Low: "lo", "No measurable effect": "no" };
const EVIDENCE: Record<string, string> = { "Empirically validated": "obs", "Model-based estimate": "ext", "Insufficient evidence": "asm" };
export const LEGEND =
  "Impact shows how much of the measured movement a KPI accounts for. \u201cNo measurable effect\u201d means the data cannot " +
  "distinguish its effect from zero. These are associations in observed history, not proven causes. " +
  "Rankings for predictive importance and sensitivity to decisions come later.";

export function RankedCard({ r }: { r: RankedKPI }) {
  const [lo, hi] = r.measure.ci;
  return (
    <article className="card rank-card" aria-label={`${r.rank}. ${r.name}`}>
      <div className="card-head">
        <span className="num" aria-hidden="true">{r.rank}</span>
        <h3>{r.name}</h3>
        <span className={`badge ${IMPACT[r.impact_level] ?? "lo"}`}>{r.impact_level}</span>
        <span className="push">{r.current_value}</span>
      </div>
      <p className="dir">{r.direction}</p>
      <p className="row">{r.explanation}</p>
      <p className="meta"><b>Related KPIs:</b> {r.related_kpis.join(", ") || "none measured"}<br /><b>Business components:</b> {r.affected_components.join(", ")}</p>
      <details>
        <summary>Evidence and suggested action</summary>
        <span className={`tag ${EVIDENCE[r.evidence] ?? "asm"}`}>{r.evidence}</span>
        <p className="row"><b>Measured:</b>{r.measure.quantity}: {signed(r.measure.estimate, 3)} (95% interval {signed(lo, 3)} to {signed(hi, 3)}), n={r.measure.n.toLocaleString("en-US")}.</p>
        <p className="row"><b>Suggested action:</b>{r.recommended_action}</p>
      </details>
    </article>
  );
}

export function TopKpis({ data }: { data: TopKPIs }) {
  const [lens, setLens] = useState<Lens>("overall");
  return (
    <section className="section" aria-labelledby="top-title">
      <h2 id="top-title">What impacts your business the most?</h2>
      {data.headline.map((h) => <p key={h} className="headline">{h}</p>)}
      <Tabs tabs={TABS} value={lens} onChange={setLens} label="Ranking view" idPrefix="tab" panelId="top-panel" />
      <div id="top-panel" role="tabpanel" aria-labelledby={`tab-${lens}`} className="stack">
        {data.lenses[lens].map((r) => <RankedCard key={r.key} r={r} />)}
      </div>
      <p className="caption">{LEGEND}</p>
    </section>
  );
}
