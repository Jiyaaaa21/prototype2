import { ChevronRight } from "lucide-react";
import type { BusinessComponent, ComponentKPI } from "../api/types";
import { useOverview } from "../api/hooks";
import { Drawer } from "./Drawer";
import { useExplain } from "./PageGuide";

export const KIND: Record<string, string> = { deteriorating: "Deteriorating", attention: "Needs attention", improving: "Improving", structural: "Structural" };

/** One component at a glance: its measured numbers and the titles of its issues. Everything else opens in a side panel. */
export function ComponentCard({ c, onOpen }: { c: BusinessComponent; onOpen: () => void }) {
  const explain = useExplain();
  return (
    <article className="card component" aria-label={c.name}>
      <div className="card-head">
        <h3>{c.name}</h3>
        <button type="button" className="ghost-btn push" aria-label={`Details of ${c.name}`} onClick={onOpen}>Details <ChevronRight size={14} aria-hidden="true" /></button>
      </div>
      {c.kpis.length ? (
        <ul className="comp-list">
          {c.kpis.map((k) => (
            <li key={k.key} className="comp-kpi">
              <div className="comp-kpi-line">
                <span className="comp-kpi-name">{k.name}</span>
                <span className="comp-kpi-value">{k.value_text}</span>
                {k.change_text && k.direction && <span className={`chip small ${k.direction}`} title="Latest 3 months compared with the 3 before">{k.change_text}</span>}
              </div>
            </li>
          ))}
        </ul>
      ) : <p className="caption">No KPI is measured for this component in this dataset.</p>}
      {c.issues.length > 0 && (
        <ul className="comp-issues" aria-label={`Issues in ${c.name}`}>
          {c.issues.map((i) => (
            <li key={i.id}><span className={`dot ${i.kind}`} aria-hidden="true" /><span>{i.title}</span><span className={`badge ${i.kind}`} title={explain(KIND[i.kind] ?? i.kind)}>{KIND[i.kind] ?? i.kind}</span></li>
          ))}
        </ul>
      )}
    </article>
  );
}

function Kpi({ k }: { k: ComponentKPI }) {
  const explain = useExplain();
  return (
    <li className="dkpi">
      <div className="comp-kpi-line">
        <span className="comp-kpi-name">{k.name}</span>
        <span className="comp-kpi-value">{k.value_text}</span>
        {k.change_text && k.direction && <span className={`chip small ${k.direction}`}>{k.change_text}</span>}
      </div>
      <p className="caption">{k.plain}</p>
      <details>
        <summary>How it is measured</summary>
        <p>{k.definition}</p>
        <p className="caption">{k.limitation}</p>
        <p className="meta"><span title={explain(k.availability)}>{k.availability}</span> · {k.evidence} · {k.sample_size.toLocaleString("en-US")} records</p>
      </details>
    </li>
  );
}

/** Everything about one component: its numbers, its issues with what to check, what it works with and what the data cannot measure. */
export function ComponentDrawer({ c, onClose }: { c: BusinessComponent; onClose: () => void }) {
  const explain = useExplain();
  const { data } = useOverview();
  const check = (id: string) => data?.assessment.insights.find((i) => i.id === id)?.investigate;
  return (
    <Drawer title={c.name} kicker={<span className="caption">{c.covers}</span>} onClose={onClose}>
      {c.kpis.length > 0 && <><h3 className="dsub">Measured KPIs</h3><ul className="comp-list">{c.kpis.map((k) => <Kpi key={k.key} k={k} />)}</ul></>}
      <h3 className="dsub">Issues found</h3>
      {c.issues.length ? (
        <ul className="comp-list">
          {c.issues.map((i) => (
            <li key={i.id}>
              <span className={`badge ${i.kind}`} title={explain(KIND[i.kind] ?? i.kind)}>{KIND[i.kind] ?? i.kind}</span> <b>{i.title}</b>
              <p className="row">{i.happened}</p>
              {check(i.id) && <p className="row"><b>What to check</b>{check(i.id)}</p>}
            </li>
          ))}
        </ul>
      ) : <p className="row">No issue found for this component.</p>}
      <h3 className="dsub">Works with</h3>
      <p className="row"><b>Influences</b>{c.influences.length ? c.influences.join(", ") : "No measured link to another component"}</p>
      <p className="row"><b>Influenced by</b>{c.influenced_by.length ? c.influenced_by.join(", ") : "No measured link from another component"}</p>
      {c.not_measured.length > 0 && (
        <>
          <h3 className="dsub">Not measured in this dataset ({c.not_measured.length})</h3>
          <ul className="comp-list">
            {c.not_measured.map((n) => <li key={n.name}><b>{n.name}</b> <span className="tag asm" title={explain(n.availability)}>{n.availability}</span><p className="row">{n.limitation}</p></li>)}
          </ul>
        </>
      )}
    </Drawer>
  );
}
