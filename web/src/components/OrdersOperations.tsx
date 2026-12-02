import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { OrdersOperations } from "../api/types";
import { integer, money, monthLabel, monthShort, percent } from "../format";
import { PerfKpiGrid } from "./PerfKpis";
import { Chart } from "./TrendCharts";

const C = { blue: "#3B82F6", cyan: "#22D3EE", amber: "#FBBF24", green: "#34D399", red: "#F87171", grey: "#6B7280", grid: "#1F2937", axis: "#9CA3AF" };
const tip = { background: "#111827", border: "1px solid #1F2937" };
const margin = { top: 8, right: 8, left: 8, bottom: 8 };

export function OrdersOperationsTab({ data }: { data: OrdersOperations }) {
  const { status, delivery, sellers, payments } = data;
  return (
    <div className="stack">
      <PerfKpiGrid kpis={data.kpis} label="Order and delivery indicators" />
      <div className="charts">
        <Chart title="Order outcomes by month" caption="Orders placed each month by outcome. In progress means not yet delivered, canceled or unavailable.">
          <ResponsiveContainer>
            <BarChart data={status.monthly} margin={margin}>
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
              <YAxis tickFormatter={integer} stroke={C.axis} width={60} />
              <Tooltip labelFormatter={monthLabel} formatter={(v: number, n: string) => [integer(v), n]} contentStyle={tip} />
              <Legend />
              <Bar dataKey="delivered" name="Delivered" stackId="s" fill={C.blue} />
              <Bar dataKey="in_progress" name="In progress" stackId="s" fill={C.grey} />
              <Bar dataKey="canceled" name="Canceled" stackId="s" fill={C.red} />
              <Bar dataKey="unavailable" name="Unavailable" stackId="s" fill={C.amber} />
              <Bar dataKey="other" name="Other" stackId="s" fill={C.cyan} />
            </BarChart>
          </ResponsiveContainer>
        </Chart>
        <Chart title="Late deliveries by month" caption="Share of delivered orders that arrived after the estimated date, and share that arrived more than 3 days after it.">
          <ResponsiveContainer>
            <LineChart data={delivery.monthly} margin={margin}>
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
              <YAxis tickFormatter={(v: number) => percent(v, 0)} stroke={C.axis} width={55} />
              <Tooltip labelFormatter={monthLabel} formatter={(v: number, n: string) => [percent(v), n]} contentStyle={tip} />
              <Legend />
              <Line dataKey="late_share" name="Any delay" stroke={C.amber} strokeWidth={2.5} dot />
              <Line dataKey="late_3d_share" name="More than 3 days late" stroke={C.red} strokeWidth={2.5} dot />
            </LineChart>
          </ResponsiveContainer>
        </Chart>
        <Chart title="Delivery against the estimated date" caption={`All ${integer(delivery.n)} delivered orders in the period.`}>
          <ResponsiveContainer>
            <BarChart data={delivery.buckets} margin={margin}>
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="label" stroke={C.axis} interval={0} />
              <YAxis tickFormatter={integer} stroke={C.axis} width={60} />
              <Tooltip formatter={(v: number) => [integer(v), "Orders"]} contentStyle={tip} />
              <Bar dataKey="orders" name="Orders" fill={C.blue} />
            </BarChart>
          </ResponsiveContainer>
        </Chart>
        <Chart title="Sellers by late-delivery rate" caption={sellers.summary}>
          <ResponsiveContainer>
            <BarChart data={sellers.bins} margin={margin}>
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="label" stroke={C.axis} interval={0} />
              <YAxis allowDecimals={false} stroke={C.axis} width={50} />
              <Tooltip formatter={(v: number) => [integer(v), "Sellers"]} contentStyle={tip} />
              <Bar dataKey="sellers" name="Sellers" fill={C.amber} />
            </BarChart>
          </ResponsiveContainer>
        </Chart>
      </div>

      <section className="card" aria-labelledby="pay-title">
        <h3 id="pay-title">Payment methods</h3>
        <p className="row">{payments.summary}</p>
        <table className="data-table">
          <caption className="sr-only">Payment methods by value</caption>
          <thead><tr><th scope="col">Method</th><th scope="col">Value</th><th scope="col">Share of value</th><th scope="col">Payments</th></tr></thead>
          <tbody>
            {payments.methods.map((m) => (
              <tr key={m.type}>
                <th scope="row">{m.type.replace(/_/g, " ")}</th>
                <td>{money(m.value)}</td><td>{m.share === null ? "n/a" : percent(m.share)}</td><td>{integer(m.payments)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="caption">{payments.limitation}</p>
      </section>
    </div>
  );
}
