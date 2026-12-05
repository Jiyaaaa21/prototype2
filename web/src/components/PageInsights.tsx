import { useOverview } from "../api/hooks";
import { NeedsAttention } from "./InsightsActions";

/** The Overview's own insights for the key numbers a page is about. Nothing is shown until the Overview is ready, and nothing when none apply. */
export function PageInsights({ keys }: { keys: string[] }) {
  const { data } = useOverview();
  if (!data) return null;
  const items = data.assessment.insights.filter((i) => i.kpis.some((k) => keys.includes(k)));
  if (!items.length) return null;
  return <NeedsAttention items={items} kpis={data.kpis} months={data.meta.comparison_months} />;
}
