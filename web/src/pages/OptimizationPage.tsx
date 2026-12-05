import { useState } from "react";
import { useActions } from "../api/hooks";
import type { ActionsSetup } from "../api/types";
import { ActionScenario } from "../components/ActionScenario";
import { Drawer } from "../components/Drawer";
import { ExplainProvider, HelpButton, useExplain } from "../components/PageGuide";
import { PricingIdeas } from "../components/PricingIdeas";
import { BarList } from "../components/Product";
import { Facts } from "../components/SalesCustomers";
import { ErrorState, LoadingState } from "../components/StateViews";
import { formatDateTime, monthLabel } from "../format";

const n = (v: number) => v.toLocaleString("en-US");

function Group({ g, evidence }: { g: ActionsSetup["groups"][number]; evidence: string }) {
  const explain = useExplain();
  const [open, setOpen] = useState<string | null>(null);
  const row = g.rows.find((r) => r.label === open);
  return (
    <section className="card" role="group" aria-label={g.title}>
      <h3>{g.title} <span className="tag obs" title={explain(evidence)}>{evidence}</span></h3>
      <p>{g.summary}</p>
      {g.rows.length > 0 && (
        <BarList label={`${g.title}, by extra late orders`} tone="red" onOpen={setOpen}
          rows={g.rows.map((r) => ({ id: r.label, label: r.label, value: r.excess, text: r.excess_text }))} />
      )}
      <p className="caption">{g.caption}</p>
      {row && (
        <Drawer title={row.label} kicker={row.detail ? <span className="caption">{row.detail}</span> : undefined} onClose={() => setOpen(null)}>
          <Facts rows={[["Orders", n(row.orders)], ["Late", n(row.late)], ["Late rate", row.rate_text], ["Likely range", row.range_text], ["Against typical", row.excess_text], ["Whole period", row.whole_text]]} />
        </Drawer>
      )}
    </section>
  );
}

export function OptimizationPage() {
  const { data, error, isPending, refetch } = useActions();
  const [why, setWhy] = useState(false);
  if (error) {
    return error.kind === "preparing"
      ? <LoadingState preparing subject="optimization" />
      : <ErrorState error={error} onRetry={() => void refetch()} short="optimization" />;
  }
  if (isPending || !data) return <LoadingState preparing={false} subject="optimization" />;

  const { meta, guide } = data;
  return (
    <ExplainProvider value={guide.explain}>
      <header className="page-head">
        <div>
          <h1>Optimization</h1>
          <p className="page-sub">{monthLabel(meta.window.start)} to {monthLabel(meta.window.end)} · where to act first, starting from what actually happened</p>
          <p className="page-updated">Updated {formatDateTime(meta.generated_at)}</p>
        </div>
        <HelpButton guide={guide} labels={[data.evidence_observed, data.evidence_assumption]} />
      </header>
      <section className="section" aria-labelledby="late-actions-title">
        <h2 id="late-actions-title">Where to act on late deliveries</h2>
        <div className="card hero">
          <p className="pred-main">{data.headline[0]}</p>
          <button type="button" className="ghost-btn" onClick={() => setWhy(true)}>What to keep in mind</button>
        </div>
        <div className="grid2">{data.groups.map((g) => <Group key={g.id} g={g} evidence={data.evidence_observed} />)}</div>
        <ActionScenario setup={data} />
      </section>
      <PricingIdeas />
      {why && (
        <Drawer title="What to keep in mind" onClose={() => setWhy(false)}>
          {data.headline.slice(1).map((t, i) => <p key={i}>{t}</p>)}
          <ul>{data.caveats.map((c, i) => <li key={i}>{c}</li>)}</ul>
        </Drawer>
      )}
    </ExplainProvider>
  );
}

