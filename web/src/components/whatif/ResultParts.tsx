import type { UseMutationResult } from "@tanstack/react-query";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { ApiError } from "../../api/client";
import type { WhatIfCard, WhatIfPortfolio, WhatIfReport, WhatIfRequest, WhatIfResult, WhatIfSetup } from "../../api/types";
import { compactMoney, integer, money } from "../../format";
import { Drawer } from "../Drawer";
import { Chart } from "../TrendCharts";
import { ReactionChart, SensitivityChart } from "./Charts";

const ARROW = { up: "▲", down: "▼", flat: "▬" };
const WORD = { up: "Up", down: "Down", flat: "No change" };
const tip = { background: "#FFFFFF", border: "1px solid #E5E7EB" };

export function ResultCard({ c }: { c: WhatIfCard }) {
  const top = Math.max(Math.abs(c.baseline), Math.abs(c.scenario)) || 1;             // bar length only: both bars share one scale
  return (
    <article className="card result-card" aria-label={c.label}>
      <h3>{c.label}</h3>
      <div className="kpi-value">{c.value_text}</div>
      <div className="kpi-line">
        <span className={`move ${c.direction}`}><span aria-hidden="true">{ARROW[c.direction]}</span> <span className="sr-only">{WORD[c.direction]}: </span>{c.change_text}</span>
      </div>
      <div className="minibars" aria-hidden="true">
        <span className="mb"><i className="base" style={{ width: `${(Math.abs(c.baseline) / top) * 100}%` }} /></span>
        <span className="mb"><i className={`now ${c.direction}`} style={{ width: `${(Math.abs(c.scenario) / top) * 100}%` }} /></span>
      </div>
      <p className="result-today">{c.baseline_text}</p>
      <p className="sr-only">{c.sentence}</p>
    </article>
  );
}

