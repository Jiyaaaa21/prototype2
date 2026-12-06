import { useLinkedChart } from "./Explore";
import { useState } from "react";
import { Area, Bar, BarChart, CartesianGrid, ComposedChart, Legend, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useOutlookDetail } from "../api/hooks";
import type { OdMeasure, OutlookDetail } from "../api/types";
import { integer, monthLabel, monthShort, percent, signed } from "../format";
import { useTwinClock } from "./TwinClock";
import { floorTo, tick, value } from "./TwinAccuracy";
import { C, tip } from "./chartTheme";

// Formatting only: every number is the API's.
const COLOR: Record<string, string> = { orders: C.blue, net_gmv: C.green, on_time_rate: C.cyan, satisfaction: C.amber, aov: C.violet, cancellation_rate: C.red, issue_rate: "#f59e0b" };

/** A change: share for totals and order value, points for rates, plain for stars. */
function change(m: OdMeasure, v: number | null): string {
  if (v == null) return "–";
  if (m.unit === "ratio") return `${signed(v * 100, 1)} pts`;
  if (m.unit === "score") return signed(v, 2);
  return `${signed(v * 100, 1)}%`;
}
const delta = (m: OdMeasure, a: number, b: number) => (m.unit === "ratio" || m.unit === "score" ? a - b : b ? a / b - 1 : 0);
const toneOf = (m: OdMeasure, d: number) => (Math.abs(d) < 1e-9 ? "none" : (m.lower_is_better ? d < 0 : d > 0) ? "good" : "bad");
const missText = (m: OdMeasure) =>
  m.record.miss_kind === "relative" ? percent(m.record.avg_miss) : m.unit === "ratio" ? `${(m.record.avg_miss * 100).toFixed(1)} pts` : m.record.avg_miss.toFixed(2);

function Tile({ m, selected, onSelect }: { m: OdMeasure; selected: boolean; onSelect: () => void }) {
  const d = delta(m, m.totals.expected, m.totals.recent);

  return (
    <article className={`card twin-stat outlook-tile${selected ? " sel" : ""}${m.group === "more" ? " small" : ""}`} aria-label={m.name}>
      <span className="twin-stat-label fwd-name">{m.name}</span>
      <span className="twin-stat-sub">{m.summary === "total" ? "Next 6 months, total" : "Next 6 months, average"}</span>
      <strong>{value(m.unit, m.totals.expected)}</strong>
      <span className="twin-stat-sub"><span className={`chip small ${toneOf(m, d)}`}>{change(m, d)}</span> vs last {m.totals.recent_months} months</span>
      <button type="button" className="tile-hit" aria-pressed={selected} aria-label={`Show ${m.name} in detail`} onClick={onSelect} />
    </article>
  );
}

function Totals({ m }: { m: OdMeasure }) {
  const t = m.totals;
  const what = m.summary === "total" ? "6-month total" : "6-month average";
  const cell = (label: string, v: number | null, sub: string, cls = "") => (
    <div className={`od-total ${cls}`}><span className="twin-stat-sub">{label}</span><strong>{v == null ? "–" : value(m.unit, v)}</strong><span className="twin-stat-sub">{sub}</span></div>
  );
  return (
    <div className="card od-totals" role="group" aria-label={`${m.name}, ${what}`}>
      {cell("Low end", t.low, "Every month at the bottom of its range")}
      {cell("Expected", t.expected, what, "main")}
      {cell("High end", t.high, "Every month at the top of its range")}
      {cell(`Last ${t.recent_months} months`, t.recent, "What happened")}
    </div>
  );
}

