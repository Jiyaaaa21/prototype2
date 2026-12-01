import { useRef, useState } from "react";
import type { KeyboardEvent } from "react";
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
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});

  function onKeyDown(e: KeyboardEvent<HTMLButtonElement>, index: number) {
    const move = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: TABS.length - 1 }[e.key];
    if (move === undefined) return;
    e.preventDefault();
    const next = TABS[(move + TABS.length) % TABS.length];
    setLens(next.id);
    refs.current[next.id]?.focus();
  }

  return (
    <section className="section" aria-labelledby="top-title">
      <h2 id="top-title">What impacts your business the most?</h2>
      {data.headline.map((h) => <p key={h} className="headline">{h}</p>)}
      <div role="tablist" aria-label="Ranking view" className="tabs">
        {TABS.map((t, i) => (
          <button key={t.id} id={`tab-${t.id}`} role="tab" type="button" className="tab" aria-selected={lens === t.id}
            aria-controls="top-panel" tabIndex={lens === t.id ? 0 : -1} ref={(el) => { refs.current[t.id] = el; }}
            onClick={() => setLens(t.id)} onKeyDown={(e) => onKeyDown(e, i)}>
            {t.label}
          </button>
        ))}
      </div>
      <div id="top-panel" role="tabpanel" aria-labelledby={`tab-${lens}`} className="stack">
        {data.lenses[lens].map((r) => <RankedCard key={r.key} r={r} />)}
      </div>
      <p className="caption">{LEGEND}</p>
    </section>
  );
}
