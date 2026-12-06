import { useEffect, useState } from "react";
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
const SOURCE: Record<ImpactResult["rows"][number]["basis_kind"], string> = {
  limits: "Your limits", tested: "Tested range", research: "Published research", statistics: "Published statistics", rates: "Published rates",
};
const REACTION = { min: -4, max: -0.3 };

/** "Discount, from none to 10%" → name "Discount", range "From none to 10%". The source moves to its own tag. */
export function splitDriver(driver: string) {
  const i = driver.indexOf(", ");
  if (i < 0) return { name: driver, range: "" };
  const range = driver.slice(i + 2).replace(/\s*\((your limits|published rates)\)$/, "");
  return { name: driver.slice(0, i), range: range.charAt(0).toUpperCase() + range.slice(1) };
}
const estimate = (label: string) => {
  const est = /\s*\(estimate\)$/.test(label);
  return <>{label.replace(/\s*\(estimate\)$/, "")}{est && <span className="ip-tag est">Estimate</span>}</>;
};
const pct = (v: number) => `${v.toFixed(v >= 10 ? 0 : 1)}%`;
const signed = (v: number) => `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(2)}`;

function Ranking({ r }: { r: ImpactResult }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <section className="card ip-card" aria-labelledby="rank-title">
      <div className="ip-head"><h3 id="rank-title">Which drivers move the business most</h3><span className="ip-sub">{r.rank_label}</span></div>
      <ol className="ip-rank">
        {r.rows.map((x) => {
          const { name, range } = splitDriver(x.driver);
          const isOpen = open === x.driver;
          const top = Math.max(...r.outcomes.map((o) => Math.abs(x.swings[o.key])), 1e-9);
          return (
            <li key={x.driver} className={isOpen ? "open" : undefined}>
              <button type="button" className="ip-row" aria-expanded={isOpen} aria-label={`${name}: ${x.score_text}`} onClick={() => setOpen(isOpen ? null : x.driver)}>
                <span className="ip-no">{x.rank}</span>
                <span className="ip-name"><b>{name}</b>{range && <small>{range}</small>}</span>
                <span className="ip-bar" aria-hidden="true"><i style={{ width: `${x.bar_pct}%` }} className={`k-${x.basis_kind}`} /></span>
                <span className="ip-score">{Math.round(x.score)}</span>
                <span className={`ip-tag k-${x.basis_kind}`}>{SOURCE[x.basis_kind]}</span>
                <span className="ip-caret" aria-hidden="true">{isOpen ? "−" : "+"}</span>
              </button>
              {isOpen && (
                <div className="ip-swings" role="group" aria-label={`How far ${name} moves each result`}>
                  {r.outcomes.map((o) => (
                    <div key={o.key} className="ip-swing">
                      <span>{estimate(o.label)}</span>
                      <span className="ip-bar thin" aria-hidden="true"><i style={{ width: `${(Math.abs(x.swings[o.key]) / top) * 100}%` }} /></span>
                      <b>{x.swings[o.key] === 0 ? "No effect" : pct(x.swings[o.key])}</b>
                    </div>
                  ))}
                </div>
              )}
            </li>
          );
        })}
      </ol>
      <p className="ip-foot">Score out of 100. Open a driver to see how far it moves each result across its range.</p>
    </section>
  );
}

const MARK = { safe: "✓", unsafe: "✗", none: "–" } as const;
const WORD = { safe: "Safe", unsafe: "Unsafe", none: "No effect" } as const;

