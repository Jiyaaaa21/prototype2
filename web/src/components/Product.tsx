import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import { Info } from "lucide-react";
import { useState } from "react";
import type { ReactNode } from "react";
import { Drawer } from "./Drawer";
import { useExplain } from "./PageGuide";

/** A chart card: a title, an optional small "about" button that opens the detail in a side panel, and an optional one-line caption. */
export function Panel({ title, about, caption, height = 280, children }: {
  title: string; about?: { title?: string; parts: Array<[string, string | null | undefined]> }; caption?: string | null; height?: number | "auto"; children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const parts = about?.parts.filter(([, t]) => !!t) ?? [];
  return (
    <figure className="card chart" role="group" aria-label={title}>
      <div className="chart-head">
        <h3>{title}</h3>
        {parts.length > 0 && <button type="button" className="icon-btn" aria-label={`About ${title}`} onClick={() => setOpen(true)}><Info size={16} aria-hidden="true" /></button>}
      </div>
      <div style={{ width: "100%", height }}>{children}</div>
      {caption && <figcaption>{caption}</figcaption>}
      {open && (
        <Drawer title={about?.title ?? title} onClose={() => setOpen(false)}>
          {parts.map(([h, t]) => <div key={h} className="dpart"><h3>{h}</h3><p>{t}</p></div>)}
        </Drawer>
      )}
    </figure>
  );
}

export type Row = { id: string; label: string; value: number; text: string; badge?: string };

/** A ranked list drawn as bars. Each bar is as long as its value against the largest one shown; selecting a row opens it. */
export function BarList({ rows, label, onOpen, tone = "accent" }: { rows: Row[]; label: string; onOpen?: (id: string) => void; tone?: "accent" | "blue" | "amber" | "red" }) {
  const top = Math.max(...rows.map((r) => r.value), 0) || 1;
  return (
    <ol className="barlist" aria-label={label}>
      {rows.map((r) => (
        <li key={r.id}>
          <button type="button" className="bl-row" disabled={!onOpen} aria-label={`${r.label}: ${r.text}`} onClick={() => onOpen?.(r.id)}>
            <span className="bl-label">{r.label}{r.badge && <span className="badge rec">{r.badge}</span>}</span>
            <span className="bl-track"><span className={`bl-fill ${tone}`} style={{ width: `${Math.max(0, (r.value / top) * 100)}%` }} /></span>
            <span className="bl-text">{r.text}</span>
          </button>
        </li>
      ))}
    </ol>
  );
}

/** A key number: its name and value. Selecting it opens what it is, how it is measured and its limits. */
export function Stat({ name, value, onOpen, sub }: { name: string; value: string; onOpen: () => void; sub?: string }) {
  return (
    <article className="card kpi tile" aria-label={name}>
      <h3>{name}</h3>
      <div className="kpi-value">{value}</div>
      {sub && <div className="tile-foot"><span className="chip none">{sub}</span></div>}
      <button type="button" className="tile-hit" aria-label={`Open ${name}`} onClick={onOpen} />
    </article>
  );
}

/** The detail of one key number: what it is, its limit, and how much data it rests on. Every line is the API's. */
export function StatDrawer({ name, value, plain, definition, limitation, availability, evidence, sample, onClose }: {
  name: string; value: string; plain?: string | null; definition?: string | null; limitation?: string | null; availability?: string | null;
  evidence?: string | null; sample?: number | null; onClose: () => void;
}) {
  const explain = useExplain();
  return (
    <Drawer title={name} kicker={evidence ? <span className="chip evidence" title={explain(evidence)}>{evidence}</span> : undefined} onClose={onClose}>
      <p className="dlead">{value}</p>
      {plain && <p>{plain}</p>}
      {definition && <div className="dpart"><h3>How it is measured</h3><p>{definition}</p></div>}
      {limitation && <div className="dpart"><h3>Keep in mind</h3><p>{limitation}</p></div>}
      {availability && <p className="meta"><b>Data:</b> <span title={explain(availability)}>{availability}</span>{sample != null && <>, {sample.toLocaleString("en-US")} records</>}</p>}
    </Drawer>
  );
}

/** Every year of a monthly series, chosen with a small switch. Shown only when the series spans more than one year. */
export function YearSwitch({ years, value, onChange }: { years: number[]; value: number | null; onChange: (y: number | null) => void }) {
  if (years.length < 2) return null;
  return (
    <div className="seg yearpick" role="group" aria-label="Year shown">
      <button type="button" aria-pressed={value === null} onClick={() => onChange(null)}>All years</button>
      {years.map((y) => <button key={y} type="button" aria-pressed={value === y} onClick={() => onChange(y)}>{y}</button>)}
    </div>
  );
}

/** The unbroken run of full-volume months ending at the latest one: the start-up months (late 2016) and the
 * cut-off months have a handful of orders and would read as collapses on a chart. */
export function fullRun<T extends { month: string; sparse?: boolean }>(rows: T[]): T[] {
  const ok = [...rows].filter((r) => !r.sparse).sort((a, b) => a.month.localeCompare(b.month));
  const idx = (m: string) => Number(m.slice(0, 4)) * 12 + Number(m.slice(5, 7));
  let k = ok.length - 1;
  while (k > 0 && idx(ok[k].month) - idx(ok[k - 1].month) === 1) k--;
  const keep = new Set(ok.slice(Math.max(k, 0)).map((r) => r.month));
  return rows.filter((r) => keep.has(r.month));
}
const full = fullRun;
export const yearsOf = (months: { month: string; sparse?: boolean }[]) => [...new Set(full(months).map((m) => Number(m.month.slice(0, 4))))].sort();
/** Full-volume months only (start-up and cut-off months would read as collapses), narrowed to one year when given. */
export const inYearOf = <T extends { month: string; sparse?: boolean }>(rows: T[], year: number | null) =>
  full(rows).filter((r) => year === null || r.month.startsWith(String(year)));

export type Slice = { id: string; label: string; value: number; text: string; color: string };

/** A donut with a clickable legend. The legend carries the figures, so the chart is never the only place a number appears. */
export function Donut({ slices, label, onOpen }: { slices: Slice[]; label: string; onOpen?: (id: string) => void }) {
  const shown = slices.filter((s) => s.value > 0);
  return (
    <div className="donut-wrap">
      <div style={{ width: "100%", height: 200 }} aria-hidden="true">
        <ResponsiveContainer>
          <PieChart>
            <Pie data={shown} dataKey="value" nameKey="label" innerRadius="58%" outerRadius="92%" paddingAngle={2} stroke="none" onClick={(d: { id?: string }) => d.id && onOpen?.(d.id)}>
              {shown.map((s) => <Cell key={s.id} fill={s.color} />)}
            </Pie>
            <Tooltip formatter={(v: number, n: string) => [slices.find((s) => s.label === n)?.text ?? v, n]} contentStyle={{ background: "#FFFFFF", border: "1px solid #E5E7EB", borderRadius: 8 }} />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <ul className="legend-list" aria-label={label}>
        {slices.map((s) => (
          <li key={s.id}>
            <button type="button" disabled={!onOpen} aria-label={`${s.label}: ${s.text}`} onClick={() => onOpen?.(s.id)}>
              <span className="sw" style={{ background: s.color }} /><span>{s.label}</span><span className="v">{s.text}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
