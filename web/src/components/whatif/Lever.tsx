import type { WhatIfSlider } from "../../api/types";

export type LeverSpec = Omit<WhatIfSlider, "group">;
import { readout } from "./levers";

export function Lever({ slider, value, onChange, min, max, hint, ends, format }: {
  slider: LeverSpec; value: number; onChange: (v: number) => void; min?: number; max?: number; hint?: string; ends?: [string, string]; format?: (v: number) => string;
}) {
  const id = `lever-${slider.key}`;
  return (
    <div className="lever">
      <div className="lever-top">
        <label htmlFor={id} title={slider.help}>{slider.label}</label>
        <output htmlFor={id} className="lever-value" aria-label={`${slider.label} is set to`}>{format ? format(value) : readout(slider, value)}</output>
      </div>
      <input id={id} type="range" min={min ?? slider.min} max={max ?? slider.max} step={slider.step} value={value}
        aria-describedby={`${id}-help`} onChange={(e) => onChange(Number(e.target.value))} />
      {"assumption" in slider && slider.assumption ? <span className="tag asm lever-tag">Assumption</span> : null}
      {ends && <div className="lever-ends" aria-hidden="true"><span>{ends[0]}</span><span>{ends[1]}</span></div>}
      <p id={`${id}-help`} className={hint ? "lever-help" : "sr-only"}>{slider.help}{hint ? ` ${hint}` : ""}</p>      {/* the explanation is a hover hint on the label; screen readers still get it */}
    </div>
  );
}
