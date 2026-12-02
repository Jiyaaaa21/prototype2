import type { PerfKPI } from "../api/types";

export function PerfKpiCard({ kpi }: { kpi: PerfKPI }) {
  return (
    <article className="card kpi" aria-label={kpi.name}>
      <h3>{kpi.name}</h3>
      <div className="kpi-value">{kpi.value_text}</div>
      <div className="kpi-line"><span className="tag obs">{kpi.availability}</span></div>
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