export function Trust({ r, setup }: { r: WhatIfResult; setup: WhatIfSetup }) {
  const [open, setOpen] = useState(false);
  const ok = r.reconciliation.failed.length === 0;
  return (
    <section className="card trust" aria-labelledby="trust-title">
      <div className="trust-row">
        <h3 id="trust-title">Can you trust this?</h3>
        <span className={`tag ${r.basis.kind === "assumption" ? "asm" : "obs"}`}>{r.basis.label}</span>
        <span className="chip none">Reaction {r.basis.elasticity.toFixed(2)}</span>
        <span className={`chip ${ok ? "good" : "bad"}`} role={ok ? undefined : "alert"}>{ok ? `${r.reconciliation.passed} of ${r.reconciliation.total} checks agree` : r.reconciliation.text}</span>
        <button type="button" className="ghost-btn push" onClick={() => setOpen(true)}>Details</button>
      </div>
      {!ok && <ul>{r.reconciliation.failed.map((f) => <li key={f}>{f}</li>)}</ul>}
      {open && (
        <Drawer title="Can you trust this?" kicker={<span className={`tag ${r.basis.kind === "assumption" ? "asm" : "obs"}`}>{r.basis.label}</span>} onClose={() => setOpen(false)}>
          <p className="row">{r.basis.explanation}</p>
          <p className={`row ${ok ? "check-ok" : "check-bad"}`}><b>Arithmetic</b> {r.reconciliation.text}</p>
          <ul className="caveats">{r.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
          <h3 className="dsub">Where each assumption comes from</h3>
          <table className="data-table">
            <caption className="sr-only">Assumptions and where they come from</caption>
            <thead><tr><th scope="col">Assumption</th><th scope="col">Value</th><th scope="col">Basis</th><th scope="col">Source</th></tr></thead>
            <tbody>{setup.assumptions.map((a) => <tr key={a.label}><th scope="row">{a.label}</th><td>{a.value_text}</td><td>{a.basis}</td><td>{a.source}</td></tr>)}</tbody>
          </table>
          <h3 className="dsub">Published research behind the reaction values</h3>
          <ul className="comp-list">{setup.evidence.map((e) => <li key={e.used_for}><b>{e.used_for}</b><p className="row">{e.source}. {e.finding}</p><p className="caption">Limit: {e.limit}</p></li>)}</ul>
        </Drawer>
      )}
    </section>
  );
}

export function BreakEvenSection({ be, setup }: { be: NonNullable<WhatIfResult["break_even"]>; setup: WhatIfSetup }) {
  const [open, setOpen] = useState(false);
  return (
    <section className="card" aria-labelledby="be-title">
      <div className="trust-row">
        <h3 id="be-title">{be.title}</h3>
        {be.rows.length > 0 && <button type="button" className="ghost-btn push" onClick={() => setOpen(true)}>Break-even details</button>}
      </div>
      <div className="break-grid">
        {be.rows.length > 0 && <ReactionChart rows={be.rows} />}
        {be.sensitivity && <SensitivityChart s={be.sensitivity} references={setup.references} />}
      </div>
      {open && (
        <Drawer title={be.title} onClose={() => setOpen(false)}>
          <p className="row">{be.explanation}</p>
          <table className="data-table">
            <caption className="sr-only">Result at published average customer reactions</caption>
            <thead>
              <tr><th scope="col">Result</th><th scope="col">Break-even reaction</th>
                {be.rows[0].changes.map((c) => <th key={c.reference} scope="col">At {c.reference}</th>)}</tr>
            </thead>
            <tbody>
              {be.rows.map((r) => (
                <tr key={r.metric}><th scope="row">{r.metric}</th><td>{r.break_even_text}</td>{r.changes.map((c) => <td key={c.reference}>{c.change_text}</td>)}</tr>
              ))}
            </tbody>
          </table>
          <ul className="caveats">{be.rows.map((r) => <li key={r.metric}>{r.sentence}</li>)}</ul>
        </Drawer>
      )}
    </section>
  );
}

export function Trace({ trace }: { trace: WhatIfResult["trace"] }) {
  const f = (v: number | null) => (v === null ? "-" : v.toLocaleString("en-US", { maximumFractionDigits: 2 }));
  return (
    <details className="card trace">
      <summary>Show the detailed calculations</summary>
      <p className="caption">For anyone who wants to check the numbers: each line shows how a figure is worked out and which data fields it uses.</p>
      {trace.map((st) => (
        <div key={st.stage}>
          <h4>{st.stage}</h4>
          <table className="data-table">
            <caption className="sr-only">{st.stage}</caption>
            <thead><tr><th scope="col">Item</th><th scope="col">Today</th><th scope="col">With your change</th><th scope="col">Difference</th><th scope="col">How it is worked out</th><th scope="col">Data used</th></tr></thead>
            <tbody>{st.steps.map((s) => <tr key={s.item}><th scope="row">{s.item}</th><td>{f(s.baseline)}</td><td>{f(s.scenario)}</td><td>{f(s.change)}</td><td>{s.formula}</td><td>{s.fields}</td></tr>)}</tbody>
          </table>
        </div>
      ))}
    </details>
  );
}

/** The products drawn on the chart: the first rows the API returned (it sorts by size of change). */
export const TOP_PRODUCTS = 12;
export const topProducts = (rows: WhatIfPortfolio["rows"]) => rows.slice(0, TOP_PRODUCTS).map((r) => ({ label: r.label, change: r.change }));

export function PortfolioSection({ mutation, onRun }: { mutation: UseMutationResult<WhatIfPortfolio, ApiError, WhatIfRequest>; onRun: () => void }) {
  const d = mutation.data;
  const top = d ? topProducts(d.rows) : [];
  return (
    <section className="card" aria-labelledby="pf-title">
      <h3 id="pf-title">Same change across your products</h3>
      <p className="row">See where this change matters most by applying it to each product on its own. This takes about 15 seconds.</p>
      <button type="button" className="primary" onClick={onRun} disabled={mutation.isPending}>{mutation.isPending ? "Comparing products…" : "Compare across products"}</button>
      {mutation.isError && <p role="alert" className="row check-bad">Could not compare products: {mutation.error.message}</p>}
      {d && (
        <>
          <p className="row">{d.explanation}</p>
          <Chart title="Change in what customers spend, by product" caption="The 12 products with the largest change.">
            <ResponsiveContainer>
              <BarChart data={top} layout="vertical" margin={{ top: 4, right: 16, left: 8, bottom: 4 }}>
                <CartesianGrid horizontal={false} stroke="#E5E7EB" />
                <XAxis type="number" tickFormatter={compactMoney} stroke="#6B7280" />
                <YAxis type="category" dataKey="label" width={190} stroke="#6B7280" tick={{ fontSize: 11 }} />
                <Tooltip formatter={(v: number) => [money(v), "Change"]} contentStyle={tip} />
                <Bar dataKey="change" name="Change" fill="#3B82F6" />
              </BarChart>
            </ResponsiveContainer>
          </Chart>
          <table className="data-table">
            <caption className="sr-only">Change by product</caption>
            <thead><tr><th scope="col">Product</th><th scope="col">Orders</th><th scope="col">Sellers</th><th scope="col">Today</th><th scope="col">With your change</th><th scope="col">Change</th><th scope="col">Change %</th></tr></thead>
            <tbody>
              {d.rows.map((r) => (
                <tr key={r.product_id}>
                  <th scope="row">{r.label}</th><td>{integer(r.orders)}</td><td>{r.sellers}</td><td>{money(r.base_order_value)}</td>
                  <td>{money(r.scen_order_value)}</td><td>{money(r.change)}</td><td>{r.change_pct === null ? "n/a" : `${r.change_pct >= 0 ? "+" : ""}${r.change_pct.toFixed(1)}%`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}

/** Keep the result and take it away: two buttons, with the report's files and any error shown only when they exist. */
export function ActionsBar({ mutation, onReport, onSave, whole }: { mutation: UseMutationResult<WhatIfReport, ApiError, WhatIfRequest>; onReport: () => void; onSave: () => void; whole: boolean }) {
  return (
    <section className="card actions-bar" aria-label="Keep this result">
      <button type="button" className="primary" onClick={onSave} title="Saved scenarios are kept in this browser tab only and disappear when you refresh.">Save to comparison</button>
      <button type="button" className="secondary" onClick={onReport} disabled={mutation.isPending}>{mutation.isPending ? "Preparing the report…" : "Prepare Excel and PDF report"}</button>
      {mutation.isPending && whole && <p role="status" className="row">The whole business has many orders, so this can take about two minutes. You can keep this page open.</p>}
      {mutation.isError && <p role="alert" className="row check-bad">Could not prepare the report: {mutation.error.message}</p>}
      {mutation.data && (
        <>
          <p className="row">{mutation.data.note}</p>
          <ul className="comp-list">{mutation.data.files.map((f) => <li key={f.name}><a href={f.url} download={f.name}>Download the {f.label}</a></li>)}</ul>
        </>
      )}
    </section>
  );
}

export type Saved = { name: string; rows: WhatIfResult["compare"] };

export function Comparison({ saved, onClear }: { saved: Saved[]; onClear: () => void }) {
  const [open, setOpen] = useState(false);
  const first = saved[0];
  const cell = (r: WhatIfResult["compare"][number], v: number) => (r.is_count ? integer(v) : money(v));
  const pctRows = first.rows.filter((r) => r.change_pct !== null);
  const data = pctRows.map((r) => ({ label: r.label, ...Object.fromEntries(saved.map((s) => [s.name, s.rows[first.rows.indexOf(r)].change_pct])) }));
  return (
    <section className="card" aria-labelledby="cmp-title">
      <div className="trust-row">
        <h3 id="cmp-title">Compare your scenarios</h3>
        <button type="button" className="ghost-btn push" onClick={() => setOpen(true)}>Show the numbers</button>
        <button type="button" className="ghost-btn" onClick={onClear}>Clear saved scenarios</button>
      </div>
      <Chart title="Change against today, by scenario" caption="">
        <ResponsiveContainer>
          <BarChart data={data} margin={{ top: 8, right: 8, left: 8, bottom: 8 }}>
            <CartesianGrid vertical={false} stroke="#E5E7EB" />
            <XAxis dataKey="label" stroke="#6B7280" interval={0} tick={{ fontSize: 11 }} />
            <YAxis tickFormatter={(v: number) => `${v}%`} stroke="#6B7280" width={55} />
            <Tooltip formatter={(v: number, n: string) => [`${v >= 0 ? "+" : ""}${v.toFixed(1)}%`, n]} contentStyle={tip} />
            <Legend />
            {saved.map((s, i) => <Bar key={s.name} dataKey={s.name} fill={["#3B82F6", "#22D3EE", "#FBBF24", "#34D399", "#F87171"][i % 5]} />)}
          </BarChart>
        </ResponsiveContainer>
      </Chart>
      {open && (
        <Drawer title="Your scenarios side by side" onClose={() => setOpen(false)}>
          <table className="data-table">
            <caption className="sr-only">Saved scenarios side by side</caption>
            <thead><tr><th scope="col">Result</th><th scope="col">Today</th>{saved.map((s) => <th key={s.name} scope="col">{s.name}</th>)}</tr></thead>
            <tbody>
              {first.rows.map((r, i) => (
                <tr key={r.key}><th scope="row">{r.label}</th><td>{cell(r, r.baseline)}</td>{saved.map((s) => <td key={s.name}>{cell(r, s.rows[i].scenario)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </Drawer>
      )}
    </section>
  );
}
