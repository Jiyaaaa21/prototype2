import { useState } from "react";
import { useComponents } from "../api/hooks";
import { ComponentCard, ComponentDrawer, KIND } from "../components/ComponentCard";
import { ComponentMap } from "../components/ComponentMap";
import { ExplainProvider, HelpButton } from "../components/PageGuide";
import { Relationships } from "../components/Relationships";
import { ErrorState, LoadingState } from "../components/StateViews";
import { formatDateTime, monthLabel } from "../format";

export function ComponentsPage() {
  const { data, error, isPending, refetch } = useComponents();
  const [open, setOpen] = useState<string | null>(null);

  if (error) {
    return error.kind === "preparing"
      ? <LoadingState preparing subject="business components" />
      : <ErrorState error={error} onRetry={() => void refetch()} short="components view" />;
  }
  if (isPending || !data) return <LoadingState preparing={false} subject="business components" />;

  const { meta, guide } = data;
  const labels = [
    ...data.components.flatMap((c) => [...c.kpis.flatMap((k) => [k.availability, k.evidence]), ...c.issues.map((i) => KIND[i.kind] ?? i.kind), ...c.not_measured.map((n) => n.availability)]),
    ...data.relationships.flatMap((r) => r.links.map((l) => l.kind_label)),
  ];
  return (
    <ExplainProvider value={guide.explain}>
      <header className="page-head">
        <div>
          <h1>Business Components</h1>
          <p className="page-sub">{monthLabel(meta.window.start)} to {monthLabel(meta.window.end)} · the six parts of the business, with the KPIs and issues measured for each</p>
          <p className="page-updated">Updated {formatDateTime(meta.generated_at)}</p>
        </div>
        <HelpButton guide={guide} labels={labels} />
      </header>
      <ComponentMap map={data.map} onOpen={setOpen} />
      <section aria-label="Business components">
        <div className="comp-grid">{data.components.map((c) => <ComponentCard key={c.key} c={c} onOpen={() => setOpen(c.key)} />)}</div>
      </section>
      <Relationships items={data.relationships} note={data.note} />
      {open && <ComponentDrawer c={data.components.find((c) => c.key === open)!} onClose={() => setOpen(null)} />}
    </ExplainProvider>
  );
}
