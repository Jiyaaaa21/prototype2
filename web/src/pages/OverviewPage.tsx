import { fullRun } from "../components/Product";
import { useEffect, useState } from "react";
import { useOverview } from "../api/hooks";
import { ChangeGlance } from "../components/ChangeGlance";
import { ExplainProvider, HelpButton } from "../components/PageGuide";
import { HealthBanner } from "../components/HealthBanner";
import { Actions, KIND, NeedsAttention } from "../components/InsightsActions";
import { KpiCards } from "../components/KpiCards";
import { SectionNav } from "../components/SectionNav";
import { ErrorState, LoadingState } from "../components/StateViews";
import { TopKpis } from "../components/TopKpis";
import { TwinAccuracy } from "../components/TwinAccuracy";
import { useTwinClock } from "../components/TwinClock";
import { MetricChart, RemovedChart } from "../components/TrendCharts";
import { KpiDrawer, PeriodDrawer, YearsView } from "../components/YearsView";
import { PeriodStrip } from "../components/Explore";
import { monthLabel, prettySpan } from "../format";

const NAV = [["health-label", "Status"], ["kpis", "Key numbers"], ["trends-title", "Trends"], ["twin-title", "Twin accuracy"], ["insights-title", "Insights"], ["years-title", "Year on year"], ["top-title", "What drives it"], ["actions-title", "Actions"]] as const;

export function OverviewPage() {
  const { asOf } = useTwinClock();
  const { data, error, isPending, refetch } = useOverview(asOf);
  const [metric, setMetric] = useState("gmv");
  const [year, setYear] = useState<number | null>(null);
  const [period, setPeriod] = useState<string | null>(null);
  const [detail, setDetail] = useState<string | null>(null);
  const [range, setRange] = useState<[string, string] | null>(null);
  useEffect(() => { setYear(null); setPeriod(null); setRange(null); }, [asOf]);      // a chosen year or month may not exist at another clock month

  if (error) {
    return error.kind === "preparing" ? <LoadingState preparing /> : <ErrorState error={error} onRetry={() => void refetch()} />;
  }
  if (isPending || !data) return <LoadingState preparing={false} />;

  const { meta, kpis, monthly, top_kpis, assessment, guide, years } = data;
  const n = meta.comparison_months;
  const gmv = kpis.find((k) => k.key === "gmv")!;
  const cmp = gmv.vs_previous;
  const subtitle =
    `${monthLabel(meta.window.start)} to ${monthLabel(meta.window.end)}` +
    (cmp.valid && cmp.period ? `, latest ${n} months (${prettySpan(cmp.period)}) compared with the ${n} before` : "");

  const ranked = [...top_kpis.lenses.overall, ...top_kpis.lenses.satisfaction];
  const labels = [
    assessment.health.label, ...ranked.map((r) => r.impact_level), ...ranked.map((r) => r.evidence), ...kpis.map((k) => k.evidence),
    ...assessment.insights.map((i) => KIND[i.kind] ?? i.kind), ...assessment.insights.map((i) => i.evidence),
    ...assessment.actions.map((a) => a.status), ...assessment.actions.map((a) => a.evidence),
  ];

  return (
    <ExplainProvider value={guide.explain}>
      <header className="page-head">
        <div>
          <h1>Business Overview</h1>
          <p className="page-sub">{subtitle}</p>
          {meta.as_of && <p className="page-updated">Twin as of {monthLabel(meta.as_of)}</p>}
        </div>
        <HelpButton guide={guide} labels={labels} />
      </header>
      <SectionNav items={NAV} />
      <HealthBanner health={assessment.health} />
      <section id="kpis" aria-label="Key performance indicators">
        {years && (
          <div className="seg yearpick" role="group" aria-label="Year shown">
            <button type="button" aria-pressed={year === null} onClick={() => setYear(null)}>All years</button>
            {years.totals.filter((t) => fullRun(monthly).some((m) => m.month.startsWith(String(t.year)))).map((t) => <button key={t.year} type="button" aria-pressed={year === t.year} onClick={() => setYear(t.year)}>{t.year}</button>)}
          </div>
        )}
        {range ? <PeriodStrip range={range} onClear={() => setRange(null)} />
          : <KpiCards kpis={kpis} months={n} monthly={monthly} selected={metric} onSelect={setMetric} onDetails={setDetail} year={year} totals={years?.totals} />}
      </section>
      <section className="section" aria-labelledby="trends-title">
        <h2 id="trends-title">Trends</h2>
        <div className="row2">
          <MetricChart monthly={monthly} metric={metric} onMetric={setMetric} year={year} range={range}
            onRange={(a, b) => { setRange([a, b]); document.getElementById("kpis")?.scrollIntoView({ behavior: "smooth", block: "start" }); }} />
          <NeedsAttention items={assessment.insights} kpis={kpis} months={n} />
        </div>
        <div className="row2 even">
          <ChangeGlance kpis={kpis} months={n} />
          <RemovedChart monthly={monthly} note={gmv.net_gmv_text} />
        </div>
      </section>
      <TwinAccuracy asOf={asOf} />
      {years && <YearsView years={years} metric={metric} onMetric={setMetric} onOpen={setPeriod} />}
      <TopKpis data={top_kpis} monthly={monthly} latest={n} />
      <Actions items={assessment.actions} />
      {years && period && <PeriodDrawer years={years} label={period} kpis={kpis} onClose={() => setPeriod(null)} />}
      {detail && <KpiDrawer kpi={kpis.find((k) => k.key === detail)!} years={years ?? null} months={n} onClose={() => setDetail(null)} />}
    </ExplainProvider>
  );
}
