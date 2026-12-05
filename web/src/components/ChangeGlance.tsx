import type { Compare, KPI } from "../api/types";

type Row = { kpi: KPI; cells: [Compare, Compare] };
const GROUPS: { id: string; title: string; match: (k: KPI) => boolean }[] = [
  { id: "relative", title: "Change in %", match: (k) => k.vs_previous.change_kind === "relative" },
  { id: "ratio", title: "Change in points", match: (k) => k.vs_previous.change_kind === "absolute" && k.unit === "ratio" },
  { id: "score", title: "Change in score", match: (k) => k.vs_previous.change_kind === "absolute" && k.unit === "score" },
];

function Cell({ c, scale }: { c: Compare; scale: number }) {
  if (!c.valid || c.change === null || !c.change_text) return <td className="na">n/a</td>;
  const width = Math.min(100, (Math.abs(c.change) / scale) * 100);
  return (
    <td>
      <div className={`gbar ${c.direction} ${c.change < 0 ? "neg" : "pos"}`} style={{ ["--w" as string]: `${width / 2}%` }}>
        <span className="gtrack"><span className="gfill" /></span>
        <span className="gtext">{c.change_text}</span>
      </div>
    </td>
  );
}

/** Every key number's change against the previous months and against last year. Each group of like measures has its own scale. */
export function ChangeGlance({ kpis, months }: { kpis: KPI[]; months: number }) {
  return (
    <section className="card glance" aria-labelledby="glance-title">
      <h3 id="glance-title">Change at a glance</h3>
      {GROUPS.map((g) => {
        const rows: Row[] = kpis.filter(g.match).map((kpi) => ({ kpi, cells: [kpi.vs_previous, kpi.vs_last_year] }));
        if (!rows.length) return null;
        const scale = Math.max(...rows.flatMap((r) => r.cells.map((c) => (c.valid && c.change !== null ? Math.abs(c.change) : 0))), 1e-9);
        return (
          <table key={g.id} className="gtable">
            <caption className="sr-only">{g.title}</caption>
            <thead>
              <tr><th scope="col">{g.title}</th><th scope="col">vs previous {months} months</th><th scope="col">vs same months last year</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.kpi.key}>
                  <th scope="row">{r.kpi.name}</th>
                  <Cell c={r.cells[0]} scale={scale} />
                  <Cell c={r.cells[1]} scale={scale} />
                </tr>
              ))}
            </tbody>
          </table>
        );
      })}
    </section>
  );
}
