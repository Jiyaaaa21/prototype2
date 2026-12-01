import { useOverview } from "../api/hooks";
import { HealthBanner } from "../components/HealthBanner";
import { Actions, Insights } from "../components/InsightsActions";
import { KpiCards } from "../components/KpiCards";
import { ErrorState, LoadingState } from "../components/StateViews";
import { TopKpis } from "../components/TopKpis";
import { TrendCharts } from "../components/TrendCharts";
import { formatDateTime, monthLabel, prettySpan } from "../format";

export function OverviewPage() {
  const { data, error, isPending, refetch } = useOverview();

  if (error) {
    return error.kind === "preparing" ? <LoadingState preparing /> : <ErrorState error={error} onRetry={() => void refetch()} />;
  }
  if (isPending || !data) return <LoadingState preparing={false} />;

  const { meta, kpis, monthly, top_kpis, assessment } = data;
  const n = meta.comparison_months;
  const gmv = kpis.find((k) => k.key === "gmv")!;
  const cmp = gmv.vs_previous;
  const subtitle =
    `${monthLabel(meta.window.start)} to ${monthLabel(meta.window.end)}` +
    (cmp.valid && cmp.period ? ` \u00b7 latest ${n} months (${prettySpan(cmp.period)}) compared with the ${n} before` : "");

  return (
    <>
      <header className="page-head">
        <h1>Business Overview</h1>
        <p className="page-sub">{subtitle}</p>
        <p className="page-updated">Updated {formatDateTime(meta.generated_at)}</p>
      </header>
      <HealthBanner health={assessment.health} />
      <section aria-label="Key performance indicators">
        <KpiCards kpis={kpis} months={n} />
        <p className="caption">
          {gmv.definition} {gmv.limitation} Figures cover the period with reliable data ({monthLabel(meta.window.start)} to {monthLabel(meta.window.end)}); earlier and later months have too few orders to compare.
        </p>
      </section>
      <TopKpis data={top_kpis} />
      <TrendCharts monthly={monthly} />
      <Insights items={assessment.insights} />
      <Actions items={assessment.actions} />
    </>
  );
}
