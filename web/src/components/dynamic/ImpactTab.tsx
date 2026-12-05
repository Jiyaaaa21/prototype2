import { useState } from "react";
import { useImpact } from "../../api/hooks";
import type { ImpactRequest, ImpactResult } from "../../api/types";
import { ErrorState } from "../StateViews";

const RANK_BY: { id: ImpactRequest["rank_by"]; label: string }[] = [
  { id: "combined", label: "All three together" },
  { id: "commission_revenue", label: "Marketplace commission income" },
  { id: "seller_margin", label: "What sellers keep" },
  { id: "orders", label: "Orders" },
  { id: "customer_outlay", label: "What customers pay" },
];
const KIND_COLOR: Record<string, string> = { tested: "#3B82F6", research: "#A78BFA", statistics: "#22D3EE", rates: "#34D399", limits: "#FBBF24" };

function Ranking({ r }: { r: ImpactResult }) {
  const kinds = Array.from(new Map(r.rows.map((x) => [x.basis_kind, x.basis])));
  return (
    <section className="card" aria-labelledby="rank-title">
      <h3 id="rank-title">Which drivers move the business most</h3>
      <p className="lever-help">{r.rank_label}</p>
      <ol className="rank-list">
        {r.rows.map((x) => (
          <li key={x.driver}>
            <div className="rank-head"><span className="rank-no">{x.rank}</span><span className="rank-name">{x.driver}</span><span className="rank-score">{x.score_text}</span></div>
            <div className="rank-bar" aria-hidden="true"><div style={{ width: `${x.bar_pct}%`, background: KIND_COLOR[x.basis_kind] }} /></div>
            <div className="rank-basis"><span className="swatch" aria-hidden="true" style={{ background: KIND_COLOR[x.basis_kind] }} />Where the range comes from: {x.basis}</div>
          </li>
        ))}
      </ol>
      <p className="lever-help">Bar colour shows where each range comes from: {kinds.map(([, b]) => b).join(", ")}.</p>
      <details>
        <summary>See the swing for every result</summary>
        <table className="data-table">
          <thead><tr><th>Driver</th>{r.outcomes.map((o) => <th key={o.key}>{o.label}</th>)}</tr></thead>
          <tbody>{r.rows.map((x) => <tr key={x.driver}><td>{x.driver}</td>{r.outcomes.map((o) => <td key={o.key}>{x.swings[o.key].toFixed(1)}%</td>)}</tr>)}</tbody>
        </table>
      </details>
    </section>
  );
}

function Safe({ r }: { r: ImpactResult }) {
  const cell = (res: string, lever: string) => r.safe.find((c) => c.result === res && c.lever === lever)!;
  const MARK = { safe: "✓", unsafe: "✗", none: "–" } as const;
  return (
    <section className="card" aria-labelledby="safe-title">
      <h3 id="safe-title">{r.safe_title}</h3>
      <p>{r.safe_explanation}</p>
      <table className="data-table safe-table">
        <thead><tr><th>Result you want to steer</th>{r.levers.map((l) => <th key={l}>{l}</th>)}</tr></thead>
        <tbody>
          {r.results.map((res) => (
            <tr key={res}><th scope="row">{res}</th>
              {r.levers.map((l) => { const c = cell(res, l); return <td key={l} className={`safe-${c.verdict}`}><span aria-hidden="true">{MARK[c.verdict]} </span>{c.text}</td>; })}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function History({ r }: { r: ImpactResult }) {
  return (
    <section className="card" aria-labelledby="hist-title">
      <h3 id="hist-title">{r.history_title}</h3>
      <p>{r.history_summary}</p>
      {r.history.length > 0 && (
        <table className="data-table">
          <thead><tr><th>What was measured</th><th>What the history shows</th></tr></thead>
          <tbody>{r.history.map((h) => <tr key={h.label}><td>{h.label}</td><td>{h.text}</td></tr>)}</tbody>
        </table>
      )}
    </section>
  );
}

export function ImpactTab({ assumedElasticity }: { assumedElasticity: number }) {
  const [rankBy, setRankBy] = useState<ImpactRequest["rank_by"]>("combined");
  const q = useImpact({ rank_by: rankBy, assumed_elasticity: assumedElasticity });
  return (
    <>
      <section className="card guide" aria-labelledby="impact-guide">
        <h2 id="impact-guide">What matters most to your results</h2>
        <p>
          Before choosing how to steer the business, it helps to know which levers and conditions move your results the most, and which of them an
          automatic adjuster can safely steer. This page tests each driver across a realistic range, on your past period. It is a <b>what-if</b>, not a forecast.
        </p>
        <p className="lever-help">Using a customer reaction of {assumedElasticity} (change it under &ldquo;How does the automatic adjuster (PI controller) work?&rdquo; on the first tab).</p>
      </section>
      <div role="radiogroup" aria-label="Rank by" className="seg">
        {RANK_BY.map((o) => (
          <label key={o.id} className={rankBy === o.id ? "on" : ""}>
            <input type="radio" name="rank-by" checked={rankBy === o.id} onChange={() => setRankBy(o.id)} /> {o.label}
          </label>
        ))}
      </div>
      {q.error && !q.data && <ErrorState error={q.error} onRetry={() => void q.refetch()} short="ranking" />}
      {!q.data && !q.error && <p role="status">Working it out&hellip;</p>}
      {q.data && (
        <div className="results" aria-label="Driver ranking results">
          <div className="card headline">{q.data.headline.map((h) => <p key={h}>{h}</p>)}</div>
          <Ranking r={q.data} />
          <Safe r={q.data} />
          <History r={q.data} />
          <div className="card"><ul className="caveats">{q.data.caveats.map((c) => <li key={c}>{c}</li>)}</ul></div>
        </div>
      )}
    </>
  );
}
