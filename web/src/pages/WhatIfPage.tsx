import { useEffect, useMemo, useState } from "react";
import { useRunWhatIf, usePortfolio, useWhatIfProduct, useWhatIfReport, useWhatIfSetup } from "../api/hooks";
import type { WhatIfRequest, WhatIfResult } from "../api/types";
import { Charts } from "../components/whatif/ResultView";
import { Guide } from "../components/whatif/Guide";
import { Lever } from "../components/whatif/Lever";
import { Comparison, type Saved } from "../components/whatif/ResultParts";
import { WhatIfTabs } from "../components/WhatIfTabs";
import { ErrorState, LoadingState } from "../components/StateViews";

type Values = Record<string, number>;
type Ran = { req: WhatIfRequest; result: WhatIfResult };
const sameLevers = (a: WhatIfRequest, b: WhatIfRequest) => JSON.stringify({ ...a, name: "" }) === JSON.stringify({ ...b, name: "" });

export function WhatIfPage() {
  const setupQ = useWhatIfSetup();
  const [focus, setFocus] = useState<"business" | "product">("business");
  const [productId, setProductId] = useState<string | null>(null);
  const [values, setValues] = useState<Values | null>(null);
  const [presetId, setPresetId] = useState("custom");
  const [name, setName] = useState("Scenario 1");
  const [ran, setRan] = useState<Ran | null>(null);
  const [saved, setSaved] = useState<Saved[]>([]);
  const run = useRunWhatIf();
  const portfolio = usePortfolio();
  const report = useWhatIfReport();
  const productQ = useWhatIfProduct(focus === "product" ? productId : null);
  const setup = setupQ.data;

  useEffect(() => {
    if (setup && values === null) setValues(Object.fromEntries(setup.sliders.map((s) => [s.key, s.default])));
  }, [setup, values]);

  const bounds = useMemo(() => (focus === "product" && productQ.data ? { min: productQ.data.price_min_pct, max: productQ.data.price_max_pct } : null), [focus, productQ.data]);
  // keep the price lever inside the prices this product has actually sold at
  useEffect(() => {
    if (bounds && values && (values.price_change_pct < bounds.min || values.price_change_pct > bounds.max)) {
      setValues({ ...values, price_change_pct: Math.min(Math.max(values.price_change_pct, bounds.min), bounds.max) });
    }
  }, [bounds, values]);

  if (setupQ.error) {
    return setupQ.error.kind === "preparing"
      ? <LoadingState preparing subject="what-if simulator" />
      : <ErrorState error={setupQ.error} onRetry={() => void setupQ.refetch()} short="what-if simulator" />;
  }
  if (setupQ.isPending || !setup || !values) return <LoadingState preparing={false} subject="what-if simulator" />;

  const request = (): WhatIfRequest => ({
    focus, product_id: focus === "product" ? productId : null, name: name.trim() || "Scenario",
    price_change_pct: values.price_change_pct, discount_pct: values.discount_pct, freight_change_pct: values.freight_change_pct,
    commission_pct: values.commission_pct, seller_cost_pct: values.seller_cost_pct, elasticity: values.elasticity,
  });
  const ready = focus === "business" || (productId !== null && !productQ.isPending && !productQ.isError);
  const stale = ran !== null && !sameLevers(ran.req, request());
  const resetResults = () => { setRan(null); setSaved([]); run.reset(); portfolio.reset(); report.reset(); };

  const chooseFocus = (f: "business" | "product") => {
    if (f === focus) return;
    setFocus(f); resetResults();
    if (f === "product" && productId === null) setProductId(setup.default_product_id);
  };
  const choosePreset = (id: string) => {
    setPresetId(id);
    const p = setup.presets.find((x) => x.id === id);
    if (p) setValues({ ...p.values });
  };
  const setLever = (key: string, v: number) => { setValues({ ...values, [key]: v }); setPresetId("custom"); };
  const go = () => { const req = request(); run.mutate(req, { onSuccess: (result) => setRan({ req, result }) }); };

  const decisions = setup.sliders.filter((s) => s.group === "decision");
  const assumptions = setup.sliders.filter((s) => s.group === "assumption");
  const reaction = assumptions.find((s) => s.key === "elasticity")!;
  const others = assumptions.filter((s) => s.key !== "elasticity");

  return (
    <>
      <header className="page-head">
        <div>
          <h1>What-If Simulation</h1>
          <p className="page-sub">Test a business decision on your past sales before you make it</p>
        </div>
        <Guide glossary={setup.glossary} />
      </header>
      <WhatIfTabs />
      <div className={`whatif-grid${ran ? " has-results" : ""}`}>
      <div className="whatif-controls">

      <section className="card step wi-s1" aria-labelledby="step1">
        <h2 id="step1"><span className="num" aria-hidden="true">1</span> What do you want to look at?</h2>
        <div className="tabs" role="radiogroup" aria-label="What to look at">
          {([["business", "The whole business"], ["product", "One product"]] as const).map(([id, label]) => (
            <button key={id} type="button" role="radio" aria-checked={focus === id} className="tab" aria-selected={focus === id} onClick={() => chooseFocus(id)}>{label}</button>
          ))}
        </div>
        {focus === "product" && (
          <>
            <label htmlFor="product-select" className="field-label">Choose a product</label>
            <select id="product-select" value={productId ?? ""} onChange={(e) => { setProductId(e.target.value); resetResults(); }}>
              {setup.products.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
            </select>
            {productQ.isError && <p role="alert" className="row check-bad">Could not load this product: {productQ.error.message}</p>}
            {productQ.data && (
              <div className="profile">
                <p className="row">{productQ.data.scope.scope_text}</p>
                <dl className="profile-grid">
                  <div><dt>What customers spent</dt><dd>{productQ.data.profile.order_value_text}</dd></div>
                  <div><dt>Orders</dt><dd>{productQ.data.profile.orders.toLocaleString("en-US")}</dd></div>
                  <div><dt>Sellers</dt><dd>{productQ.data.profile.sellers}</dd></div>
                  <div><dt>Average price</dt><dd>{productQ.data.profile.avg_price_text}</dd></div>
                  <div><dt>Price range seen</dt><dd>{productQ.data.profile.price_range_text}</dd></div>
                  <div><dt>Delivery charge</dt><dd>{productQ.data.profile.freight_share_text}</dd></div>
                </dl>
              </div>
            )}
          </>
        )}
      </section>

      <section className="card step wi-s2" aria-labelledby="step2">
        <h2 id="step2"><span className="num" aria-hidden="true">2</span> What do you want to change?</h2>
        <label htmlFor="preset" className="field-label">Start from a common situation</label>
        <select id="preset" value={presetId} onChange={(e) => choosePreset(e.target.value)}>
          {setup.presets.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
        </select>
        <div className="levers">
          {decisions.map((s) => (
            <Lever key={s.key} slider={s} value={values[s.key]} onChange={(v) => setLever(s.key, v)}
              min={s.key === "price_change_pct" && bounds ? bounds.min : undefined} max={s.key === "price_change_pct" && bounds ? bounds.max : undefined}
              hint={s.key === "price_change_pct" ? productQ.data?.price_hint : undefined} />
          ))}
        </div>
        <button type="button" className="secondary" onClick={() => choosePreset("custom")}>Reset all levers to today</button>
      </section>

      <section className="card step wi-s3" aria-labelledby="step3">
        <h2 id="step3"><span className="num" aria-hidden="true">3</span> How do you think customers will react?</h2>
        <Lever slider={reaction} value={values.elasticity} onChange={(v) => setLever("elasticity", v)}
          ends={["Customers react strongly", "Customers do not react"]} />
        <div className="quick" role="group" aria-label="Typical customer reactions">
          <button type="button" className="secondary" onClick={() => setLever("elasticity", 0)}>Customers do not react (0)</button>
          {setup.references.map((r) => (
            <button key={r.name} type="button" className="secondary" title={r.plain} onClick={() => setLever("elasticity", r.value)}>{r.name} average ({r.value})</button>
          ))}
        </div>
        <details>
          <summary>Other assumptions</summary>
          <div className="levers">{others.map((s) => <Lever key={s.key} slider={s} value={values[s.key]} onChange={(v) => setLever(s.key, v)} />)}</div>
        </details>
      </section>

      <section className="card step run-step wi-s4" aria-labelledby="step4">
        <h2 id="step4"><span className="num" aria-hidden="true">4</span> See what would happen</h2>
        <label htmlFor="scn-name" className="field-label">Give this scenario a name</label>
        <input id="scn-name" type="text" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
        <button type="button" className="primary" disabled={!ready || run.isPending} onClick={go}>{run.isPending ? "Working it out…" : "Show me what happens"}</button>
        {run.isError && <p role="alert" className="row check-bad">Could not run this scenario: {run.error.message}</p>}
      </section>

      </div>
      <div className="whatif-outcome">
      {ran && (
        <Charts result={ran.result} request={ran.req} setup={setup} stale={stale} portfolio={portfolio} report={report}
          onPortfolio={() => portfolio.mutate(ran.req)} onReport={() => report.mutate(ran.req)}
          onSave={() => setSaved((cur) => [...cur.filter((s) => s.name !== ran.result.name), { name: ran.result.name, rows: ran.result.compare }])} />
      )}
      {saved.length > 0 && <Comparison saved={saved} onClear={() => setSaved([])} />}
      </div>
      </div>
    </>
  );
}