function Safe({ r }: { r: ImpactResult }) {
  const [pick, setPick] = useState(() => r.safe.find((c) => c.verdict === "unsafe") ?? r.safe[0]);
  useEffect(() => setPick(r.safe.find((c) => c.verdict === "unsafe") ?? r.safe[0]), [r]);
  const cell = (res: string, lever: string) => r.safe.find((c) => c.result === res && c.lever === lever)!;
  return (
    <section className="card ip-card" aria-labelledby="safe-title">
      <div className="ip-head"><h3 id="safe-title">{r.safe_title}</h3><span className="ip-sub">Safe means the lever always pushes the result the same way.</span></div>
      <table className="ip-grid">
        <thead><tr><th>Result</th>{r.levers.map((l) => <th key={l}>{l}</th>)}</tr></thead>
        <tbody>
          {r.results.map((res) => (
            <tr key={res}><th scope="row">{estimate(res)}</th>
              {r.levers.map((l) => {
                const c = cell(res, l);
                const on = pick && pick.result === res && pick.lever === l;
                return (
                  <td key={l} className={`safe-${c.verdict}`}>
                    <button type="button" className={on ? "on" : undefined} aria-pressed={!!on} title={c.text} aria-label={`${res} with ${l}: ${c.text}`} onClick={() => setPick(c)}>
                      <span aria-hidden="true">{MARK[c.verdict]}</span> {WORD[c.verdict]}
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      {pick && <p className={`ip-why safe-${pick.verdict}`} aria-live="polite"><b>{pick.result.replace(/\s*\(estimate\)$/, "")} with {pick.lever.toLowerCase()}.</b> {pick.text}.</p>}
    </section>
  );
}

function History({ r }: { r: ImpactResult }) {
  const x = (v: number) => `${((v + 1) / 2) * 100}%`;
  const lead = r.history_summary.split(/(?<=\.)\s/)[0];
  return (
    <section className="card ip-card" aria-labelledby="hist-title">
      <div className="ip-head"><h3 id="hist-title">{r.history_title}</h3><span className="ip-sub">{lead}</span></div>
      {r.history.length > 0 && (
        <>
          <ul className="ip-hist">
            {r.history.map((h) => (
              <li key={h.label} title={h.text}>
                <span className="ip-hist-name">{h.label}</span>
                <span className="ip-track" role="img" aria-label={`${h.label}: ${h.text}`}>
                  <i className="zero" style={{ left: "50%" }} />
                  <i className={`span${h.distinguishable ? " clear" : ""}`} style={{ left: x(h.low), width: `calc(${x(h.high)} - ${x(h.low)})` }} />
                  <i className={`dot${h.distinguishable ? " clear" : ""}`} style={{ left: x(h.rho) }} />
                </span>
                <span className="ip-hist-val">{signed(h.rho)}</span>
                <span className={`ip-tag ${h.distinguishable ? "k-tested" : "plain"}`}>{h.distinguishable ? "Clear link" : "No clear link"}</span>
              </li>
            ))}
          </ul>
          <div className="ip-axis" aria-hidden="true"><span>−1</span><span>0</span><span>+1</span></div>
          <p className="ip-foot">Link to next month's order growth over {r.history[0].n_months} months, with its 90% range. A range that crosses 0 is no clear link.</p>
        </>
      )}
    </section>
  );
}

export function ImpactTab({ assumedElasticity, onElasticity }: { assumedElasticity: number; onElasticity?: (v: number) => void }) {
  const [rankBy, setRankBy] = useState<ImpactRequest["rank_by"]>("combined");
  const [draft, setDraft] = useState(String(assumedElasticity));
  useEffect(() => setDraft(String(assumedElasticity)), [assumedElasticity]);
  const q = useImpact({ rank_by: rankBy, assumed_elasticity: assumedElasticity });
  const v = Number(draft);
  const bad = draft.trim() === "" || !Number.isFinite(v) || v < REACTION.min || v > REACTION.max;
  const commit = () => { if (!bad && v !== assumedElasticity) onElasticity?.(v); };
  return (
    <>
      <div className="ip-top">
        <div>
          <h2 className="ip-title">What matters most to your results</h2>
          <p className="ip-lead">Each driver is tested across a realistic range on your past period.</p>
        </div>
        <label className="ip-react">
          <span>Customer reaction to price</span>
          <input type="number" step={0.05} min={REACTION.min} max={REACTION.max} value={draft} aria-invalid={bad}
            readOnly={!onElasticity} onChange={(e) => setDraft(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && commit()} />
          {bad && <small role="alert">Between {REACTION.min} and {REACTION.max}</small>}
        </label>
      </div>
      <div role="radiogroup" aria-label="Rank by" className="seg">
        {RANK_BY.map((o) => (
          <label key={o.id} className={rankBy === o.id ? "on" : ""}>
            <input type="radio" name="rank-by" checked={rankBy === o.id} onChange={() => setRankBy(o.id)} /> {o.label}
          </label>
        ))}
      </div>
      {q.error && !q.data && <ErrorState error={q.error} onRetry={() => void q.refetch()} short="ranking" />}
      {!q.data && !q.error && <p role="status" className="ip-lead">Working it out</p>}
      {q.data && (
        <div className="results ip-results" aria-label="Driver ranking results">
          <Ranking r={q.data} />
          <Safe r={q.data} />
          <History r={q.data} />
        </div>
      )}
    </>
  );
}
