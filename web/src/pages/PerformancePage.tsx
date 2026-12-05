import { useState } from "react";
import { usePerformance } from "../api/hooks";
import { ExplainProvider, HelpButton } from "../components/PageGuide";
import { OrdersOperationsTab } from "../components/OrdersOperations";
import { SalesCustomersTab } from "../components/SalesCustomers";
import { ErrorState, LoadingState } from "../components/StateViews";
import { Tabs } from "../components/Tabs";
import { formatDateTime, monthLabel } from "../format";

type Tab = "sales" | "orders";
const TABS: { id: Tab; label: string }[] = [
  { id: "sales", label: "Sales & Customers" },
  { id: "orders", label: "Orders & Operations" },
];

export function PerformancePage() {
  const { data, error, isPending, refetch } = usePerformance();
  const [tab, setTab] = useState<Tab>("sales");

  if (error) {
    return error.kind === "preparing"
      ? <LoadingState preparing subject="business performance" />
      : <ErrorState error={error} onRetry={() => void refetch()} short="performance view" />;
  }
  if (isPending || !data) return <LoadingState preparing={false} subject="business performance" />;

  const { meta, guide } = data;
  const labels = [...data.sales_customers.kpis, ...data.orders_operations.kpis].flatMap((k) => [k.availability, k.evidence]);
  return (
    <ExplainProvider value={guide.explain}>
      <header className="page-head">
        <div>
          <h1>Business Performance</h1>
          <p className="page-sub">{monthLabel(meta.window.start)} to {monthLabel(meta.window.end)} · the period with reliable data</p>
          <p className="page-updated">Updated {formatDateTime(meta.generated_at)}</p>
        </div>
        <HelpButton guide={guide} labels={labels} />
      </header>
      <Tabs tabs={TABS} value={tab} onChange={setTab} label="Performance view" idPrefix="perf-tab" panelId="perf-panel" />
      <div id="perf-panel" role="tabpanel" aria-labelledby={`perf-tab-${tab}`}>
        {tab === "sales" ? <SalesCustomersTab data={data.sales_customers} /> : <OrdersOperationsTab data={data.orders_operations} />}
      </div>
    </ExplainProvider>
  );
}
