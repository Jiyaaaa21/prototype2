import { Bar, CartesianGrid, ComposedChart, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { compactMoney, integer, monthLabel, monthShort } from "../format";
import type { MonthlyPoint } from "../api/types";

const C = { blue: "#3B82F6", cyan: "#22D3EE", amber: "#FBBF24", grid: "#1F2937", axis: "#9CA3AF" };
const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

export function Chart({ title, caption, children }: { title: string; caption: string; children: React.ReactNode }) {
  return (
    <figure className="card chart" role="group" aria-label={title}>
      <h3>{title}</h3>
      <div style={{ width: "100%", height: 300 }}>{children}</div>
      <figcaption>{caption}</figcaption>
    </figure>
  );
}

export function TrendCharts({ monthly }: { monthly: MonthlyPoint[] }) {
  const rows = monthly.filter((m) => m.in_window);
  const first = monthLabel(rows[0].month);
  const last = monthLabel(rows[rows.length - 1].month);
  const period = `Reliable period only: ${first} to ${last}.`;
  const common = { stroke: C.grid };
  return (
    <section className="section" aria-labelledby="trends-title">
      <h2 id="trends-title">Performance trends</h2>
      <div className="charts">
        <Chart title="Monthly sales (GMV) and orders" caption={`${period} Bars: sales value (left axis). Line: orders (right axis).`}>
          <ResponsiveContainer>
            <ComposedChart data={rows} margin={{ top: 8, right: 8, left: 8, bottom: 8 }}>
              <CartesianGrid vertical={false} {...common} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
              <YAxis yAxisId="g" tickFormatter={compactMoney} stroke={C.axis} width={70} />
              <YAxis yAxisId="o" orientation="right" tickFormatter={integer} stroke={C.axis} width={60} />
              <Tooltip labelFormatter={monthLabel} formatter={(v: number, n: string) => [n === "Orders" ? integer(v) : `R$ ${integer(v)}`, n]} contentStyle={{ background: "#111827", border: "1px solid #1F2937" }} />
              <Legend />
              <Bar yAxisId="g" dataKey="gmv" name="Sales (GMV)" fill={C.blue} />
              <Line yAxisId="o" dataKey="orders" name="Orders" stroke={C.cyan} strokeWidth={2.5} dot />
            </ComposedChart>
          </ResponsiveContainer>
        </Chart>
        <Chart title="On-time delivery by month" caption={`${period} Share of delivered orders that arrived on or before the estimated date.`}>
          <ResponsiveContainer>
            <LineChart data={rows} margin={{ top: 8, right: 8, left: 8, bottom: 8 }}>
              <CartesianGrid vertical={false} {...common} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
              <YAxis tickFormatter={(v: number) => `${Math.round(v * 100)}%`} domain={["auto", 1]} stroke={C.axis} width={55} />
              <Tooltip labelFormatter={monthLabel} formatter={(v: number) => [pct(v), "On time"]} contentStyle={{ background: "#111827", border: "1px solid #1F2937" }} />
              <Line dataKey="on_time_rate" name="On time" stroke={C.blue} strokeWidth={2.5} dot />
            </LineChart>
          </ResponsiveContainer>
        </Chart>
        <Chart title="Customer satisfaction by month" caption={`${period} Average review score out of 5; the vertical axis starts at 3.5.`}>
          <ResponsiveContainer>
            <LineChart data={rows} margin={{ top: 8, right: 8, left: 8, bottom: 8 }}>
              <CartesianGrid vertical={false} {...common} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
              <YAxis domain={[3.5, 5]} tickFormatter={(v: number) => v.toFixed(1)} stroke={C.axis} width={45} />
              <Tooltip labelFormatter={monthLabel} formatter={(v: number) => [`${v.toFixed(2)} out of 5`, "Satisfaction"]} contentStyle={{ background: "#111827", border: "1px solid #1F2937" }} />
              <Line dataKey="satisfaction" name="Satisfaction" stroke={C.amber} strokeWidth={2.5} dot />
            </LineChart>
          </ResponsiveContainer>
        </Chart>
      </div>
    </section>
  );
}
