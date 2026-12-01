import type { Action, Insight } from "../api/types";

const KIND: Record<string, string> = { deteriorating: "Deteriorating", attention: "Needs attention", improving: "Improving", structural: "Structural" };
const STATUS: Record<string, string> = {
  "Recommended": "rec", "Recommended with conditions": "cond", "Requires further testing": "test",
  "Inconclusive due to insufficient evidence": "inc", "Not recommended": "not",
};
const EVIDENCE: Record<string, string> = { "Empirically validated": "obs", "Model-based estimate": "ext", "Insufficient evidence": "asm" };

export function Insights({ items }: { items: Insight[] }) {
  return (
    <section className="section" aria-labelledby="insights-title">
      <h2 id="insights-title">Business insights</h2>
      <div className="stack">
        {items.map((i) => (
          <article key={i.id} className={`card insight ${i.kind}`} aria-label={`Insight: ${i.title}`}>
            <div className="card-head"><span className={`badge ${i.kind}`}>{KIND[i.kind] ?? i.kind}</span><h3>{i.title}</h3></div>
            <p className="row"><b>What happened</b>{i.happened}</p>
            <p className="row"><b>Why it matters</b>{i.matters}</p>
            <p className="row"><b>Business component</b>{i.component}</p>
            <p className="row"><b>What to investigate</b>{i.investigate}</p>
          </article>
        ))}
      </div>
      <p className="caption">Insights are written by fixed rules from the numbers on this page. Associations are not proven causes.</p>
    </section>
  );
}

export function Actions({ items }: { items: Action[] }) {
  return (
    <section className="section" aria-labelledby="actions-title">
      <h2 id="actions-title">Recommended actions</h2>
      <div className="stack">
        {items.map((a) => (
          <article key={a.id} className="card action" aria-label={`Action ${a.priority}: ${a.title}`}>
            <div className="card-head"><span className="num" aria-hidden="true">{a.priority}</span><h3>{a.title}</h3><span className={`badge ${STATUS[a.status] ?? ""}`}>{a.status}</span></div>
            <p className="row"><b>Why</b>{a.reason}</p>
            {a.conditions && <p className="row"><b>Condition</b>{a.conditions}</p>}
            <p className="row"><b>Expected benefit</b>{a.benefit}</p>
            <p className="row"><b>Potential trade-off or risk</b>{a.trade_off}</p>
            {a.next_step && <p className="row"><b>Next step</b>{a.next_step}</p>}
            <p className="row"><b>Supporting KPIs</b>{a.supporting.join(", ")}</p>
            <span className={`tag ${EVIDENCE[a.evidence] ?? "asm"}`}>{a.evidence}</span>
          </article>
        ))}
      </div>
      <p className="caption">Benefits are never estimated beyond what the data measured; where it cannot quantify one, the action says so. You decide what to do.</p>
    </section>
  );
}
