import { Bar, BarChart, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { SalesCustomers } from "../api/types";
import { compactMoney, integer, money, monthLabel, monthShort, percent, shortId } from "../format";
import { PerfKpiGrid } from "./PerfKpis";
import { Chart } from "./TrendCharts";

const C = { blue: "#3B82F6", cyan: "#22D3EE", amber: "#FBBF24", green: "#34D399", grid: "#1F2937", axis: "#9CA3AF" };
const tip = { background: "#111827", border: "1px solid #1F2937" };
const margin = { top: 8, right: 8, left: 8, bottom: 8 };

export function SalesCustomersTab({ data }: { data: SalesCustomers }) {
  const { monthly, category, sellers } = data;
  return (
    <div className="stack">
      <PerfKpiGrid kpis={data.kpis} label="Sales and customer indicators" />
      <div className="charts">
        <Chart title="Sales and average order value" caption="Bars: sales value of orders placed (left axis). Line: average order value (right axis).">
          <ResponsiveContainer>
            <ComposedChart data={monthly} margin={margin}>
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
              <YAxis yAxisId="g" tickFormatter={compactMoney} stroke={C.axis} width={70} />
              <YAxis yAxisId="a" orientation="right" tickFormatter={(v: number) => `R$ ${v.toFixed(0)}`} stroke={C.axis} width={60} />
              <Tooltip labelFormatter={monthLabel} formatter={(v: number, n: string) => [n === "Sales (GMV)" ? money(v) : `R$ ${v.toFixed(2)}`, n]} contentStyle={tip} />
              <Legend />
              <Bar yAxisId="g" dataKey="gmv" name="Sales (GMV)" fill={C.blue} />
              <Line yAxisId="a" dataKey="aov" name="Average order value" stroke={C.amber} strokeWidth={2.5} dot />
            </ComposedChart>
          </ResponsiveContainer>
        </Chart>
        <Chart title="First-time and repeat customers' orders" caption="Orders each month from customers who had not bought before (first-time) and from customers who had (repeat).">
          <ResponsiveContainer>
            <BarChart data={monthly} margin={margin}>
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
              <YAxis tickFormatter={integer} stroke={C.axis} width={60} />
              <Tooltip labelFormatter={monthLabel} formatter={(v: number, n: string) => [integer(v), n]} contentStyle={tip} />
              <Legend />
              <Bar dataKey="first_time_orders" name="First-time" stackId="o" fill={C.cyan} />
              <Bar dataKey="repeat_orders" name="Repeat" stackId="o" fill={C.green} />
            </BarChart>
          </ResponsiveContainer>
        </Chart>
      </div>

      <section className="card" aria-labelledby="cat-title">
        <h3 id="cat-title">Sales by product category</h3>
        <p className="row">{category.summary}</p>
        <div style={{ width: "100%", height: 340 }}>
          <ResponsiveContainer>
            <BarChart data={category.top} layout="vertical" margin={{ top: 4, right: 16, left: 8, bottom: 4 }}>
              <CartesianGrid horizontal={false} stroke={C.grid} />
              <XAxis type="number" tickFormatter={(v: number) => percent(v, 0)} stroke={C.axis} />
              <YAxis type="category" dataKey="category" width={150} stroke={C.axis} />
              <Tooltip formatter={(v: number) => [percent(v), "Share of sales"]} contentStyle={tip} />
              <Bar dataKey="share" name="Share of sales" fill={C.blue} />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <p className="caption">{category.limitation}</p>
      </section>

      <section className="card" aria-labelledby="seller-title">
        <h3 id="seller-title">Sales by seller</h3>
        <p className="row">{sellers.summary}</p>
        <table className="data-table">
          <caption className="sr-only">Largest sellers by sales</caption>
          <thead><tr><th scope="col">Seller</th><th scope="col">Sales</th><th scope="col">Share of sales</th><th scope="col">Orders</th></tr></thead>
          <tbody>
            {sellers.top.map((s) => (
              <tr key={s.seller_id}>
                <th scope="row" title={s.seller_id}>{shortId(s.seller_id)}</th>
                <td>{money(s.gmv)}</td><td>{percent(s.share)}</td><td>{integer(s.orders)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="caption">{sellers.limitation}</p>
      </section>
    </div>
  );
}
