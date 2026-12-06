import { Area, Bar, BarChart, CartesianGrid, Cell, ComposedChart, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { WhatIfResult } from "../../api/types";
import { compactMoney, monthLabel, monthShort, money } from "../../format";
import { Chart } from "../TrendCharts";

const C = { slate: "#6B7280", blue: "#3B82F6", cyan: "#22D3EE", amber: "#FBBF24", green: "#4fd1a1", red: "#f28b8b", grid: "#E5E7EB", axis: "#6B7280" };
const tip = { background: "#FFFFFF", border: "1px solid #E5E7EB" };
const margin = { top: 8, right: 8, left: 8, bottom: 8 };

export function TodayVsChange({ rows }: { rows: WhatIfResult["compare"] }) {
  const data = rows.filter((r) => !r.is_count).map((r) => ({ label: r.label, today: r.baseline, change: r.scenario }));
  return (
    <Chart title="Today and with your change" caption="">
      <ResponsiveContainer>
        <BarChart data={data} margin={margin} layout="vertical">
          <CartesianGrid horizontal={false} stroke={C.grid} />
          <XAxis type="number" tickFormatter={compactMoney} stroke={C.axis} />
          <YAxis type="category" dataKey="label" stroke={C.axis} interval={0} tick={{ fontSize: 11 }} width={150} />
          <Tooltip formatter={(v: number, n: string) => [money(v), n]} contentStyle={tip} />
          <Legend />
          <Bar dataKey="today" name="Today" fill={C.slate} />
          <Bar dataKey="change" name="With your change" fill={C.blue} />
        </BarChart>
      </ResponsiveContainer>
    </Chart>
  );
}

export function SellerChart({ rows }: { rows: WhatIfResult["sellers"] }) {
  return (
    <Chart title="What the largest sellers would receive" caption="">
      <ResponsiveContainer>
        <BarChart data={rows} margin={margin}>
          <CartesianGrid vertical={false} stroke={C.grid} />
          <XAxis dataKey="label" stroke={C.axis} />
          <YAxis tickFormatter={compactMoney} stroke={C.axis} width={70} />
          <Tooltip formatter={(v: number, n: string) => [money(v), n]} contentStyle={tip} />
          <Legend />
          <Bar dataKey="base_payout" name="Today" fill={C.slate} />
          <Bar dataKey="scen_payout" name="With your change" fill={C.cyan} />
        </BarChart>
      </ResponsiveContainer>
    </Chart>
  );
}

export function MonthChart({ rows }: { rows: WhatIfResult["months"] }) {
  // months with almost no orders (the start-up months and the cut-off month) would read as collapses: leave them out
  const typical = [...rows].map((r) => r.baseline).sort((x, y) => x - y)[Math.floor(rows.length / 2)] ?? 0;
  const data = rows.filter((r) => r.baseline >= typical * 0.1)
    .map((r) => ({ ...r, gap: [Math.min(r.baseline, r.scenario), Math.max(r.baseline, r.scenario)] }));        // the band between the two lines
  return (
    <Chart title="Month by month" caption="">
      <ResponsiveContainer>
        <ComposedChart data={data} margin={margin}>
          <CartesianGrid vertical={false} stroke={C.grid} />
          <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
          <YAxis tickFormatter={compactMoney} stroke={C.axis} width={70} />
          <Tooltip labelFormatter={monthLabel} formatter={(v: number | number[], n: string) => (Array.isArray(v) ? null : [money(v), n]) as never} contentStyle={tip} />
          <Legend />
          <Area dataKey="gap" name="Effect of your change" stroke="none" fill={C.blue} fillOpacity={0.22} legendType="none" isAnimationActive={false} tooltipType="none" />
          <Line dataKey="baseline" name="Today" stroke={C.slate} strokeWidth={2.5} dot />
          <Line dataKey="scenario" name="With your change" stroke={C.blue} strokeWidth={2.5} dot />
        </ComposedChart>
      </ResponsiveContainer>
    </Chart>
  );
}

export function SensitivityChart({ s, references }: { s: NonNullable<NonNullable<WhatIfResult["break_even"]>["sensitivity"]>; references: { name: string; value: number }[] }) {
  const data = s.grid.map((g, i) => ({ reaction: g, ...Object.fromEntries(s.series.map((x) => [x.name, x.values[i]])) }));
  const colours = [C.blue, C.amber, C.cyan];
  return (
    <Chart title="How the result depends on the customer reaction"
      caption="Left is no reaction; further right customers cut back more. Where a line crosses zero, the result is back to today's level. Dotted lines mark the published averages.">
      <ResponsiveContainer>
        <LineChart data={data} margin={margin}>
          <CartesianGrid vertical={false} stroke={C.grid} />
          <XAxis dataKey="reaction" type="number" reversed domain={[-4, 0]} ticks={[0, -1, -2, -3, -4]} stroke={C.axis} />
          <YAxis tickFormatter={(v: number) => `${v}%`} stroke={C.axis} width={55} />
          <Tooltip labelFormatter={(v) => `Reaction ${v}`} formatter={(v: number, n: string) => [`${v >= 0 ? "+" : ""}${v.toFixed(1)}%`, n]} contentStyle={tip} />
          <Legend />
          <ReferenceLine y={0} stroke={C.axis} strokeDasharray="2 2" />
          {references.map((r) => <ReferenceLine key={r.name} x={r.value} stroke={C.slate} strokeDasharray="3 3" />)}
          {s.assumed !== null && <ReferenceLine x={s.assumed} stroke={C.amber} strokeDasharray="5 3" label={{ value: "yours", fill: C.amber, fontSize: 11 }} />}
          {s.series.map((x, i) => <Line key={x.name} dataKey={x.name} stroke={colours[i % colours.length]} strokeWidth={2.2} dot={false} />)}
        </LineChart>
      </ResponsiveContainer>
    </Chart>
  );
}

/** How much each result moves, in percent: green for a rise, red for a fall. Rows with no percentage (profit can start at zero) are left out. */
export function ChangeBars({ rows }: { rows: WhatIfResult["compare"] }) {
  const data = rows.filter((r) => r.change_pct !== null).map((r) => ({ label: r.label, pct: r.change_pct as number }));
  if (!data.length) return null;
  return (
    <Chart title="Change against today" caption="">
      <ResponsiveContainer>
        <BarChart data={data} margin={margin} layout="vertical">
          <CartesianGrid horizontal={false} stroke={C.grid} />
          <XAxis type="number" tickFormatter={(v: number) => `${v}%`} stroke={C.axis} />
          <YAxis type="category" dataKey="label" stroke={C.axis} interval={0} tick={{ fontSize: 11 }} width={150} />
          <ReferenceLine x={0} stroke={C.axis} />
          <Tooltip formatter={(v: number) => [`${v >= 0 ? "+" : ""}${v.toFixed(1)}%`, "Change"]} contentStyle={tip} cursor={{ fill: "rgba(15,23,42,.06)" }} />
          <Bar dataKey="pct" name="Change">{data.map((d) => <Cell key={d.label} fill={d.pct >= 0 ? C.green : C.red} />)}</Bar>
        </BarChart>
      </ResponsiveContainer>
    </Chart>
  );
}

/** The result at three customer reactions side by side: none, and the two published averages. All numbers come from the API. */
export function ReactionChart({ rows }: { rows: NonNullable<WhatIfResult["break_even"]>["rows"] }) {
  const refs = rows[0].changes.map((c) => c.reference);
  const data = rows.map((r) => ({ metric: r.metric, "Customers do not react": r.no_reaction_pct, ...Object.fromEntries(r.changes.map((c) => [c.reference, c.change_pct])) }));
  const colours = [C.slate, C.blue, C.cyan];
  return (
    <Chart title="The result at three customer reactions" caption="Percentage change against today. A shorter or negative bar means customers cutting back cancels the gain.">
      <ResponsiveContainer>
        <BarChart data={data} margin={margin}>
          <CartesianGrid vertical={false} stroke={C.grid} />
          <XAxis dataKey="metric" stroke={C.axis} interval={0} tick={{ fontSize: 11 }} />
          <YAxis tickFormatter={(v: number) => `${v}%`} stroke={C.axis} width={55} />
          <ReferenceLine y={0} stroke={C.axis} />
          <Tooltip formatter={(v: number, n: string) => [`${v >= 0 ? "+" : ""}${v.toFixed(1)}%`, n]} contentStyle={tip} cursor={{ fill: "rgba(15,23,42,.06)" }} />
          <Legend />
          {["Customers do not react", ...refs].map((k, i) => <Bar key={k} dataKey={k} fill={colours[i % colours.length]} />)}
        </BarChart>
      </ResponsiveContainer>
    </Chart>
  );
}
