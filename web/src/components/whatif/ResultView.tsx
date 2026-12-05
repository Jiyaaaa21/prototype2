import type { UseMutationResult } from "@tanstack/react-query";
import { useState } from "react";
import type { ApiError } from "../../api/client";
import type { WhatIfPortfolio, WhatIfReport, WhatIfRequest, WhatIfResult, WhatIfSetup } from "../../api/types";
import { Drawer } from "../Drawer";
import { ChangeBars, MonthChart, SellerChart, TodayVsChange } from "./Charts";
import { Flow } from "./Flow";
import { ActionsBar, BreakEvenSection, PortfolioSection, ResultCard, Trace, Trust } from "./ResultParts";

/** Everything shown after a run, in the order an owner reads it: answer, trust, why, detail. */
export function Charts({ result: r, request, setup, stale, portfolio, report, onPortfolio, onReport, onSave }: {
  result: WhatIfResult; request: WhatIfRequest; setup: WhatIfSetup; stale: boolean;
  portfolio: UseMutationResult<WhatIfPortfolio, ApiError, WhatIfRequest>; report: UseMutationResult<WhatIfReport, ApiError, WhatIfRequest>;
  onPortfolio: () => void; onReport: () => void; onSave: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [lead, ...rest] = r.headline;
  return (
    <div className="stack results" aria-live="polite">
      <header className="page-head">
        <h2 id="results-title">Results: {r.name}</h2>
        <p className="page-sub">{r.scope.label}: {r.scope.scope_text} · {r.period}</p>
      </header>
      {stale && <p className="card stale" role="status">You have changed the levers since this result. Press <b>Show me what happens</b> to update it.</p>}
      <section className="card headline-card" aria-labelledby="results-title">
        <p className="lead">{lead}</p>
        {rest.length > 0 && <button type="button" className="ghost-btn" onClick={() => setOpen(true)}>About this scenario</button>}
        {open && (
          <Drawer title="About this scenario" onClose={() => setOpen(false)}>
            {r.changes.length > 0 && <ul className="caveats">{r.changes.map((c) => <li key={c}>{c}</li>)}</ul>}
            {rest.map((h) => <p key={h} className="row">{h}</p>)}
          </Drawer>
        )}
      </section>
      <div className="kpi-grid" role="group" aria-label="What would change">{r.cards.map((c) => <ResultCard key={c.key} c={c} />)}</div>
      <Trust r={r} setup={setup} />
      <div className="grid2">
        <TodayVsChange rows={r.compare} />
        <ChangeBars rows={r.compare} />
      </div>
      <MonthChart rows={r.months} />
      <section className="card" aria-labelledby="flow-title">
        <h3 id="flow-title">How the change travels through your business</h3>
        <Flow nodes={r.flow_nodes} edges={r.flow_edges} />
      </section>
      <SellerChart rows={r.sellers} />
      {r.break_even && <BreakEvenSection be={r.break_even} setup={setup} />}
      {r.scope.focus === "product" && <PortfolioSection mutation={portfolio} onRun={onPortfolio} />}
      <ActionsBar mutation={report} onReport={onReport} onSave={onSave} whole={request.focus === "business"} />
      <Trace trace={r.trace} />
    </div>
  );
}
