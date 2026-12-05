import { ChevronRight } from "lucide-react";
import { useState } from "react";
import type { Action, Insight, KPI } from "../api/types";
import { Drawer, DrawerPart } from "./Drawer";
import { useExplain } from "./PageGuide";

export const KIND: Record<string, string> = { deteriorating: "Deteriorating", attention: "Needs attention", improving: "Improving", structural: "Structural" };
const STATUS: Record<string, string> = {
  "Recommended": "rec", "Recommended with conditions": "cond", "Requires further testing": "test",
  "Inconclusive due to insufficient evidence": "inc", "Not recommended": "not",
};
const SHORT: Record<string, string> = { "Inconclusive due to insufficient evidence": "Inconclusive" };
const EVIDENCE: Record<string, string> = { "Empirically validated": "obs", "Model-based estimate": "ext", "Insufficient evidence": "asm" };

function StatRows({ keys, kpis, months }: { keys: string[]; kpis: KPI[]; months: number }) {
  const rows = keys.map((k) => kpis.find((x) => x.key === k)).filter((k): k is KPI => !!k);
  if (!rows.length) return null;
  return (
    <div className="dstats">
      <h3>Latest {months} months</h3>
      {rows.map((k) => (
        <div key={k.key} className="dstat">
          <span className="dname">{k.name}</span>
          <span className="dvalue">{k.vs_previous.current_text ?? k.value_text}</span>
          {[[k.vs_previous, `vs previous ${months} months`], [k.vs_last_year, "vs last year"]].map(([c, label]) => {
            const cmp = c as KPI["vs_previous"];
            return cmp.valid && cmp.change_text ? (
              <span key={String(label)} className="dchg"><span className={`chip ${cmp.direction}`}>{cmp.change_text}</span> {String(label)}{cmp.previous_text ? <> · was {cmp.previous_text}</> : null}</span>
            ) : null;
          })}
        </div>
      ))}
    </div>
  );
}

/** Every insight as one line: what it is about and how serious it is. The numbers and advice open in a panel. */
export function NeedsAttention({ items, kpis, months }: { items: Insight[]; kpis: KPI[]; months: number }) {
  const explain = useExplain();
  const [open, setOpen] = useState<Insight | null>(null);
  return (
    <section className="card attention" aria-labelledby="insights-title">
      <div className="card-head"><h2 id="insights-title">Needs attention</h2><span className="push">{items.length} insights</span></div>
      <ul className="rows">
        {items.map((i) => (
          <li key={i.id}>
            <button type="button" className="row-btn" aria-label={`Insight: ${i.title}`} onClick={() => setOpen(i)}>
              <span className={`dot ${i.kind}`} aria-hidden="true" />
              <span className="row-title">{i.title}<small className="row-sub">{i.summary}</small></span>
              <span className={`badge ${i.kind}`} title={explain(KIND[i.kind] ?? i.kind)}>{KIND[i.kind] ?? i.kind}</span>
              <ChevronRight size={16} aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
      {open && (
        <Drawer title={open.title} kicker={<span className={`badge ${open.kind}`}>{KIND[open.kind] ?? open.kind}</span>} onClose={() => setOpen(null)}>
          <StatRows keys={open.kpis} kpis={kpis} months={months} />
          <DrawerPart title="Why it matters" text={open.matters} />
          <DrawerPart title="What to check" text={open.investigate} />
          <p className="meta"><b>Business component:</b> {open.component}</p>
          <span className={`tag ${EVIDENCE[open.evidence] ?? "asm"}`} title={explain(open.evidence)}>{open.evidence}</span>
        </Drawer>
      )}
    </section>
  );
}

/** The recommended actions in priority order, one line each. Why, conditions, benefit and risk open in a panel. */
export function Actions({ items }: { items: Action[] }) {
  const explain = useExplain();
  const [open, setOpen] = useState<Action | null>(null);
  return (
    <section className="card actions" aria-labelledby="actions-title">
      <div className="card-head"><h2 id="actions-title">Recommended actions</h2><span className="push">{items.length}</span></div>
      <ol className="rows">
        {items.map((a) => (
          <li key={a.id}>
            <button type="button" className="row-btn" aria-label={`Action ${a.priority}: ${a.title}`} onClick={() => setOpen(a)}>
              <span className="num" aria-hidden="true">{a.priority}</span>
              <span className="row-title">{a.title}</span>
              <span className={`badge ${STATUS[a.status] ?? ""}`} title={explain(a.status)}>{SHORT[a.status] ?? a.status}</span>
              <ChevronRight size={16} aria-hidden="true" />
            </button>
          </li>
        ))}
      </ol>
      {open && (
        <Drawer title={open.title} kicker={<span className={`badge ${STATUS[open.status] ?? ""}`}>{open.status}</span>} onClose={() => setOpen(null)}>
          <DrawerPart title="Why" text={open.reason} />
          <DrawerPart title="Condition" text={open.conditions} />
          <DrawerPart title="Expected benefit" text={open.benefit} />
          <DrawerPart title="Risk or trade-off" text={open.trade_off} />
          <DrawerPart title="Next step" text={open.next_step} />
          <p className="meta"><b>Based on:</b> {open.supporting.join(", ")}</p>
          <span className={`tag ${EVIDENCE[open.evidence] ?? "asm"}`} title={explain(open.evidence)}>{open.evidence}</span>
        </Drawer>
      )}
    </section>
  );
}
