import type { Compare, KPI } from "../api/types";

function Chip({ c, small }: { c: Compare; small?: boolean }) {
  return <span className={`chip ${c.direction}${small ? " small" : ""}`}>{c.change_text}</span>;
}

export function KpiCard({ kpi, months }: { kpi: KPI; months: number }) {
  const prev = kpi.vs_previous;
  const year = kpi.vs_last_year;
  return (
    <article className="card kpi" aria-label={kpi.name}>
      <h3>{kpi.name}</h3>
      <div className="kpi-value">{kpi.value_text}</div>
      {kpi.net_gmv_text && <div className="kpi-extra">{kpi.net_gmv_text}</div>}
      <div className="kpi-line">
        {prev.valid && prev.change_text ? (
          <><Chip c={prev} /> <span>vs previous {months} months</span></>
        ) : (
          <span title={prev.reason ?? undefined}>Comparison unavailable</span>
        )}
      </div>
      {year.valid && year.change_text && (
        <div className="kpi-line"><Chip c={year} small /> <span>vs same months last year</span></div>
      )}
      <details>
        <summary>About this KPI</summary>
        <p>{kpi.definition}</p>
        <p>{kpi.limitation}</p>
        <p>Evidence: {kpi.evidence}. Based on {kpi.sample_size.toLocaleString("en-US")} {kpi.key === "satisfaction" ? "reviewed orders" : "orders"}.</p>
      </details>
    </article>
  );
}

export function KpiCards({ kpis, months }: { kpis: KPI[]; months: number }) {
  return (
    <div className="kpi-grid">
      {kpis.map((k) => <KpiCard key={k.key} kpi={k} months={months} />)}
    </div>
  );
}
