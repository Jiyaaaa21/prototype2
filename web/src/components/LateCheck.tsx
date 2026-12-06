import { useState } from "react";
import { useLateCheck } from "../api/hooks";
import type { Late, LateCheckResult } from "../api/types";
import { useExplain } from "./PageGuide";

type Calc = NonNullable<Late["calculator"]>;
const EFFECT: Record<string, string> = { raises: "Raises risk", lowers: "Lowers risk", little: "Little effect" };

function Result({ r, bands }: { r: LateCheckResult; bands: Late["bands"] }) {
  const explain = useExplain();
  return (
    <div className="card late-result" role="region" aria-label="Result for this order" aria-live="polite">
      <h4>{r.headline}</h4>
      <ol className="late-scale" aria-label="Risk groups">
        {bands.map((b, i) => <li key={b.label} className={i === r.band_index ? "on" : undefined} aria-current={i === r.band_index ? "true" : undefined}>{b.label}</li>)}
      </ol>
      <p>{r.observed} <span className="tag obs" title={explain(r.evidence_observed)}>{r.evidence_observed}</span></p>
      {r.probability && <p>{r.probability} <span className="tag obs" title={explain(r.evidence_model)}>{r.evidence_model}</span></p>}
      <h5>What moved it</h5>
      <ul className="late-reasons">
        {r.reasons.map((x) => <li key={x.group}><span className={`chip small ${x.effect === "raises" ? "bad" : x.effect === "lowers" ? "good" : ""}`}>{EFFECT[x.effect]}</span> {x.text}</li>)}
      </ul>
      {r.notes.map((n) => <p key={n} className="caption">{n}</p>)}
    </div>
  );
}

export function LateCheck({ calc, bands }: { calc: Calc; bands: Late["bands"] }) {
  const [seller, setSeller] = useState("");
  const [customer, setCustomer] = useState("");
  const [category, setCategory] = useState("");
  const [days, setDays] = useState(String(calc.default_days));
  const check = useLateCheck();
  const [missing, setMissing] = useState<string | null>(null);
  const daysOk = days.trim() !== "" && !Number.isNaN(Number(days)) && Number(days) >= calc.min_days && Number(days) <= calc.max_days;
  const problem = !seller ? "Choose the seller's state." : !customer ? "Choose the customer's state." : !category ? "Choose a product category."
    : !daysOk ? `Enter between ${calc.min_days} and ${calc.max_days} days.` : null;

  return (
    <section className="card late-check" aria-labelledby="late-check-title">
      <h3 id="late-check-title">Check an order</h3>
      <form onSubmit={(e) => {
        e.preventDefault();
        setMissing(problem);
        if (!problem) check.mutate({ seller_state: seller, customer_state: customer, category, promised_days: Number(days) });
      }}>
        <div className="late-form">
          <label>Seller's state
            <select value={seller} onChange={(e) => setSeller(e.target.value)}>
              <option value="">Choose…</option>
              {calc.seller_states.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          </label>
          <label>Customer's state
            <select value={customer} onChange={(e) => setCustomer(e.target.value)}>
              <option value="">Choose…</option>
              {calc.customer_states.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          </label>
          <label>Product category
            <select value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">Choose…</option>
              {calc.categories.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          </label>
          <div className="late-field">
            <label htmlFor="late-days">Days promised for delivery</label>
            <input id="late-days" type="number" inputMode="numeric" min={calc.min_days} max={calc.max_days} step={1} value={days} aria-describedby="late-days-help" onChange={(e) => setDays(e.target.value)} />
            <span id="late-days-help" className="caption">{calc.min_days} to {calc.max_days} days</span>
          </div>
        </div>
        <button type="submit" className="primary" disabled={check.isPending}>{check.isPending ? "Checking…" : "Check this order"}</button>
        {missing && <span role="alert" className="late-error">{missing}</span>}
      </form>
      {check.error && <p role="alert" className="late-error">{check.error.kind === "network" ? "Cannot reach the CostTwin API." : check.error.message}</p>}
      {check.data && !check.isPending && <Result r={check.data} bands={bands} />}
      <p className="caption">{calc.typical_text}.</p>
    </section>
  );
}
