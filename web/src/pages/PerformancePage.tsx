import { useState } from "react";
import { useExploreFilters, usePerformance } from "../api/hooks";
import type { SliceSel } from "../api/client";
import { ExplainProvider, HelpButton } from "../components/PageGuide";
import { OrdersOperationsTab } from "../components/OrdersOperations";
import { SalesCustomersTab } from "../components/SalesCustomers";
import { ErrorState, LoadingState } from "../components/StateViews";
import { Tabs } from "../components/Tabs";
import { DriversView } from "../components/drivers/DriversView";
import { monthLabel } from "../format";

type Tab = "drivers" | "details";
const TABS: { id: Tab; label: string }[] = [
  { id: "drivers", label: "What drives sales" },
  { id: "details", label: "Details" },
];

/** Category, customer state and seller state: every number on the page is worked out again for the slice. */
function FilterBar({ value, onChange }: { value: SliceSel; onChange: (s: SliceSel) => void }) {
  const { data } = useExploreFilters();
  const any = value.category || value.customer_state || value.seller_state;
  const pick = (key: keyof SliceSel, label: string, opts: { id: string; label: string }[] | undefined, all: string) => (
    <label className="fb-field">
      <span>{label}</span>
      <select value={value[key] ?? ""} onChange={(e) => onChange({ ...value, [key]: e.target.value || null })} disabled={!opts}>
        <option value="">{all}</option>
        {opts?.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
      </select>
    </label>
  );
  return (
    <div className="fb" role="group" aria-label="Filter the page">
      {pick("category", "Category", data?.categories, "All categories")}
      {pick("customer_state", "Customer state", data?.customer_states, "All states")}
      {pick("seller_state", "Seller state", data?.seller_states, "All states")}
      {any && <button type="button" className="ghost-btn" onClick={() => onChange({})}>Clear filters</button>}
    </div>
  );
}

export function PerformancePage() {
  const [slice, setSlice] = useState<SliceSel>({});
  const { data, error, isPending, refetch, isFetching } = usePerformance(slice);
  const [tab, setTab] = useState<Tab>("drivers");

  if (error) {
    return error.kind === "preparing"
      ? <LoadingState preparing subject="business performance" />
      : (
        <>
          <ErrorState error={error} onRetry={() => void refetch()} short="performance view" />
          {(slice.category || slice.customer_state || slice.seller_state) && <button type="button" className="ghost-btn" onClick={() => setSlice({})}>Clear filters</button>}
        </>
      );
  }
  if (isPending || !data) return <LoadingState preparing={false} subject="business performance" />;

  const { meta, guide } = data;
  const labels = [...data.sales_customers.kpis, ...data.orders_operations.kpis].flatMap((k) => [k.availability, k.evidence]);
  return (
    <ExplainProvider value={guide.explain}>
      <header className="page-head">
        <div>
          <h1>Business Performance</h1>
          <p className="page-sub">{monthLabel(meta.window.start)} to {monthLabel(meta.window.end)}{data.slice ? `, ${data.slice.label}` : ""}</p>
        </div>
        <HelpButton guide={guide} labels={labels} />
      </header>
      <FilterBar value={slice} onChange={setSlice} />
      {isFetching && <p className="slice-note" role="status">Working out the numbers for this selection</p>}
      {data.slice?.few && <p className="slice-note">Only {data.slice.orders_recent.toLocaleString("en-US")} orders in the latest 3 months for {data.slice.label}: changes this small can be chance.</p>}
      <Tabs tabs={TABS} value={tab} onChange={setTab} label="Performance view" idPrefix="perf-tab" panelId="perf-panel" />
      <div id="perf-panel" role="tabpanel" aria-labelledby={`perf-tab-${tab}`}>
        {tab === "drivers" ? <DriversView slice={slice} /> : (
          <div className="stack">
            <SalesCustomersTab data={data.sales_customers} details />
            <OrdersOperationsTab data={data.orders_operations} details />
          </div>
        )}
      </div>
    </ExplainProvider>
  );
}
