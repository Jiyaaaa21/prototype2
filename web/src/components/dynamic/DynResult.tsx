import { useEffect, useRef, useState } from "react";
import type { DynamicResult, DynSetup } from "../../api/types";
import { Drawer } from "../Drawer";
import { integer, monthLabel } from "../../format";
import { LeverChart, MarginChart, OrdersChart, RevenueChart } from "./DynCharts";

export function DynResult({ result, setup, stale }: { result: DynamicResult; setup: DynSetup; stale: boolean }) {
  const rows = result.months;
  const [idx, setIdx] = useState(rows.length - 1);
  const [playing, setPlaying] = useState(false);
  const [about, setAbout] = useState(false);
  const timer = useRef<number | null>(null);
  useEffect(() => { setIdx(rows.length - 1); setPlaying(false); }, [result, rows.length]);
  useEffect(() => {
    if (!playing) return;
    timer.current = window.setInterval(() => {
      setIdx((i) => {
        if (i >= rows.length - 1) { setPlaying(false); return i; }
        return i + 1;
      });
    }, 350);
    return () => { if (timer.current !== null) window.clearInterval(timer.current); };
  }, [playing, rows.length]);

  const m = rows[idx];
  const replay = () => { setIdx(0); setPlaying(true); };
  return (
    <section aria-label="Results" className="results">
      {stale && <p role="status" className="card stale">You changed a setting after this result. Press <b>Show me month by month</b> again to update it.</p>}
      <div className="card headline">
        <h2>{result.name}</h2>
        <p>{result.headline[0]}</p>
        {result.warnings.map((w) => <p key={w} role="alert" className="row check-bad">{w}</p>)}
        <button type="button" className="ghost-btn" onClick={() => setAbout(true)}>About this result</button>
        {about && (
          <Drawer title="About this result" onClose={() => setAbout(false)}>
            {result.headline.slice(1).map((h) => <p key={h} className="row">{h}</p>)}
            <p className="row"><b>Controller</b> {result.controller_text}</p>
            <p className="row"><b>Tuning style</b> {result.rule_text}</p>
            <ul className="caveats">{result.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
          </Drawer>
        )}
      </div>
      <div className="kpi-grid" role="group" aria-label="What happened over the whole period">
        {result.cards.map((c) => (
          <article key={c.key} className="card result-card" aria-label={c.label}>
            <h3>{c.label}</h3>
            <div className="kpi-value">{c.value_text}</div>
            <p className="result-today">{c.sub}</p>
            <p className="sr-only">{c.help}</p>
          </article>
        ))}
      </div>

      <section className="card stepper" aria-labelledby="stepper-title">
        <h3 id="stepper-title">Step through the months</h3>
        <label htmlFor="month-pick" className="field-label">Pick a month: {setup.window.month_labels[idx]}</label>
        <input id="month-pick" type="range" min={0} max={rows.length - 1} step={1} value={idx}
          aria-valuetext={setup.window.month_labels[idx]} onChange={(e) => { setPlaying(false); setIdx(Number(e.target.value)); }} />
        <button type="button" className="secondary" onClick={replay} disabled={playing}>{playing ? "Replaying…" : "Replay month by month"}</button>
        <dl className="profile-grid" role="group" aria-label={`Figures for ${setup.window.month_labels[idx]}`}>
          <div><dt>Orders compared with plan</dt><dd>{m.orders_index.toFixed(2)} <span className="dim">(goal {m.target.toFixed(2)})</span></dd></div>
          <div><dt>Discount</dt><dd>{m.discount_pct.toFixed(1)}%{m.discount_pinned ? " (at your limit)" : ""}</dd></div>
          <div><dt>Commission</dt><dd>{m.commission_pct.toFixed(1)}%{m.commission_pinned ? " (at your limit)" : ""}</dd></div>
          <div><dt>What sellers keep</dt><dd>{m.margin_pct.toFixed(1)}% <span className="dim">(today {m.margin_target_pct.toFixed(1)}%)</span></dd></div>
        </dl>
      </section>

      <div className="dyn-charts">
        <OrdersChart rows={rows} picked={m.month} />
        <LeverChart rows={rows} picked={m.month} discountLimit={setup.discount_limit_pct} commissionLow={setup.commission_low_pct} commissionHigh={setup.commission_high_pct} />
        <MarginChart rows={rows} picked={m.month} />
        <RevenueChart rows={rows} picked={m.month} />
      </div>

      <details className="card">
        <summary>The month-by-month numbers</summary>
        <div>
          <table className="data-table">
            <thead><tr><th>Month</th><th>Goal</th><th>Orders vs plan</th><th>Discount</th><th>Commission</th><th>Sellers keep</th><th>Orders</th><th>Commission income (R$)</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.month}><td>{monthLabel(r.month)}</td><td>{r.target.toFixed(2)}</td><td>{r.orders_index.toFixed(3)}</td><td>{r.discount_pct.toFixed(1)}%</td>
                  <td>{r.commission_pct.toFixed(1)}%</td><td>{r.margin_pct.toFixed(1)}%</td><td>{integer(r.orders)}</td><td>{integer(r.commission_revenue)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}
