import { useState } from "react";
import { useAdvice, useExperts } from "../../api/hooks";
import type { AdviceRequest, DynamicRequest, ExpertIn } from "../../api/types";
import { ErrorState } from "../StateViews";

const sameRequest = (a: AdviceRequest, b: AdviceRequest) => JSON.stringify({ ...a, name: "" }) === JSON.stringify({ ...b, name: "" });

function AddExpert({ onAdd, full }: { onAdd: (e: ExpertIn) => void; full: boolean }) {
  const [name, setName] = useState("");
  const [value, setValue] = useState("-1.2");
  const [conf, setConf] = useState(0.7);
  const [error, setError] = useState<string | null>(null);
  const submit = () => {
    const v = Number(value);
    if (!name.trim()) return setError("Give this view a name, for example who it comes from.");
    if (!Number.isFinite(v) || v > -0.05 || v < -6) return setError("Enter a negative number between -6 and -0.05. 0 would mean customers never react.");
    setError(null);
    onAdd({ name: name.trim(), elasticity: v, confidence: conf });
    setName("");
  };
  return (
    <form className="add-expert" noValidate onSubmit={(e) => { e.preventDefault(); submit(); }} aria-label="Add your own view">
      <label className="field-label" htmlFor="ex-name">Whose view is it?</label>
      <input id="ex-name" type="text" maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />
      <label className="field-label" htmlFor="ex-val">How strongly do they think customers react to price?</label>
      <input id="ex-val" type="number" step="0.05" min={-6} max={-0.05} value={value} onChange={(e) => setValue(e.target.value)} />
      <label className="field-label" htmlFor="ex-conf">How much weight should this view get? ({Math.round(conf * 100)}%)</label>
      <input id="ex-conf" className="narrow" type="range" min={0.1} max={1} step={0.1} value={conf} onChange={(e) => setConf(Number(e.target.value))} />
      <button type="submit" className="secondary" disabled={full}>Add this view</button>
      {full && <p className="lever-help">You can add up to 10 views.</p>}
      {error && <p role="alert" className="row check-bad">{error}</p>}
    </form>
  );
}

