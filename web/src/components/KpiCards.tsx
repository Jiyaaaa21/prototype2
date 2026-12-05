import { Maximize2 } from "lucide-react";
import { inYear, RATE_LIKE } from "./TrendCharts";
import type { KPI, MonthlyPoint, YearTotal } from "../api/types";

export function Sparkline({ values }: { values: number[] }) {
  if (values.length < 2) return null;
  const w = 120, h = 34, lo = Math.min(...values), span = Math.max(...values) - lo || 1;
  const pts = values.map((v, i) => `${((i * w) / (values.length - 1)).toFixed(1)},${(h - 3 - ((v - lo) / span) * (h - 8)).toFixed(1)}`);
  return (
    <svg className="spark" viewBox={`0 0 ${w} ${h}`} aria-hidden="true" focusable="false">
      <polygon points={`0,${h} ${pts.join(" ")} ${w},${h}`} className="spark-area" />
      <polyline points={pts.join(" ")} className="spark-line" />
    </svg>
  );
}

const MONTHLY = ["gmv", "orders", "aov", "cancellation_rate", "on_time_rate", "satisfaction"] as const;
type Key = (typeof MONTHLY)[number];
const isKey = (k: string): k is Key => (MONTHLY as readonly string[]).includes(k);

/**
 * One key number with its change and its monthly shape. Choosing it shows that measure on the trend chart; the small button opens it in full.
 * With `total` (one calendar year chosen) the tile shows that year's figure and its label instead of the change against the previous months.
 */
export function KpiCard({ kpi, months, series = [], selected = false, onSelect, onDetails, total }: {
  kpi: KPI; months: number; series?: number[]; selected?: boolean; onSelect?: () => void; onDetails?: () => void;
  total?: { label: string; text: string };
}) {
  const prev = kpi.vs_previous;
  return (
    <article className={`card kpi tile${selected ? " sel" : ""}`} aria-label={kpi.name}>
      <h3>{kpi.name}</h3>
      <div className="kpi-value">{total ? total.text : kpi.value_text}</div>
      <div className="tile-foot">
        {total ? (
          <span className="chip none">{total.label}</span>
        ) : prev.valid && prev.change_text ? (
          <span className={`chip ${prev.direction}`} title={`Against the previous ${months} months`}>{prev.change_text}</span>
        ) : (
          <span className="chip none" title={prev.reason ?? undefined}>Comparison unavailable</span>
        )}
        <Sparkline values={series} />
      </div>
      {onSelect && <button type="button" className="tile-hit" aria-pressed={selected} aria-label={`Show ${kpi.name} on the chart`} onClick={onSelect} />}
      {onDetails && <button type="button" className="tile-more" aria-label={`Open ${kpi.name} in full`} onClick={onDetails}><Maximize2 size={14} aria-hidden="true" /></button>}
    </article>
  );
}

export function KpiCards({ kpis, months, monthly, selected, onSelect, onDetails, year = null, totals = [] }: {
  kpis: KPI[]; months: number; monthly: MonthlyPoint[]; selected: string; onSelect: (key: string) => void;
  onDetails?: (key: string) => void; year?: number | null; totals?: YearTotal[];
}) {
  const rows = inYear(monthly, year);
  const chosen = year === null ? undefined : totals.find((t) => t.year === year);
  return (
    <div className="kpi-grid">
      {kpis.map((k) => {
        const key = k.key;
        return (
          <KpiCard key={key} kpi={k} months={months} selected={selected === key} onSelect={() => onSelect(key)}
            onDetails={onDetails ? () => onDetails(key) : undefined}
            total={chosen ? { label: chosen.label, text: chosen.values[key].text } : undefined}
            series={isKey(key) ? rows.filter((r) => !(RATE_LIKE.has(key) && r.sparse)).map((r) => r[key]).filter((v): v is number => v !== null) : []} />
        );
      })}
    </div>
  );
}
