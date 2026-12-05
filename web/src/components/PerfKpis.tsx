import type { PerfKPI } from "../api/types";
import { useExplain } from "./PageGuide";

export function PerfKpiCard({ kpi }: { kpi: PerfKPI }) {
  const explain = useExplain();
  return (
    <article className="card kpi" aria-label={kpi.name}>
      <h3>{kpi.name}</h3>
      <div className="kpi-value">{kpi.value_text}</div>
      <p className="kpi-plain">{kpi.plain}</p>
      <div className="kpi-line"><span className="tag obs" title={explain(kpi.availability)}>{kpi.availability}</span></div>
      <details>
        <summary>About this KPI</summary>
        <p>{kpi.definition}</p>
        <p>{kpi.limitation}</p>
        <p>Evidence: {kpi.evidence}. Based on {kpi.sample_size.toLocaleString("en-US")} records.</p>
      </details>
    </article>
  );
}

export function PerfKpiGrid({ kpis, label }: { kpis: PerfKPI[]; label: string }) {
  return (
    <div className="kpi-grid" role="group" aria-label={label}>
      {kpis.map((k) => <PerfKpiCard key={k.key} kpi={k} />)}
    </div>
  );
}
