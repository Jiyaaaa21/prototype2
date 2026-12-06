import { usePredictive } from "../api/hooks";
import { LateSection } from "../components/LateSection";
import { Outlook } from "../components/Outlook";
import { ExplainProvider, HelpButton, useExplain } from "../components/PageGuide";
import { ErrorState, LoadingState } from "../components/StateViews";
import { monthLabel } from "../format";


function EvidenceTag({ label }: { label: string }) {
  const explain = useExplain();
  return <span className="tag obs" title={explain(label)}>{label}</span>;
}


export function PredictivePage() {
  const { data, error, isPending, refetch } = usePredictive();

  if (error) {
    return error.kind === "preparing"
      ? <LoadingState preparing subject="predictive insights" />
      : <ErrorState error={error} onRetry={() => void refetch()} short="predictive insights" />;
  }
  if (isPending || !data) return <LoadingState preparing={false} subject="predictive insights" />;

  const { meta, guide, orders: o } = data;
  return (
    <ExplainProvider value={guide.explain}>
      <header className="page-head">
        <div>
          <h1>Predictive Insights</h1>
          <p className="page-sub">{monthLabel(meta.window.start)} to {monthLabel(meta.window.end)}</p>
        </div>
        <HelpButton guide={guide} labels={[o.evidence, "Empirically validated"]} />
      </header>
      <section className="section" aria-labelledby="orders-outlook-title">
        <h2 id="orders-outlook-title">Next 6 months <EvidenceTag label={o.evidence} /></h2>
        <Outlook />
      </section>
      <LateSection />

    </ExplainProvider>
  );
}
