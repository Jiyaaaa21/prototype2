import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { ReferenceArea, ReferenceLine } from "recharts";
import { useExploreMonth, useExplorePeriod } from "../api/hooks";
import type { ExMonth } from "../api/types";
import { percent, signed } from "../format";
import { Drawer } from "./Drawer";
import { value } from "./valueFormat";
import { useTwinClock } from "./TwinClock";

/* Interactions shared by every chart on a page:
   - hovering a month marks the same month on every chart (linked hover);
   - clicking a month opens that month in detail, as known at the twin clock month. */
type Ctx = { hover: string | null; setHover: (m: string | null) => void; openMonth: (m: string) => void };
const ExploreCtx = createContext<Ctx>({ hover: null, setHover: () => {}, openMonth: () => {} });

export function ExploreProvider({ children }: { children: ReactNode }) {
  const [hover, setHover] = useState<string | null>(null);
  const [month, setMonth] = useState<string | null>(null);
  const ctx = useMemo(() => ({ hover, setHover, openMonth: setMonth }), [hover]);
  return (
    <ExploreCtx.Provider value={ctx}>
      {children}
      {month && <MonthPanel month={month} onClose={() => setMonth(null)} />}
    </ExploreCtx.Provider>
  );
}

export const useExplore = () => useContext(ExploreCtx);

type ChartState = { activeLabel?: string | number } | null | undefined;
const label = (s: ChartState) => (s && s.activeLabel != null ? String(s.activeLabel) : null);
const MONTH = /^\d{4}-\d{2}$/;

/**
 * Props and marks for a Recharts chart whose x axis is "YYYY-MM" months. Spread `chart` on the chart and put
 * `marks` among its children. With `onRange`, dragging across months selects a period instead of opening one.
 */
export function useLinkedChart(opts: { onRange?: (a: string, b: string) => void; clickable?: (m: string) => boolean } = {}) {
  const { hover, setHover, openMonth } = useExplore();
  const [drag, setDrag] = useState<[string, string] | null>(null);
  const { onRange, clickable } = opts;
  const finish = useCallback((s: ChartState) => {
    const end = label(s) ?? drag?.[1] ?? null;
    if (drag && end && drag[0] !== end && onRange) {
      const [a, b] = drag[0] < end ? [drag[0], end] : [end, drag[0]];
      onRange(a, b);
    } else if (drag && MONTH.test(drag[0]) && (!clickable || clickable(drag[0]))) {
      openMonth(drag[0]);
    }
    setDrag(null);
  }, [drag, onRange, clickable, openMonth]);
  const chart = {
    onMouseMove: (s: ChartState) => {
      const m = label(s);
      if (m !== hover) setHover(m);
      if (drag && m && m !== drag[1]) setDrag([drag[0], m]);
    },
    onMouseLeave: () => { setHover(null); if (drag) setDrag(null); },
    onMouseDown: (s: ChartState) => { const m = label(s); if (m) setDrag([m, m]); },
    onMouseUp: finish,
    style: { cursor: "pointer" },
  };
  /** The hover line and the drag area; `yAxisId` when the chart names its y axes. */
  const marks = (yAxisId?: string) => [
    hover && MONTH.test(hover) ? <ReferenceLine key="hover" x={hover} yAxisId={yAxisId} stroke="#18221e" strokeOpacity={0.35} strokeWidth={1} /> : null,
    drag && drag[0] !== drag[1] ? <ReferenceArea key="drag" x1={drag[0]} x2={drag[1]} yAxisId={yAxisId} fill="#2563eb" fillOpacity={0.12} strokeOpacity={0} /> : null,
  ];
  return { chart, marks };
}

/* ---------------------------------------------------------------- one month in detail */
const change = (k: ExMonth["kpis"][number], v: number | null) => {
  if (v == null) return null;
  const text = k.change_kind === "relative" ? `${signed(v * 100, 1)}%` : k.unit === "ratio" ? `${signed(v * 100, 1)} pts` : signed(v, 2);
  const good = k.higher_is_better ? v > 0 : v < 0;
  return <span className={`chip ${Math.abs(v) < 1e-9 ? "none" : good ? "good" : "bad"}`}>{text}</span>;
};

