import { useState } from "react";
import { useActionsScenario } from "../api/hooks";
import type { ActionsSetup } from "../api/types";
import { BarList } from "./Product";
import { useExplain } from "./PageGuide";

export function ActionScenario({ setup }: { setup: ActionsSetup }) {
  const explain = useExplain();
  const [kind, setKind] = useState<"routes" | "sellers">("routes");
  const [effect, setEffect] = useState("");
  const run = useActionsScenario();
  const label = (id: string) => setup.groups.find((g) => g.id === id)!.title.replace(" above the typical late rate", "");

  return (
    <section className="card" aria-labelledby="act-scenario-title">
      <h3 id="act-scenario-title">What if a fix works? <span className="tag asm" title={explain(setup.evidence_assumption)}>{setup.evidence_assumption}</span></h3>
      <p className="caption">Nothing in the data says how much a fix would help, so you choose. The answer is a scenario built on your choice, not a forecast.</p>
      <form onSubmit={(e) => { e.preventDefault(); if (effect) run.mutate({ kind, effect: Number(effect) }); }}>
        <label className="late-field-label">Fix which?
          <select value={kind} onChange={(e) => setKind(e.target.value as "routes" | "sellers")}>
            <option value="routes">{label("routes")}</option>
            <option value="sellers">{label("sellers")}</option>
          </select>
        </label>
        <fieldset className="act-effects">
          <legend>How much would a fix help?</legend>
          {setup.effect_options.map((o) => (
            <label key={o.value} className="act-effect">
              <input type="radio" name="effect" value={o.value} checked={effect === o.value} onChange={() => setEffect(o.value)} /> {o.label}
            </label>
          ))}
        </fieldset>
        <button type="submit" className="primary" disabled={!effect || run.isPending}>{run.isPending ? "Working…" : "Show this scenario"}</button>
      </form>
      {run.error && <p role="alert" className="late-error">{run.error.kind === "network" ? "Cannot reach the BizTwin API." : run.error.message}</p>}
      {run.data && !run.isPending && (
        <div className="card late-result" role="region" aria-label="Scenario result" aria-live="polite">
          <p className="pred-main">{run.data.headline}</p>
          {run.data.steps.length > 0 && (
            <BarList label="Late orders avoided by each fix, in order" tone="accent"
              rows={run.data.steps.map((x) => ({ id: String(x.rank), label: `${x.rank}. ${x.label}`, value: x.avoided, text: `${x.avoided_text} · running total ${x.cumulative_text}` }))} />
          )}
          <p className="caption">{run.data.note}</p>
        </div>
      )}
    </section>
  );
}
