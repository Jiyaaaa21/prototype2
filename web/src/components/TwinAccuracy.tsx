import { Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from "recharts";
import type { ApiError } from "../api/client";
import { useTwin } from "../api/hooks";
import type { CalLearned, TwinCalibration, TwinKpi } from "../api/types";
import { Sparkline } from "./KpiCards";
import { integer, monthLabel, monthShort, percent } from "../format";
import { C, tip } from "./chartTheme";

const COLOR: Record<string, string> = { orders: C.blue, net_gmv: C.green, on_time_rate: C.cyan, satisfaction: C.amber };

/** Formatting only: every number comes from the API. */
import { tick, value } from "./valueFormat";
export { tick, value };

/** A rate axis from a round step below the lowest value up to exactly 100%. */
export const floorTo = (step: number) => (lowest: number) => Math.max(0, Math.floor(lowest / step) * step);

function KpiTrack({ k }: { k: TwinKpi }) {
  // The [low, high] pair and the miss marker are the API's own numbers, reshaped for the chart.
  const rows = k.rows.map((r) => ({ ...r, range: r.low !== null && r.high !== null ? [r.low, r.high] : null, miss: r.outside ? r.actual : null }));
  const color = COLOR[k.key] ?? C.blue;
  const foot = k.next
    ? `${monthLabel(k.next.month)}: ${value(k.unit, k.next.forecast)} (${value(k.unit, k.next.low)} to ${value(k.unit, k.next.high)})`
    : k.last ? `${monthLabel(k.last.month)}: forecast ${value(k.unit, k.last.forecast)}, actual ${value(k.unit, k.last.actual)}` : null;
  return (
    <figure className="card chart twin-kpi" role="group" aria-label={k.name}>
      <div className="twin-kpi-head">
        <h3>{k.name}</h3>
        <div className="twin-kpi-chips">
          {k.alert && <span className="chip bad">Drift</span>}
          {k.recent > 0 && <span className="chip none">In range {k.in_range}/{k.recent}</span>}
          {k.typical_miss_text && <span className="chip none">Typical miss {k.typical_miss_text}</span>}
        </div>
      </div>
      <div style={{ width: "100%", height: 190 }}>
        <ResponsiveContainer>
          <ComposedChart data={rows} margin={{ top: 6, right: 6, left: 0, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke={C.grid} />
            <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} fontSize={11} minTickGap={18} />
            <YAxis tickFormatter={tick(k.unit)} stroke={C.axis} width={k.unit === "BRL" ? 72 : 56} fontSize={11}
              domain={k.unit === "ratio" ? [floorTo(0.05), 1] : ["auto", "auto"]} allowDataOverflow={k.unit === "ratio"} />
            <Tooltip labelFormatter={monthLabel} contentStyle={tip}
              formatter={(v: number | number[], n: string) => [Array.isArray(v) ? `${value(k.unit, v[0])} to ${value(k.unit, v[1])}` : value(k.unit, v), n]} />
            <Area dataKey="range" name="Likely range" stroke="none" fill={color} fillOpacity={0.14} isAnimationActive={false} />
            <Line dataKey="actual" name="Actual" stroke={color} strokeWidth={2.2} dot={false} isAnimationActive={false} />
            <Line dataKey="forecast" name="Forecast" stroke={C.axis} strokeWidth={1.6} strokeDasharray="5 4" dot={{ r: 2.5 }} isAnimationActive={false} />
            <Scatter dataKey="miss" name="Outside range" fill={C.red} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      {foot && <figcaption>{foot}</figcaption>}
    </figure>
  );
}

const calValue = (c: CalLearned) =>
  c.value === null ? "–" : c.unit === "ratio" ? percent(c.value) : c.value.toFixed(2);

/** What the twin re-learned from the data at this clock month, and what it keeps as a fixed setting. Every value is the API's. */
function Calibration({ cal }: { cal: TwinCalibration }) {
  return (
    <div className="cal" role="group" aria-labelledby="cal-title">
      <h3 id="cal-title">Calibration</h3>
      <div className="cal-grid">
        {cal.learned.map((c) => (
          <article key={c.key} className={`card cal-tile${c.shifted_month ? " shifted" : ""}`} aria-label={c.name}>
            <span className="twin-stat-label">{c.name}</span>
            <strong>{calValue(c)}</strong>
            <div className="cal-foot">
              {c.shifted_month ? <span className="chip bad">Shifted in {monthShort(c.shifted_month)}</span> : <span className="chip none">Learned</span>}
              <Sparkline values={c.series.map((p) => p.value)} />
            </div>
          </article>
        ))}
        {cal.fixed.map((f) => (
          <article key={f.key} className="card cal-tile fixed" aria-label={f.name}>
            <span className="twin-stat-label">{f.name}</span>
            <strong>{f.value_text}</strong>
            <div className="cal-foot"><span className="chip none">Set</span></div>
          </article>
        ))}
      </div>
    </div>
  );
}

/** Why the twin is not shown, in the owner's terms. A 404 "Not Found" means an API started before the live twin was added. */
export function twinProblem(error: ApiError): string {
  if (error.kind === "network") return "Cannot reach the CostTwin API. Start it with python scripts/dev.py, then try again.";
  if (error.kind === "http" && error.message === "Not Found") return "The running API was started before the live twin was added. Stop it (Ctrl+C) and start python scripts/dev.py again.";
  return error.message;
}

/** How well the twin's forecasts matched what happened, at the twin-clock month. */
export function TwinAccuracy({ asOf }: { asOf: string | null }) {
  const { data, error, refetch } = useTwin(asOf);
  if (!data) {
    const failed = error && error.kind !== "preparing";
    return (
      <section className="section twin" aria-labelledby="twin-title">
        <h2 id="twin-title">Twin accuracy</h2>
        {failed ? (
          <div className="card twin-state" role="alert">
            <strong>The twin could not be prepared</strong>
            <p>{twinProblem(error)}</p>
            <button type="button" className="ghost-btn" onClick={() => void refetch()}>Try again</button>
          </div>
        ) : (
          <div className="card twin-state" role="status" aria-live="polite">
            <strong>Syncing the twin</strong>
            <p>Replaying every month for the first time takes about a minute and a half. Later starts are instant.</p>
          </div>
        )}
      </section>
    );
  }
  const { summary, alerts, inflow, kpis } = data;
  return (
    <section className="section twin" aria-labelledby="twin-title">
      <h2 id="twin-title">Twin accuracy</h2>
      <div className="twin-stats">
        <div className="card twin-stat">
          <span className="twin-stat-label">Forecasts in range</span>
          <strong>{summary.total ? `${summary.in_range} / ${summary.total}` : "–"}</strong>
          <span className="twin-stat-sub">Last {summary.months} months</span>
        </div>
        <div className={`card twin-stat${alerts.length ? " alert" : ""}`}>
          <span className="twin-stat-label">Drift alerts</span>
          <strong>{alerts.length}</strong>
          <span className="twin-stat-sub">{alerts.length ? alerts.map((a) => a.name).join(", ") : "All on track"}</span>
        </div>
        <div className="card twin-stat">
          <span className="twin-stat-label">Synced through {monthLabel(inflow.month)}</span>
          <strong>{integer(inflow.orders)} orders</strong>
          <span className="twin-stat-sub">{integer(inflow.deliveries)} deliveries and {integer(inflow.reviews)} reviews</span>
        </div>
      </div>
      {alerts.length > 0 && (
        <ul className="twin-alerts" aria-label="Drift alerts">
          {alerts.map((a) => <li key={a.kpi}>{a.text}</li>)}
        </ul>
      )}
      <div className="twin-legend" aria-hidden="true">
        <span><i className="sw line" />Actual</span><span><i className="sw dash" />Forecast</span>
        <span><i className="sw band" />Likely range</span><span><i className="sw miss" />Outside range</span>
      </div>
      <div className="twin-grid">
        {kpis.map((k) => <KpiTrack key={k.key} k={k} />)}
      </div>
      {data.calibration && <Calibration cal={data.calibration} />}
    </section>
  );
}