function Shares({ title, rows }: { title: string; rows: { name: string; share: number; sub: string }[] }) {
  const top = Math.max(...rows.map((r) => r.share), 0.0001);
  return (
    <div className="mp-block">
      <h3>{title}</h3>
      <ol className="mp-shares">
        {rows.map((r) => (
          <li key={r.name}>
            <span className="mp-name">{r.name}</span>
            <span className="mp-track"><i style={{ width: `${(r.share / top) * 100}%` }} /></span>
            <span className="mp-sub">{r.sub}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

export function MonthPanel({ month, onClose }: { month: string; onClose: () => void }) {
  const { asOf } = useTwinClock();
  const { data, error, isPending } = useExploreMonth(month, asOf);
  const title = data?.label ?? new Date(`${month}-01T00:00:00`).toLocaleString("en-US", { month: "short", year: "numeric" });
  return (
    <Drawer title={title} onClose={onClose}>
      {error ? <p className="mp-note" role="alert">{error.message}</p>
        : isPending || !data ? <p className="mp-note" role="status">Loading the month</p> : (
          <div className="mp">
            <table className="ytable mp-kpis" aria-label={`${data.label} key numbers`}>
              <thead><tr><th>Measure</th><th>Value</th><th>vs month before</th><th>vs a year before</th></tr></thead>
              <tbody>
                {data.kpis.map((k) => (
                  <tr key={k.key}>
                    <td>{k.name}</td>
                    <td><strong>{k.value == null ? "–" : value(k.unit, k.value)}</strong></td>
                    <td>{change(k, k.vs_previous) ?? "–"}</td>
                    <td>{change(k, k.vs_last_year) ?? "–"}</td>
                  </tr>
                ))}
                {data.delivery_days != null && <tr><td>Delivery time</td><td><strong>{data.delivery_days.toFixed(1)} days</strong></td><td>–</td><td>–</td></tr>}
              </tbody>
            </table>
            <Shares title="Top categories by sales" rows={data.categories.map((c) => ({ name: c.name, share: c.share, sub: percent(c.share) }))} />
            <Shares title="Top customer states by orders" rows={data.states.map((s) => ({ name: s.name, share: s.share, sub: `${s.orders.toLocaleString("en-US")} orders` }))} />
            <Shares title="Largest sellers by sales" rows={data.sellers.map((s) => ({ name: s.name, share: s.share, sub: value("BRL", s.sales) }))} />
          </div>
        )}
    </Drawer>
  );
}

/* ---------------------------------------------------------------- a chosen period against the one before */
export function PeriodStrip({ range, onClear }: { range: [string, string]; onClear: () => void }) {
  const { asOf } = useTwinClock();
  const { data, error } = useExplorePeriod(range, asOf);
  return (
    <section className="ps" aria-label="Chosen period">
      <div className="ps-head">
        <h3>{data ? <>{data.label}{data.previous_label && <span className="ps-vs"> against {data.previous_label}</span>}</> : "Comparing the chosen period"}</h3>
        <button type="button" className="ghost-btn" onClick={onClear}>Clear the period</button>
      </div>
      {error ? <p className="mp-note" role="alert">{error.message}</p> : data && (
        <>
          {data.previous_reason && <p className="mp-note">{data.previous_reason}</p>}
          <div className="kpi-grid ps-grid" role="group" aria-label="Key numbers for the chosen period">
            {data.kpis.map((k) => (
              <article key={k.key} className="card kpi tile" aria-label={k.name}>
                <h3>{k.name}</h3>
                <div className="kpi-value">{k.current == null ? "–" : value(k.unit, k.current)}</div>
                <div className="tile-foot ps-foot">
                  {k.change == null ? <span className="chip none">No earlier period</span>
                    : change({ ...k, vs_previous: k.change, vs_last_year: null, value: k.current }, k.change)}
                  {k.previous != null && <span>was {value(k.unit, k.previous)}</span>}
                </div>
              </article>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