function Chart({ m }: { m: OdMeasure }) {
  const link = useLinkedChart({ clickable: (month) => month <= m.last_month });
  const color = COLOR[m.key] ?? C.blue;
  const rows: Array<Record<string, unknown>> = m.history.map((h) => ({ month: h.month, actual: h.value }));
  // the expected path starts from the last known value so the lines join
  if (rows.length) Object.assign(rows[rows.length - 1], { expected: m.last_value, range: [m.last_value, m.last_value] });
  m.rows.forEach((r) => rows.push({ month: r.month, expected: r.expected, range: [r.low, r.high] }));
  return (
    <figure className="card chart" role="group" aria-label={`${m.name}: what happened and what is expected`}>
      <h3>{m.name}: what happened and what is expected</h3>
      <div style={{ width: "100%", height: 300 }}>
        <ResponsiveContainer>
          <ComposedChart data={rows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }} {...link.chart}>
            {link.marks()}
            <CartesianGrid vertical={false} stroke={C.grid} />
            <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} fontSize={11} />
            <YAxis tickFormatter={tick(m.unit)} stroke={C.axis} width={m.unit === "BRL" ? 72 : 56} fontSize={11}
              domain={m.unit === "ratio" && m.key === "on_time_rate" ? [floorTo(0.05), 1] : ["auto", "auto"]} />
            <Tooltip labelFormatter={monthLabel} contentStyle={tip}
              formatter={(v: number | number[], n: string) => [Array.isArray(v) ? `${value(m.unit, v[0])} to ${value(m.unit, v[1])}` : value(m.unit, v), n]} />
            <ReferenceLine x={m.last_month} stroke={C.axis} strokeDasharray="2 3" label={{ value: "Now", position: "insideTopLeft", fontSize: 11, fill: C.axis }} />
            <Area dataKey="range" name="Likely range" stroke="none" fill={color} fillOpacity={0.14} isAnimationActive={false} />
            <Line dataKey="actual" name="What happened" stroke={C.axis} strokeWidth={2} dot={false} isAnimationActive={false} />
            <Line dataKey="expected" name="Expected" stroke={color} strokeWidth={2.4} strokeDasharray="6 4" dot={{ r: 2.5 }} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="twin-legend" aria-hidden="true">
        <span><i className="sw line" style={{ borderColor: C.axis }} />What happened</span>
        <span><i className="sw dash" style={{ borderColor: color }} />Expected</span>
        <span><i className="sw band" style={{ background: color }} />Likely range</span>
      </div>
    </figure>
  );
}

