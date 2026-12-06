import type { UseMutationResult } from "@tanstack/react-query";
import type { ApiError } from "../../api/client";
import type { WhatIfPortfolio, WhatIfReport, WhatIfRequest, WhatIfResult, WhatIfSetup } from "../../api/types";
import { ChangeBars, MonthChart, SellerChart, TodayVsChange } from "./Charts";
import { ActionsBar, BreakEvenSection, PortfolioSection, ResultCard, Trace, Trust } from "./ResultParts";

/** Everything shown after a run, in the order an owner reads it: answer, trust, why, detail. */
export function Charts({ result: r, request, setup, stale, portfolio, report, onPortfolio, onReport, onSave }: {
  result: WhatIfResult; request: WhatIfRequest; setup: WhatIfSetup; stale: boolean;
  portfolio: UseMutationResult<WhatIfPortfolio, ApiError, WhatIfRequest>; report: UseMutationResult<WhatIfReport, ApiError, WhatIfRequest>;
  onPortfolio: () => void; onReport: () => void; onSave: () => void;
}) {
  return (
    <section className="stack results" aria-live="polite" aria-labelledby="results-title">
      <header className="page-head">
        <h2 id="results-title">Results: {r.name}</h2>
        <p className="page-sub">{r.scope.label}: {r.scope.scope_text}, {r.period}</p>
      </header>
      {stale && <p className="rc-stale" role="status">The levers have changed since this result. Press <b>Show me what happens</b> to update it.</p>}
      <div className="kpi-grid" role="group" aria-label="What would change">{r.cards.map((c) => <ResultCard key={c.key} c={c} />)}</div>
      <Trust r={r} setup={setup} />
      <div className="grid2">
        <TodayVsChange rows={r.compare} />
        <ChangeBars rows={r.compare} />
      </div>
      <MonthChart rows={r.months} />
      <SellerChart rows={r.sellers} />
      {r.break_even && <BreakEvenSection be={r.break_even} setup={setup} />}
      {r.scope.focus === "product" && <PortfolioSection mutation={portfolio} onRun={onPortfolio} />}
      <ActionsBar mutation={report} onReport={onReport} onSave={onSave} whole={request.focus === "business"} />
      <Trace trace={r.trace} />
    </section>
  );
}
