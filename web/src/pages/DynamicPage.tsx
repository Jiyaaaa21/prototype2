import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useDynamicSetup, useRunDynamic } from "../api/hooks";
import type { DynamicRequest, DynamicResult } from "../api/types";
import { CompareTab, useRobustSearch } from "../components/dynamic/CompareTab";
import { ExpertsTab } from "../components/dynamic/ExpertsTab";
import { ImpactTab } from "../components/dynamic/ImpactTab";
import { useStoredExperts } from "../components/dynamic/storedExperts";
import { Tabs } from "../components/Tabs";
import { DynResult } from "../components/dynamic/DynResult";
import { dynReadout, sliderGroup } from "../components/dynamic/readouts";
import { ErrorState, LoadingState } from "../components/StateViews";
import { Lever } from "../components/whatif/Lever";
import { WhatIfTabs } from "../components/WhatIfTabs";
import { ForwardSection } from "../components/ForwardSection";

type Values = Record<string, number>;
type TabId = "live" | "impact" | "compare" | "experts";
const TABS: { id: TabId; label: string }[] = [
  { id: "live", label: "Live simulation" },
  { id: "impact", label: "What matters most" },
  { id: "compare", label: "Compare adjusters" },
  { id: "experts", label: "Experts and advice" },
];
type Ran = { req: DynamicRequest; result: DynamicResult };
const sameSettings = (a: DynamicRequest, b: DynamicRequest) => JSON.stringify({ ...a, name: "" }) === JSON.stringify({ ...b, name: "" });

