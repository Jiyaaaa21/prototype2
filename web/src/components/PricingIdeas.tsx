import { useState } from "react";
import { usePricing, usePricingCheck } from "../api/hooks";
import type { PricingIdea, PricingSetup } from "../api/types";
import { Drawer } from "./Drawer";
import { useExplain } from "./PageGuide";

const VERDICT_LABEL: Record<PricingIdea["verdict"], string> = {
  pays_off: "Pays off at both reactions",
  depends: "Depends on the reaction",
  loses: "Loses at both reactions",
};

export function IdeaCard({ idea }: { idea: PricingIdea }) {
  const [more, setMore] = useState(false);
  return (
    <article className="card idea-card" aria-label={idea.label}>
      <div className="card-head">
        <h4>{idea.label}</h4>
        <span className={`verdict ${idea.verdict} push`}>{VERDICT_LABEL[idea.verdict]}</span>
      </div>
      <p>{idea.verdict_text}</p>
      <table className="ytable">
        <caption className="sr-only">Result at each published customer reaction</caption>
        <thead><tr><th scope="col">If customers react like</th><th scope="col">Commission kept</th><th scope="col">Orders</th><th scope="col">Sellers receive</th></tr></thead>
        <tbody>
          {idea.references.map((r) => (
            <tr key={r.reference}><th scope="row">{r.reference}</th><td>{r.commission}</td><td>{r.orders}</td><td>{r.sellers}</td></tr>
          ))}
        </tbody>
      </table>
      <button type="button" className="ghost-btn" onClick={() => setMore(true)}>Break-even and notes</button>
      {more && (
        <Drawer title={idea.label} kicker={<span className="caption">If you {idea.changes}</span>} onClose={() => setMore(false)}>
          <p>Break-even reaction: {idea.break_even_text}. {idea.break_even_sentence}</p>
          {idea.notes.length > 0 && <ul>{idea.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
        </Drawer>
      )}
    </article>
  );
}

const FIELDS = ["price_change_pct", "discount_pct", "freight_change_pct"] as const;

function CustomChange({ setup }: { setup: PricingSetup }) {
  const [vals, setVals] = useState<Record<(typeof FIELDS)[number], string>>({ price_change_pct: "", discount_pct: "", freight_change_pct: "" });
  const run = usePricingCheck();
  const num = (k: (typeof FIELDS)[number]) => (vals[k].trim() === "" ? 0 : Number(vals[k]));
  const any = FIELDS.some((k) => num(k) !== 0 && Number.isFinite(num(k)));
  return (
    <section className="card" aria-labelledby="price-own-title">
      <h4 id="price-own-title">Try your own change</h4>
      <p className="caption">Leave a box empty to leave that lever alone. Nothing is filled in for you.</p>
      <form onSubmit={(e) => { e.preventDefault(); if (any) run.mutate({ price_change_pct: num("price_change_pct"), discount_pct: num("discount_pct"), freight_change_pct: num("freight_change_pct") }); }}>
        <div className="price-fields">
          {FIELDS.map((k) => {
            const b = setup.bounds[k];
            return (
              <label key={k} className="late-field-label">{b.label} (%)
                <input type="number" inputMode="decimal" min={b.min} max={b.max} step={b.step} value={vals[k]} placeholder={`${b.min} to ${b.max}`}
                  onChange={(e) => setVals({ ...vals, [k]: e.target.value })} />
              </label>
            );
          })}
        </div>
        <button type="submit" className="primary" disabled={!any || run.isPending}>{run.isPending ? "Working…" : "Test this change"}</button>
      </form>
      {run.error && <p role="alert" className="late-error">{run.error.kind === "network" ? "Cannot reach the BizTwin API." : run.error.message}</p>}
      {run.data && !run.isPending && <div role="region" aria-label="Your change, tested" aria-live="polite"><IdeaCard idea={run.data} /></div>}
    </section>
  );
}

export function PricingIdeas() {
  const explain = useExplain();
  const { data, error, isPending } = usePricing();
  const [keep, setKeep] = useState(false);
  return (
    <section className="section" aria-labelledby="pricing-ideas-title">
      <h2 id="pricing-ideas-title">Which pricing idea is worth testing first</h2>
      {error ? (
        error.kind === "preparing"
          ? <div className="card" role="status"><p>Preparing the pricing comparison. This takes a moment the first time.</p></div>
          : <div className="card" role="alert"><p>The pricing comparison could not be prepared. Reload the page to try again.</p></div>
      ) : isPending || !data ? (
        <div className="card" role="status"><p>Loading the pricing comparison…</p></div>
      ) : (
        <>
          <div className="card hero">
            <p><span className="tag asm" title={explain(data.evidence)}>{data.evidence}</span></p>
            <p className="pred-main">{data.headline[0]}</p>
            <button type="button" className="ghost-btn" onClick={() => setKeep(true)}>What to keep in mind</button>
          </div>
          <div className="grid2">{data.ideas.map((i) => <IdeaCard key={i.id} idea={i} />)}</div>
          <CustomChange setup={data} />
          {keep && (
            <Drawer title="What to keep in mind" onClose={() => setKeep(false)}>
              {data.headline.slice(1).map((t, i) => <p key={i}>{t}</p>)}
              <ul>{data.caveats.map((c, i) => <li key={i}>{c}</li>)}</ul>
            </Drawer>
          )}
        </>
      )}
    </section>
  );
}
