import { Area, ComposedChart, CartesianGrid, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Predictive } from "../api/types";
import { integer, monthLabel, monthShort } from "../format";
import { Panel } from "./Product";

type Row = Predictive["orders"]["rows"][number];
const C = { cyan: "#5ad1e6", amber: "#f2c14e", band: "#f2c14e", grid: "#E5E7EB", axis: "#6B7280" };

/** Draws the rows the API gives. The range is passed through as the [low, high] pair the chart needs; nothing is computed. */
export function OutlookChart({ rows }: { rows: Row[] }) {
  const data = rows.map((r) => ({ ...r, range: r.low !== null && r.high !== null ? [r.low, r.high] : null }));
  return (
    <Panel title="Orders: what happened and what was forecast" height={320}>
      <ResponsiveContainer>
        <ComposedChart data={data} margin={{ top: 8, right: 8, left: 8, bottom: 8 }}>
          <CartesianGrid vertical={false} stroke={C.grid} />
          <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
          <YAxis tickFormatter={integer} stroke={C.axis} width={60} />
          <Tooltip labelFormatter={monthLabel} formatter={(v: number | number[], n: string) => [Array.isArray(v) ? `${integer(v[0])} to ${integer(v[1])}` : integer(v), n]} contentStyle={{ background: "#FFFFFF", border: "1px solid #E5E7EB", borderRadius: 8 }} />
          <Legend />
          <Area dataKey="range" name="Likely range" stroke="none" fill={C.band} fillOpacity={0.18} connectNulls isAnimationActive={false} />
          <Line dataKey="actual" name="Orders" stroke={C.cyan} strokeWidth={2.4} dot={false} isAnimationActive={false} />
          <Line dataKey="forecast" name="Forecast" stroke={C.amber} strokeWidth={2.4} strokeDasharray="6 4" dot={{ r: 3 }} connectNulls isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </Panel>
  );
}