export function DynamicPage() {
  const setupQ = useDynamicSetup();
  const setup = setupQ.data;
  const [values, setValues] = useState<Values | null>(null);
  const [announced, setAnnounced] = useState(false);
  const [controller, setController] = useState<string | null>(null);
  const [rule, setRule] = useState<string | null>(null);
  const [name, setName] = useState("Month-by-month scenario 1");
  const [ran, setRan] = useState<Ran | null>(null);
  const run = useRunDynamic();
  const [tab, setTab] = useState<TabId>("live");
  const [experts, setExperts] = useStoredExperts();
  const [spread, setSpread] = useState(0.5);

  const search = useRobustSearch(() => (values && controller && rule
    ? { name: name.trim() || "Scenario", orders_target_pct: values.orders_target_pct, target_month: values.target_month, shock_pct: values.shock_pct, shock_month: values.shock_month,
        shock_announced: announced, true_elasticity: values.true_elasticity, lag_months: values.lag_months, dead_time_months: values.dead_time_months, noise_pct: values.noise_pct,
        assumed_elasticity: values.assumed_elasticity, controller, rule, experts, spread }
    : null));

  useEffect(() => {
    if (setup && values === null) {
      setValues(Object.fromEntries(setup.sliders.map((s) => [s.key, s.default])));
      setController(setup.default_controller);
      setRule(setup.default_rule);
    }
  }, [setup, values]);

  const header = (
    <header className="page-head">
      <div>
        <h1>What-If Simulation</h1>
        <p className="page-sub">Your business, month by month</p>
      </div>
    </header>
  );
  if (setupQ.error) {
    return (
      <>{header}<WhatIfTabs />
        {setupQ.error.kind === "preparing" ? <LoadingState preparing subject="month-by-month simulator" /> : <ErrorState error={setupQ.error} onRetry={() => void setupQ.refetch()} short="month-by-month simulator" />}</>
    );
  }
  if (setupQ.isPending || !setup || !values || !controller || !rule) return <>{header}<WhatIfTabs /><LoadingState preparing={false} subject="month-by-month simulator" /></>;

  const labels = setup.window.month_labels;
  const request = (): DynamicRequest => ({
    name: name.trim() || "Scenario", orders_target_pct: values.orders_target_pct, target_month: values.target_month,
    shock_pct: values.shock_pct, shock_month: values.shock_month, shock_announced: announced, true_elasticity: values.true_elasticity,
    lag_months: values.lag_months, dead_time_months: values.dead_time_months, noise_pct: values.noise_pct,
    assumed_elasticity: values.assumed_elasticity, controller, rule,
  });
  const stale = ran !== null && !sameSettings(ran.req, request());
  const set = (key: string, v: number) => setValues({ ...values, [key]: v });
  const go = () => { const req = request(); run.mutate(req, { onSuccess: (result) => setRan({ req, result }) }); };
  const levers = (group: "target" | "market" | "controller") =>
    sliderGroup(setup, group).map((s) => <Lever key={s.key} slider={s} value={values[s.key]} onChange={(v) => set(s.key, v)} format={(v) => dynReadout(s.key, v, labels)} />);
  const chosen = setup.controllers.find((c) => c.id === controller);
  const chosenRule = setup.rules.find((r) => r.id === rule);

  return (
    <>
      {header}
      <WhatIfTabs />
      <ForwardSection />
      <Tabs tabs={TABS} value={tab} onChange={setTab} label="Month-by-month views" idPrefix="dyn-tab" panelId="dyn-panel" />
      <div id="dyn-panel" role="tabpanel" aria-labelledby={`dyn-tab-${tab}`}>
        {tab === "impact" && <ImpactTab assumedElasticity={values.assumed_elasticity} onElasticity={(v) => setValues({ ...values, assumed_elasticity: v })} />}
        {tab === "compare" && <CompareTab base={request()} search={search} />}
        {tab === "experts" && (
          <ExpertsTab experts={experts} setExperts={setExperts} spread={spread} setSpread={setSpread} adviceBase={request()}
            onUseValue={(v) => setValues({ ...values, true_elasticity: v, assumed_elasticity: v })} />
        )}
        {tab === "live" && (
          <>
          <section className="card step" aria-labelledby="dstep1">
            <h2 id="dstep1"><span className="num" aria-hidden="true">1</span> What do you want to test?</h2>
            <div className="levers">{levers("target")}</div>
            <label className="check"><input type="checkbox" checked={announced} onChange={(e) => setAnnounced(e.target.checked)} /> The demand change is announced in advance, so the adjuster can prepare</label>
          </section>

          <section className="card step" aria-labelledby="dstep2">
            <h2 id="dstep2"><span className="num" aria-hidden="true">2</span> How do customers behave? <span className="tag asm">Assumptions</span></h2>
            <div className="levers">{levers("market")}</div>
          </section>

          <section className="card step" aria-labelledby="dstep3">
            <h2 id="dstep3"><span className="num" aria-hidden="true">3</span> How does the automatic adjuster (PI controller) work?</h2>
            <div className="levers">{levers("controller")}</div>
            <label htmlFor="ctl" className="field-label">Type of adjuster (PI controller)</label>
            <select id="ctl" value={controller} onChange={(e) => setController(e.target.value)}>
              {setup.controllers.map((c) => <option key={c.id} value={c.id}>{c.id}, {c.label.toLowerCase()}</option>)}
            </select>

            {chosen && <p className="lever-help" id="ctl-help">{chosen.plain}</p>}
            <Link to="/control" className="ctl-link">Compare every controller in PI Control</Link>
            <details>
              <summary>Advanced: tuning style</summary>
              <label htmlFor="rule" className="field-label">How firmly it reacts</label>
              <select id="rule" value={rule} onChange={(e) => setRule(e.target.value)}>
                {setup.rules.map((r) => <option key={r.id} value={r.id}>{r.label}: {r.plain}</option>)}
              </select>
              {chosenRule && <p className="lever-help">{chosenRule.technical}</p>}
              {chosen && <p className="lever-help">{chosen.technical}</p>}
            </details>
          </section>

          <section className="card step run-step" aria-labelledby="dstep4">
            <h2 id="dstep4"><span className="num" aria-hidden="true">4</span> See what would happen</h2>
            <label htmlFor="dyn-name" className="field-label">Give this scenario a name</label>
            <input id="dyn-name" type="text" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
            <button type="button" className="primary" disabled={run.isPending} onClick={go}>{run.isPending ? "Working it out…" : "Show me month by month"}</button>
            {run.isError && <p role="alert" className="row check-bad">Could not run this scenario: {run.error.message}</p>}
          </section>

          {ran && <DynResult result={ran.result} setup={setup} stale={stale} />}

          </>
        )}
      </div>
    </>
  );
}