export function ExpertsTab({ experts, setExperts, spread, setSpread, adviceBase, onUseValue }: {
  experts: ExpertIn[]; setExperts: (e: ExpertIn[]) => void; spread: number; setSpread: (v: number) => void;
  adviceBase: DynamicRequest; onUseValue: (v: number) => void;
}) {
  const q = useExperts({ experts, spread });
  const advice = useAdvice();
  const [asked, setAsked] = useState<AdviceRequest | null>(null);
  const current: AdviceRequest = { ...adviceBase, experts, spread };
  const stale = asked !== null && !sameRequest(asked, current);
  const ask = () => { const req = current; advice.mutate(req, { onSuccess: () => setAsked(req) }); };
  const userRows = q.data ? q.data.rows.slice(q.data.rows.length - experts.length) : [];

  return (
    <>
      <section className="card guide" aria-labelledby="exp-guide">
        <h2 id="exp-guide">Experts and advice</h2>
        <p>
          Your sales data cannot show how strongly customers react to price, yet almost everything on this page depends on it. So the twin combines
          published studies with views you add, and then gives plain advice on the settings you chose on the first tab. The advice is a suggestion: <b>the decision is yours</b>.
        </p>
      </section>

      <section className="card" aria-labelledby="panel-title">
        <h3 id="panel-title">How strongly do customers react to price? The expert views</h3>
        {q.error && !q.data && <ErrorState error={q.error} onRetry={() => void q.refetch()} short="expert panel" />}
        {q.data && (
          <>
            <p>{q.data.sentence}</p>
            <div className="kpi-grid" role="group" aria-label="The combined view">
              {q.data.cards.map((c) => (
                <article key={c.key} className="card result-card" aria-label={c.label}>
                  <h4>{c.label}</h4><div className="kpi-value">{c.value_text}</div><p className="result-today">{c.sub}</p><p className="row">{c.help}</p>
                </article>
              ))}
            </div>
            <table className="data-table">
              <thead><tr><th>Whose view</th><th>Reaction to price</th><th>Confidence</th><th>Weight in the mix</th><th>Where it comes from</th><th><span className="sr-only">Remove</span></th></tr></thead>
              <tbody>
                {q.data.rows.map((r, i) => {
                  const mine = i >= q.data!.rows.length - userRows.length && userRows.length > 0;
                  const idx = i - (q.data!.rows.length - userRows.length);
                  return (
                    <tr key={`${r.name}-${i}`}><td>{r.name}</td><td>{r.elasticity}</td><td>{Math.round(r.confidence * 100)}%</td><td>{r.weight_text}</td><td>{r.basis}</td>
                      <td>{mine && <button type="button" className="secondary" aria-label={`Remove ${r.name}`} onClick={() => setExperts(experts.filter((_, j) => j !== idx))}>Remove</button>}</td></tr>
                  );
                })}
              </tbody>
            </table>
            <button type="button" className="secondary" onClick={() => onUseValue(q.data!.suggested_value)}>Use {q.data.suggested_value} in the simulation</button>
            <ul className="caveats">{q.data.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
          </>
        )}
        <label className="field-label" htmlFor="spread">How uncertain is each view? ({spread})</label>
        <input id="spread" className="narrow" type="range" min={0.1} max={1.5} step={0.1} value={spread} onChange={(e) => setSpread(Number(e.target.value))} />
        <p className="lever-help">Your own setting. Published averages come from other markets, so they cannot be certain for your customers. A larger number widens the 80% range.</p>
        <details>
          <summary>Add your own view</summary>
          <AddExpert onAdd={(e) => setExperts([...experts, e])} full={experts.length >= 10} />
        </details>
        {experts.length > 0 && <button type="button" className="secondary" onClick={() => setExperts([])}>Remove all my views</button>}
      </section>

      <section className="card step run-step" aria-labelledby="advice-title">
        <h3 id="advice-title">Advice on your current settings</h3>
        <p>This checks the scenario and adjuster you set on the first tab, together with the expert views above, and lists what to act on, what to look at, and what to keep in mind.</p>
        <button type="button" className="primary" disabled={advice.isPending} onClick={ask}>{advice.isPending ? "Working it out…" : "Give me advice"}</button>
        {advice.isError && <p role="alert" className="row check-bad">Could not get advice: {advice.error.message}</p>}
      </section>

      {advice.data && asked && (
        <section className="results" aria-label="Advice">
          {stale && <p role="status" className="card stale">You changed a setting or a view after this advice. Press <b>Give me advice</b> again to update it.</p>}
          <div className="card">
            <p>{advice.data.timing_sentence}</p>
            <details>
              <summary>The tuning styles and their settings</summary>
              <table className="data-table">
                <thead><tr><th>Tuning style</th><th>What it is like</th><th>Reaction strength</th><th>Correction speed</th></tr></thead>
                <tbody>{advice.data.tuning.map((t) => <tr key={t.rule}><td title={t.reference}>{t.rule}</td><td>{t.plain}</td><td>{t.kp.toFixed(3)}</td><td>{t.ki.toFixed(3)}</td></tr>)}</tbody>
              </table>
            </details>
          </div>
          <ul className="findings" aria-label="Findings">
            {advice.data.findings.map((f) => (
              <li key={f.title} className={`card finding sev-${f.severity}`}>
                <span className={`tag sev-tag-${f.severity}`}>{f.severity_label}</span>
                <h4>{f.title}</h4>
                <p>{f.evidence}</p>
                <p className="row"><b>What you could do</b>{f.action}</p>
                <p className="lever-help">Based on: {f.basis}</p>
              </li>
            ))}
          </ul>
          <div className="card"><ul className="caveats">{advice.data.caveats.map((c) => <li key={c}>{c}</li>)}</ul></div>
        </section>
      )}
    </>
  );
}
