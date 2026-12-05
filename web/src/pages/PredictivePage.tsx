import { useState } from "react";
import { usePredictive } from "../api/hooks";
import type { Predictive } from "../api/types";
import { Drawer } from "../components/Drawer";
import { LateSection } from "../components/LateSection";
import { OutlookChart } from "../components/OutlookChart";
import { ExplainProvider, HelpButton, useExplain } from "../components/PageGuide";
import { BarList } from "../components/Product";
import { Facts } from "../components/SalesCustomers";
import { ErrorState, LoadingState } from "../components/StateViews";
import { formatDateTime, monthLabel } from "../format";

type Orders = Predictive["orders"];

function EvidenceTag({ label }: { label: string }) {
  const explain = useExplain();
  return <span className="tag obs" title={explain(label)}>{label}</span>;
}

/** The detail behind a forecast: the test result sentence, how it was tested, the recent note and what to keep in mind. */
function Reliability({ o, onClose }: { o: Orders; onClose: () => void }) {
  return (
    <Drawer title="How reliable is this?" onClose={onClose}>
      {o.headline.slice(1).map((t, i) => <p key={i}>{t}</p>)}
      {o.how && <div className="dpart"><h3>How it was tested</h3><p>{o.how}</p></div>}
      {o.recent_note && <p>{o.recent_note}</p>}
      {o.caveats.length > 0 && <div className="dpart"><h3>What to keep in mind</h3><ul>{o.caveats.map((c, i) => <li key={i}>{c}</li>)}</ul></div>}
    </Drawer>
  );
}

function Methods({ o }: { o: Orders }) {
  const recent = o.methods.length > 0 && o.methods.every((m) => m.recent_miss_value !== null);
  const [view, setView] = useState<"all" | "recent">("all");
  const [open, setOpen] = useState<string | null>(null);
  const shown = recent && view === "recent" ? "recent" : "all";
  const m = o.methods.find((x) => x.id === open);
  return (
    <section className="card" aria-labelledby="methods-title">
      <div className="chart-head">
        <h3 id="methods-title">How far off each method was in tests</h3>
        {recent && (
          <div className="seg" role="group" aria-label="Tests shown">
            <button type="button" aria-pressed={shown === "all"} onClick={() => setView("all")}>All tests</button>
            <button type="button" aria-pressed={shown === "recent"} onClick={() => setView("recent")}>Recent months</button>
          </div>
        )}
      </div>
      <BarList label="Average miss by method" tone="amber" onOpen={setOpen}
        rows={o.methods.map((x) => ({ id: x.id, label: x.label, badge: x.chosen ? "Used" : undefined,
          value: shown === "recent" ? x.recent_miss_value! : x.avg_miss_value, text: (shown === "recent" ? x.recent_miss : x.avg_miss)! }))} />
      <p className="caption">A shorter bar is a better method.</p>
      {m && (
        <Drawer title={m.label} onClose={() => setOpen(null)}>
          <p>{m.plain}</p>
          <Facts rows={[["Average miss", m.avg_miss], ["In orders", m.avg_miss_orders], ["Lean", m.lean], ["Worst month", m.worst], ...(m.recent_miss ? [["Recent months", m.recent_miss] as [string, string]] : [])]} />
        </Drawer>
      )}
    </section>
  );
}

export function PredictivePage() {
  const { data, error, isPending, refetch } = usePredictive();
  const [why, setWhy] = useState(false);

  if (error) {
    return error.kind === "preparing"
      ? <LoadingState preparing subject="predictive insights" />
      : <ErrorState error={error} onRetry={() => void refetch()} short="predictive insights" />;
  }
  if (isPending || !data) return <LoadingState preparing={false} subject="predictive insights" />;

  const { meta, guide, orders: o } = data;
  const hasMore = o.headline.length > 1 || !!o.how || !!o.recent_note || o.caveats.length > 0;
  return (
    <ExplainProvider value={guide.explain}>
      <header className="page-head">
        <div>
          <h1>Predictive Insights</h1>
          <p className="page-sub">{monthLabel(meta.window.start)} to {monthLabel(meta.window.end)} · forecasts shown only after being tested on past months</p>
          <p className="page-updated">Updated {formatDateTime(meta.generated_at)}</p>
        </div>
        <HelpButton guide={guide} labels={[o.evidence, "Empirically validated"]} />
      </header>
      <section className="section" aria-labelledby="orders-outlook-title">
        <h2 id="orders-outlook-title">Next month's orders <EvidenceTag label={o.evidence} /></h2>
        <div className="card hero">
          <p className="pred-main">{o.headline[0]}</p>
          {hasMore && <button type="button" className="ghost-btn" onClick={() => setWhy(true)}>How reliable is this?</button>}
        </div>
        <OutlookChart rows={o.rows} />
        {o.methods.length > 0 && <Methods o={o} />}
      </section>
      <LateSection />
      {why && <Reliability o={o} onClose={() => setWhy(false)} />}
    </ExplainProvider>
  );
}
