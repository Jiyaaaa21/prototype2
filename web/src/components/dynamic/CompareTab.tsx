import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useCompare, useRobust } from "../../api/hooks";
import type { AdviceRequest, CompareResult, CompareRow, DynamicRequest, RobustResult } from "../../api/types";
import { monthLabel, monthShort } from "../../format";
import { ErrorState } from "../StateViews";
import { Chart } from "../TrendCharts";

const PALETTE = ["#F87171", "#3B82F6", "#22D3EE", "#34D399", "#A78BFA", "#FBBF24", "#F472B6", "#6B7280"];
const tip = { background: "#FFFFFF", border: "1px solid #E5E7EB" };

function Table({ title, rows, columns }: { title: string; rows: CompareRow[]; columns: CompareResult["columns"] }) {
  return (
    <section className="card" aria-label={title}>
      <h3>{title}</h3>
      <div className="table-scroll">
        <table className="data-table compare-table">
          <thead>
            <tr><th scope="col">Option</th>{columns.map((c) => <th key={c.key} scope="col" title={c.help}>{c.label}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <th scope="row">
                  <div>{r.label}</div>
                  <div className="lever-help">{r.plain}</div>
                  {r.tags.map((t) => <span key={t} className="tag good">{t}</span>)}
                  {!r.stable && <span className="tag bad">Unstable</span>}
                </th>
                {columns.map((c) => <td key={c.key}>{r.cells[c.key]}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Overlay({ chart }: { chart: CompareResult["chart"] }) {
  const data = chart.months.map((m, i) => ({ month: m, goal: chart.target[i], nothing: chart.uncontrolled[i], ...Object.fromEntries(chart.series.map((s) => [s.id, s.values[i]])) }));
  return (
    <Chart title="Orders month by month, adjuster by adjuster" caption="1.00 means orders exactly as planned. The dashed grey line is your goal and the dotted line is what would happen with no changes. Each coloured line is one adjuster.">
      <ResponsiveContainer>
        <LineChart data={data} margin={{ top: 8, right: 12, left: 8, bottom: 8 }}>
          <CartesianGrid vertical={false} stroke="#E5E7EB" />
          <XAxis dataKey="month" tickFormatter={monthShort} stroke="#6B7280" minTickGap={24} />
          <YAxis stroke="#6B7280" width={56} domain={["auto", "auto"]} label={{ value: "Orders vs plan", angle: -90, position: "insideLeft", fill: "#6B7280", fontSize: 11, dx: -2 }} />
          <Tooltip labelFormatter={monthLabel} formatter={(v: number, n: string) => [v.toFixed(3), n]} contentStyle={tip} />
          <Legend />
          <Line dataKey="goal" name="Goal" stroke="#6B7280" strokeDasharray="6 4" dot={false} strokeWidth={1.8} isAnimationActive={false} />
          <Line dataKey="nothing" name="Doing nothing" stroke="#F87171" strokeDasharray="2 3" strokeOpacity={0.7} dot={false} strokeWidth={1.6} isAnimationActive={false} />
          {chart.series.map((s, i) => <Line key={s.id} dataKey={s.id} name={s.label} stroke={PALETTE[(i + 1) % PALETTE.length]} dot={false} strokeWidth={2.2} isAnimationActive={false} />)}
        </LineChart>
      </ResponsiveContainer>
    </Chart>
  );
}

function Robust({ r }: { r: RobustResult }) {
  return (
    <div className="results" aria-label="Most robust design">
      <div className="card headline">{r.headline.map((h) => <p key={h}>{h}</p>)}<p className="lever-help">{r.how}</p></div>
      <div className="card table-scroll">
        <table className="data-table">
          <thead><tr><th>Place</th><th>Adjuster</th><th>Tuning style</th><th title="How closely it follows the goal in the normal case. Lower is better.">Tracking score</th><th title="The worst tracking score across all the stress tests. Lower is better.">Worst case</th><th>Stress tests failed</th><th>Months sellers' margin dipped</th></tr></thead>
          <tbody>{r.rows.map((x) => <tr key={`${x.adjuster_id}-${x.style_id}`}><td>{x.rank}</td><td>{x.adjuster}</td><td>{x.style}</td><td>{x.tracking}</td><td>{x.worst_case}</td><td>{x.failures}</td><td>{x.sellers}</td></tr>)}</tbody>
        </table>
      </div>
      <div className="card"><ul className="caveats">{r.caveats.map((c) => <li key={c}>{c}</li>)}</ul></div>
    </div>
  );
}

/** The robust search lives on the page, so its answer survives switching tabs and can be flagged as out of date. */
export function useRobustSearch(getCurrent: () => AdviceRequest | null) {
  const mutation = useRobust();
  const [asked, setAsked] = useState<AdviceRequest | null>(null);
  const current = getCurrent();
  const same = (a: AdviceRequest, b: AdviceRequest) => JSON.stringify({ ...a, name: "" }) === JSON.stringify({ ...b, name: "" });
  const stale = asked !== null && current !== null && !same(asked, current);
  const ask = () => { const req = getCurrent(); if (req) mutation.mutate(req, { onSuccess: () => setAsked(req) }); };
  return { mutation, asked, stale, ask };
}
export type RobustSearch = ReturnType<typeof useRobustSearch>;

export function CompareTab({ base, search }: { base: DynamicRequest; search: RobustSearch }) {
  const [showAll, setShowAll] = useState(false);
  const q = useCompare({ ...base, show_all: showAll });
  const { mutation: robust, asked, stale, ask } = search;
  const d = q.data;

  return (
    <>
      <section className="card guide" aria-labelledby="cmp-guide">
        <h2 id="cmp-guide">Compare the adjusters</h2>
        <p>
          The same scenario you set on the first tab is run through each kind of automatic adjuster, so you can see how they differ in how close
          they get to your goal, how calmly they move the discount, and what they do to sellers and commission income. This is a <b>design study on the past</b>, not a forecast.
        </p>
      </section>
      {q.error && !d && <ErrorState error={q.error} onRetry={() => void q.refetch()} short="comparison" />}
      {!d && !q.error && <p role="status">Working it out&hellip;</p>}
      {d && (
        <div className="results" aria-label="Adjuster comparison">
          <div className="card headline">{d.headline.map((h) => <p key={h}>{h}</p>)}</div>
          <Table title={d.adjusters_title} rows={d.adjusters} columns={d.columns} />
          <Overlay chart={d.chart} />
          <Table title={d.styles_title} rows={d.styles} columns={d.columns} />
          <details className="card">
            <summary>What the columns mean</summary>
            <dl className="glossary">{d.columns.map((c) => <div key={c.key}><dt>{c.label}</dt><dd>{c.help}</dd></div>)}</dl>
          </details>
          {(d.more_adjusters > 0 || d.more_styles > 0 || showAll) && (
            <button type="button" className="secondary" onClick={() => setShowAll(!showAll)} disabled={q.isFetching}>
              {showAll ? "Show fewer" : `Show all (${d.more_adjusters} more adjusters, ${d.more_styles} more tuning styles)`}
            </button>
          )}
          <div className="card"><ul className="caveats">{d.caveats.map((c) => <li key={c}>{c}</li>)}</ul></div>
        </div>
      )}

      <section className="card step run-step" aria-labelledby="robust-title">
        <h3 id="robust-title">Find the most robust design</h3>
        <p>
          Scores every adjuster with every tuning style, then stress-tests the best ones against different customer reactions (from the expert views on the
          next tab), slower or faster response and extra delay. <b>This takes about 10 seconds.</b>
        </p>
        <button type="button" className="primary" disabled={robust.isPending} onClick={ask}>{robust.isPending ? "Testing designs, about 10 seconds…" : "Find the most robust design"}</button>
        {robust.isError && <p role="alert" className="row check-bad">Could not run the search: {robust.error.message}</p>}
      </section>
      {robust.data && asked && (
        <>
          {stale && <p role="status" className="card stale">You changed a setting or a view after this search. Press <b>Find the most robust design</b> again to update it.</p>}
          <Robust r={robust.data} />
        </>
      )}
    </>
  );
}