function Table({ m }: { m: OdMeasure }) {
  return (
    <table className="card ytable od-table" aria-label={`${m.name} month by month`}>
      <thead><tr><th>Month</th><th>Expected</th><th>Likely range</th><th>Same month last year</th><th>vs last year</th><th>Last year, month on month</th></tr></thead>
      <tbody>
        {m.rows.map((r) => (
          <tr key={r.month}>
            <td>{monthLabel(r.month)}{r.adjust_label && <span className="od-event">{r.adjust_label}</span>}</td>
            <td><strong>{value(m.unit, r.expected)}</strong></td>
            <td>{value(m.unit, r.low)} to {value(m.unit, r.high)}</td>
            <td>{r.last_year == null ? "–" : value(m.unit, r.last_year)}</td>
            <td>{r.vs_last_year == null ? "–" : <span className={`chip small ${toneOf(m, r.vs_last_year)}`}>{change(m, r.vs_last_year)}</span>}</td>
            <td>{r.ly_step == null ? "–" : <span className="twin-stat-sub">
              {m.unit === "ratio" ? `${signed(r.ly_step * 100, 1)} pts` : m.unit === "score" ? signed(r.ly_step, 2) : `${signed((r.ly_step - 1) * 100, 0)}%`}</span>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Record({ m }: { m: OdMeasure }) {
  const r = m.record;
  return (
    <div className="card od-record" role="group" aria-label={`${m.name} track record`}>
      <h3>Track record</h3>
      <dl>
        <div><dt>Method</dt><dd>{r.method_label}</dd></div>
        <div><dt>Beats "same as last month"</dt><dd className={r.beats_naive ? "good" : "muted"}>{r.beats_naive ? "Yes" : "No"}</dd></div>
        <div><dt>Average miss, last {r.tests} tests</dt><dd>{missText(m)}</dd></div>
        {r.scored != null && <div><dt>Actual inside the range</dt><dd>{r.in_range} of {r.scored}</dd></div>}
      </dl>
    </div>
  );
}

function MonthByMonth({ d }: { d: OutlookDetail }) {
  const [i, setI] = useState(0);
  const mo = d.months[i] ?? d.months[0];
  const orders = d.measures.find((x) => x.key === "orders")!.rows[i].expected;
  const share = (rows: OutlookDetail["mix"]["categories"]) => rows.filter((r) => r.name !== "Everything else").slice(0, 3);
  return (
    <section className="od-mbm" aria-labelledby="od-mbm-title">
      <h3 id="od-mbm-title">Month by month</h3>
      <div className="seg od-tabs" role="tablist" aria-label="Month">
        {d.months.map((x, k) => (
          <button key={x.month} type="button" role="tab" aria-selected={k === i} className={k === i ? "on" : undefined} onClick={() => setI(k)}>
            {x.label}{x.headline && <span className="od-event">{x.headline}</span>}
          </button>
        ))}
      </div>
      <div className="card od-month" role="tabpanel" aria-label={mo.label}>
        <p className="od-summary">{mo.summary}</p>
        <div className="od-month-grid">
          <table className="ytable" aria-label={`${mo.label} by measure`}>
            <thead><tr><th>Measure</th><th>Expected</th><th>Likely range</th><th>Last year</th><th>vs last year</th></tr></thead>
            <tbody>
              {d.measures.map((m) => {
                const r = m.rows[i];
                return (
                  <tr key={m.key}>
                    <td>{m.name}</td>
                    <td><strong>{value(m.unit, r.expected)}</strong></td>
                    <td>{value(m.unit, r.low)} to {value(m.unit, r.high)}</td>
                    <td>{r.last_year == null ? "–" : value(m.unit, r.last_year)}</td>
                    <td>{r.vs_last_year == null ? "–" : <span className={`chip small ${toneOf(m, r.vs_last_year)}`}>{change(m, r.vs_last_year)}</span>}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <div className="od-month-side">
            <dl className="od-kv">
              <div><dt>First-time orders</dt><dd>{integer(mo.first)}</dd></div>
              <div><dt>Repeat orders</dt><dd>{integer(mo.repeat)}</dd></div>
            </dl>
            <dl className="od-kv">
              {share(d.mix.categories).map((c) => <div key={c.name}><dt>{c.name}</dt><dd>{integer(c.share * orders)}</dd></div>)}
            </dl>
            <dl className="od-kv">
              {share(d.mix.states).map((c) => <div key={c.name}><dt>{c.name}</dt><dd>{integer(c.share * orders)}</dd></div>)}
            </dl>
          </div>
        </div>
      </div>
    </section>
  );
}

function Behind({ d }: { d: OutlookDetail }) {
  const b = d.behind;
  const rows = b.months.map((m, i) => ({ month: m, first: b.first[i], repeat: b.repeat[i] }));
  const sum = (a: number[] | null | undefined) => (a ? a.reduce((x, y) => x + y, 0) : null);
  const avg = (a: number[] | null | undefined) => (a ? a.reduce((x, y) => x + y, 0) / a.length : null);
  const parts = sum(b.net_from_parts), direct = sum(b.net_direct);
  return (
    <section className="od-behind" aria-labelledby="od-behind-title">
      <h3 id="od-behind-title">What's behind the orders outlook</h3>
      <div className="od-split">
        <figure className="card chart" role="group" aria-label="First-time and repeat orders">
          <div className="twin-legend" aria-hidden="true"><span><i className="sw band" style={{ background: C.blue, opacity: 1 }} />First-time</span><span><i className="sw band" style={{ background: C.green, opacity: 1 }} />Repeat</span></div>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={rows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} fontSize={11} />
              <YAxis tickFormatter={(v: number) => integer(v)} stroke={C.axis} fontSize={11} width={52} />
              <Tooltip labelFormatter={monthLabel} contentStyle={tip} formatter={(v: number, n: string) => [integer(v), n]} />
              <Legend wrapperStyle={{ display: "none" }} />
              <Bar dataKey="first" name="First-time" stackId="o" fill={C.blue} isAnimationActive={false} />
              <Bar dataKey="repeat" name="Repeat" stackId="o" fill={C.green} radius={[4, 4, 0, 0]} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
          <figcaption>Repeat customers: {percent(avg(b.repeat_share)!)} of orders expected, {percent(b.repeat_share_recent)} in the last 6 months</figcaption>
        </figure>
        <div className="card od-parts" role="group" aria-label="Net sales from its parts">
          <span className="twin-stat-label">Net sales = orders × completed × order value</span>
          <dl>
            <div><dt>Orders, 6 months</dt><dd>{integer(sum(b.orders)!)}</dd></div>
            <div><dt>Completed</dt><dd>{b.completed ? percent(avg(b.completed)!) : "–"}</dd></div>
            <div><dt>Order value</dt><dd>{b.order_value ? value("BRL", avg(b.order_value)!) : "–"}</dd></div>
            <div className="sum"><dt>Net sales from these parts</dt><dd>{parts == null ? "–" : value("BRL", parts)}</dd></div>
            <div><dt>Net sales, own trend</dt><dd>{direct == null ? "–" : value("BRL", direct)}</dd></div>
          </dl>
          {parts != null && direct != null && direct > 0 && (
            <span className="twin-stat-sub">The two differ by {percent(Math.abs(parts / direct - 1))}: {parts < direct ? "net sales' own trend expects more than its parts add up to" : "the parts add up to more than net sales' own trend"}</span>
          )}
        </div>
      </div>
    </section>
  );
}

function Mix({ d }: { d: OutlookDetail }) {
  const list = (title: string, rows: OutlookDetail["mix"]["categories"]) => {
    const top = Math.max(...rows.filter((r) => r.name !== "Everything else").map((r) => r.share), 0.0001);
    return (
      <figure className="card od-mix" role="group" aria-label={title}>
        <h3>{title}</h3>
        <ol>
          {rows.map((r) => (
            <li key={r.name} className={r.name === "Everything else" ? "rest" : undefined}>
              <span>{r.name}</span>
              <span className="od-mix-track">{r.name !== "Everything else" && <i style={{ width: `${(r.share / top) * 100}%` }} />}</span>
              <strong>{integer(r.orders)}</strong>
              <em>{percent(r.share)}</em>
            </li>
          ))}
        </ol>
      </figure>
    );
  };
  return (
    <section aria-labelledby="od-mix-title">
      <div className="fwd-head"><h3 id="od-mix-title">Where the expected orders come from <span className="tag asm">Assumption</span></h3><span className="chip none">Mix of {d.mix.months}</span></div>
      <div className="grid2">{list("By category", d.mix.categories)}{list("By customer state", d.mix.states)}</div>
    </section>
  );
}

/** The twin's detailed 6-month outlook from the clock month. Every number is the API's. */
export function Outlook() {
  const { asOf } = useTwinClock();
  const { data, error } = useOutlookDetail(asOf);
  const [metric, setMetric] = useState("orders");
  if (error && error.kind !== "preparing") return <div className="card twin-state" role="alert"><strong>Cannot look ahead from this month</strong><p>{error.message}</p></div>;
  if (!data) return <div className="card twin-state" role="status" aria-live="polite"><strong>Syncing the twin</strong></div>;
  const m = data.measures.find((x) => x.key === metric) ?? data.measures[0];
  const core = data.measures.filter((x) => x.group === "core"), more = data.measures.filter((x) => x.group === "more");
  return (
    <div className="stack od">
      <div className="outlook-tiles" role="group" aria-label="Outlook">
        {core.map((x) => <Tile key={x.key} m={x} selected={x.key === m.key} onSelect={() => setMetric(x.key)} />)}
      </div>
      {more.length > 0 && (
        <div className="outlook-tiles more" role="group" aria-label="More measures">
          {more.map((x) => <Tile key={x.key} m={x} selected={x.key === m.key} onSelect={() => setMetric(x.key)} />)}
        </div>
      )}
      <Totals m={m} />
      <div className="od-main">
        <Chart m={m} />
        <div className="od-side">
          <Record m={m} />
        </div>
      </div>
      <Table m={m} />
      <MonthByMonth d={data} />
      <Behind d={data} />
      <Mix d={data} />
    </div>
  );
}
