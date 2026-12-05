import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Compare, KPI, YearRow, Years } from "../api/types";
import { monthLabel } from "../format";
import { Drawer } from "./Drawer";
import { C, METRICS, tip } from "./TrendCharts";

const SHORT: Record<string, string> = { gmv: "Sales", orders: "Orders", aov: "Order value", cancellation_rate: "Cancellations", on_time_rate: "On-time", satisfaction: "Satisfaction" };
const ORDER = ["gmv", "orders", "aov", "cancellation_rate", "on_time_rate", "satisfaction"];

/** The label of the row that compares a calendar month ("2018-03") with its partner a year on, or undefined when it has none. */
export function rowForMonth(years: Years, month: string): string | undefined {
  const name = monthLabel(month);
  return years.months.find((r) => r.cells.gmv.period === name || r.cells.gmv.previous_period === name)?.label;
}

function Change({ c }: { c: Compare }) {
  return c.valid && c.change_text ? <span className={`chip ${c.direction}`}>{c.change_text}</span> : <span className="chip none" title={c.reason ?? undefined}>n/a</span>;
}

/** Month by month or quarter by quarter, one year against the year before, on the months both years have. Every figure and sentence is the API's. */
export function YearsView({ years, metric, onMetric, onOpen }: { years: Years; metric: string; onMetric: (key: string) => void; onOpen: (label: string) => void }) {
  const [view, setView] = useState<"months" | "quarters">("months");
  const key = ORDER.includes(metric) ? metric : "gmv";
  const m = METRICS[key];
  const quarters = view === "quarters";
  const rows: YearRow[] = quarters ? years.quarters : years.months;
  const data = rows.map((r) => ({ label: r.label, before: r.cells[key].previous, latest: r.cells[key].current, cell: r.cells[key] }));
  const total = years.kpis[key];
  const open = (s: { activeLabel?: string | number } | null | undefined) => { if (s?.activeLabel !== undefined) onOpen(String(s.activeLabel)); };
  const Tip = ({ active, payload }: { active?: boolean; payload?: { payload: (typeof data)[number] }[] }) => {
    const d = active ? payload?.[0]?.payload : undefined;
    if (!d) return null;
    return (
      <div className="ytip" style={tip}>
        <strong>{d.label}</strong>
        <div>{years.late}: {d.cell.current_text ?? "n/a"}</div>
        <div>{years.early}: {d.cell.previous_text ?? "n/a"}</div>
        {d.cell.change_text && <div className={`ytip-change ${d.cell.direction}`}>{d.cell.change_text}</div>}
      </div>
    );
  };
  return (
    <section className="section" aria-labelledby="years-title">
      <div className="section-head">
        <div>
          <h2 id="years-title">Year on year</h2>
          <p className="page-sub">{years.late} against {years.early}, {years.basis}</p>
        </div>
        <span className="chip evidence" title="Observed historical data, no model involved">{years.evidence}</span>
      </div>
      <ul className="verdict" aria-label="Summary">
        {years.verdict.map((v) => <li key={v.tone} className={`vline ${v.tone}`}>{v.text}</li>)}
      </ul>
      <figure className="card chart" role="group" aria-label={`${m.title.replace(", monthly", "")}: ${years.late} against ${years.early}`}>
        <div className="chart-head">
          <h3>{m.title.replace(", monthly", "")}</h3>
          <div className="ctrls">
            <div className="seg" role="group" aria-label="Measure compared">
              {ORDER.map((k) => <button key={k} type="button" aria-pressed={k === key} onClick={() => onMetric(k)}>{SHORT[k]}</button>)}
            </div>
            {years.quarters.length > 0 && (
              <div className="seg" role="group" aria-label="Period">
                <button type="button" aria-pressed={!quarters} onClick={() => setView("months")}>Months</button>
                <button type="button" aria-pressed={quarters} onClick={() => setView("quarters")}>Quarters</button>
              </div>
            )}
          </div>
        </div>
        <div style={{ width: "100%", height: 300 }}>
          <ResponsiveContainer>
            {quarters ? (
              <BarChart data={data} margin={{ top: 8, right: 8, left: 8, bottom: 8 }} onClick={open} style={{ cursor: "pointer" }}>
                <CartesianGrid vertical={false} stroke={C.grid} />
                <XAxis dataKey="label" stroke={C.axis} />
                <YAxis tickFormatter={m.tick} domain={m.domain} stroke={C.axis} width={70} />
                <Tooltip content={<Tip />} cursor={{ fill: "rgba(15,23,42,.06)" }} />
                <Bar dataKey="before" name={String(years.early)} fill={C.axis} radius={[3, 3, 0, 0]} />
                <Bar dataKey="latest" name={String(years.late)} fill={m.color} radius={[3, 3, 0, 0]} />
              </BarChart>
            ) : (
              <LineChart data={data} margin={{ top: 8, right: 8, left: 8, bottom: 8 }} onClick={open} style={{ cursor: "pointer" }}>
                <CartesianGrid vertical={false} stroke={C.grid} />
                <XAxis dataKey="label" stroke={C.axis} />
                <YAxis tickFormatter={m.tick} domain={m.domain} stroke={C.axis} width={70} />
                <Tooltip content={<Tip />} />
                <Line dataKey="before" name={String(years.early)} stroke={C.axis} strokeDasharray="5 4" strokeWidth={2} dot={false} />
                <Line dataKey="latest" name={String(years.late)} stroke={m.color} strokeWidth={2.4} dot={{ r: 3 }} activeDot={{ r: 5 }} />
              </LineChart>
            )}
          </ResponsiveContainer>
        </div>
        <figcaption className="legend"><span className="key before">{years.early}</span><span className="key latest" style={{ ["--c" as string]: m.color }}>{years.late}</span></figcaption>
      </figure>
      <div className="row2 even">
        <table className="card ytable">
          <caption>{SHORT[key]} by {quarters ? "quarter" : "month"}</caption>
          <thead><tr><th scope="col">{quarters ? "Quarter" : "Month"}</th><th scope="col">{years.early}</th><th scope="col">{years.late}</th><th scope="col">Change</th></tr></thead>
          <tbody>
            {rows.map((r) => {
              const c = r.cells[key];
              return (
                <tr key={r.label}>
                  <th scope="row"><button type="button" className="linkbtn" aria-label={`Open ${r.label}`} onClick={() => onOpen(r.label)}>{r.label}</button></th>
                  <td>{c.previous_text ?? "n/a"}</td><td>{c.current_text ?? "n/a"}</td><td><Change c={c} /></td>
                </tr>
              );
            })}
            <tr className="ytotal"><th scope="row">{years.basis}</th><td>{total.previous_text ?? "n/a"}</td><td>{total.current_text ?? "n/a"}</td><td><Change c={total} /></td></tr>
          </tbody>
        </table>
        <table className="card ytable">
          <caption>Every key number, {years.basis}</caption>
          <thead><tr><th scope="col">Measure</th><th scope="col">{years.early}</th><th scope="col">{years.late}</th><th scope="col">Change</th></tr></thead>
          <tbody>
            {ORDER.map((k) => {
              const c = years.kpis[k];
              return (
                <tr key={k} className={k === key ? "sel" : undefined}>
                  <th scope="row"><button type="button" className="linkbtn" aria-pressed={k === key} aria-label={`Compare ${SHORT[k]}`} onClick={() => onMetric(k)}>{SHORT[k]}</button></th>
                  <td>{c.previous_text ?? "n/a"}</td><td>{c.current_text ?? "n/a"}</td><td><Change c={c} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="ytotals" aria-label={`${SHORT[key]} by calendar year`}>
        {years.totals.map((t) => (
          <div key={t.year} className="card ytot"><span>{t.label}</span><strong>{t.values[key].text}</strong></div>
        ))}
      </div>
    </section>
  );
}

/** One month or quarter, every key number against the same period a year earlier. */
export function PeriodDrawer({ years, label, kpis, onClose }: { years: Years; label: string; kpis: KPI[]; onClose: () => void }) {
  const row = [...years.months, ...years.quarters].find((r) => r.label === label);
  if (!row) return null;
  const first = row.cells[ORDER[0]];
  return (
    <Drawer title={`${first.period} against ${first.previous_period}`} kicker={<span className="chip evidence">{years.evidence}</span>} onClose={onClose}>
      <table className="ytable plain">
        <thead><tr><th scope="col">Measure</th><th scope="col">{first.previous_period}</th><th scope="col">{first.period}</th><th scope="col">Change</th></tr></thead>
        <tbody>
          {ORDER.map((k) => {
            const c = row.cells[k];
            return <tr key={k}><th scope="row">{kpis.find((x) => x.key === k)?.name ?? SHORT[k]}</th><td>{c.previous_text ?? "n/a"}</td><td>{c.current_text ?? "n/a"}</td><td><Change c={c} /></td></tr>;
          })}
        </tbody>
      </table>
    </Drawer>
  );
}

/** One key number in full: what it is, how it compares, and how it ran month by month and quarter by quarter. */
export function KpiDrawer({ kpi, years, months, onClose }: { kpi: KPI; years: Years | null; months: number; onClose: () => void }) {
  const against: [string, Compare][] = [[`Previous ${months} months`, kpi.vs_previous], ["Same months last year", kpi.vs_last_year]];
  const periods = years ? [...years.quarters, ...years.months] : [];
  return (
    <Drawer title={kpi.name} kicker={<span className="chip evidence">{kpi.evidence}</span>} onClose={onClose}>
      <p className="dlead">{kpi.value_text}</p>
      <p>{kpi.definition}</p>
      <p className="muted">{kpi.limitation}</p>
      <table className="ytable plain">
        <caption>Against earlier periods</caption>
        <thead><tr><th scope="col">Against</th><th scope="col">Then</th><th scope="col">Now</th><th scope="col">Change</th></tr></thead>
        <tbody>
          {against.map(([name, c]) => (
            <tr key={name}><th scope="row">{name}</th><td>{c.previous_text ?? "n/a"}</td><td>{c.current_text ?? "n/a"}</td><td><Change c={c} /></td></tr>
          ))}
          {years && <tr><th scope="row">{years.late} against {years.early}, {years.basis}</th><td>{years.kpis[kpi.key].previous_text ?? "n/a"}</td><td>{years.kpis[kpi.key].current_text ?? "n/a"}</td><td><Change c={years.kpis[kpi.key]} /></td></tr>}
        </tbody>
      </table>
      {periods.length > 0 && (
        <table className="ytable plain">
          <caption>Quarter by quarter and month by month</caption>
          <thead><tr><th scope="col">Period</th><th scope="col">{years!.early}</th><th scope="col">{years!.late}</th><th scope="col">Change</th></tr></thead>
          <tbody>
            {periods.map((r) => {
              const c = r.cells[kpi.key];
              return <tr key={r.label}><th scope="row">{r.label}</th><td>{c.previous_text ?? "n/a"}</td><td>{c.current_text ?? "n/a"}</td><td><Change c={c} /></td></tr>;
            })}
          </tbody>
        </table>
      )}
    </Drawer>
  );
}
