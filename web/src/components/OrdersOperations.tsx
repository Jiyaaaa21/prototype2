import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { OrdersOperations } from "../api/types";
import { integer, money, monthLabel, monthShort, percent } from "../format";
import { Drawer } from "./Drawer";
import { PageInsights } from "./PageInsights";
import { Donut, Panel, Stat, StatDrawer, YearSwitch, inYearOf, yearsOf } from "./Product";
import { Facts } from "./SalesCustomers";

const C = { blue: "#5b8cff", cyan: "#5ad1e6", amber: "#f2c14e", green: "#4fd1a1", red: "#f28b8b", grey: "#6B7280", violet: "#a78bfa", grid: "#E5E7EB", axis: "#6B7280" };
const tip = { background: "#FFFFFF", border: "1px solid #E5E7EB", borderRadius: 8 };
const margin = { top: 8, right: 8, left: 8, bottom: 8 };
const STATUS: [string, string, string][] = [["delivered", "Delivered", C.green], ["in_progress", "In progress", C.grey], ["canceled", "Canceled", C.red], ["unavailable", "Unavailable", C.amber], ["other", "Other", C.cyan]];
const PAY = [C.blue, C.green, C.amber, C.violet, C.grey];

export function OrdersOperationsTab({ data }: { data: OrdersOperations }) {
  const { status, delivery, sellers, payments } = data;
  const [year, setYear] = useState<number | null>(null);
  const [kpi, setKpi] = useState<string | null>(null);
  const [pay, setPay] = useState<string | null>(null);
  const k = data.kpis.find((x) => x.key === kpi);
  const method = payments.methods.find((m) => m.type === pay);
  const label = (t: string) => t.replace(/_/g, " ");
  return (
    <div className="stack">
      <div className="kpi-grid" role="group" aria-label="Order and delivery indicators">
        {data.kpis.map((x) => <Stat key={x.key} name={x.name} value={x.value_text} onOpen={() => setKpi(x.key)} />)}
      </div>
      <PageInsights keys={["cancellation_rate", "on_time_rate", "satisfaction"]} />
      <YearSwitch years={yearsOf(status.monthly)} value={year} onChange={setYear} />
      <div className="grid2">
        <Panel title="Order outcomes by month" height={290}>
          <ResponsiveContainer>
            <BarChart data={inYearOf(status.monthly, year)} margin={margin}>
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
              <YAxis tickFormatter={integer} stroke={C.axis} width={60} />
              <Tooltip labelFormatter={monthLabel} formatter={(v: number, n: string) => [integer(v), n]} contentStyle={tip} cursor={{ fill: "rgba(15,23,42,.06)" }} />
              <Legend />
              {STATUS.map(([key, name, color]) => <Bar key={key} dataKey={key} name={name} stackId="s" fill={color} />)}
            </BarChart>
          </ResponsiveContainer>
        </Panel>
        <Panel title="Late deliveries by month" caption="Months with very few deliveries are left off these lines; a rate from a handful of orders is too uncertain to compare." height={290}>
          <ResponsiveContainer>
            <LineChart data={inYearOf(delivery.monthly, year).map((r) => (r.sparse ? { ...r, late_share: null, late_3d_share: null } : r))} margin={margin}>
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
              <YAxis tickFormatter={(v: number) => percent(v, 0)} stroke={C.axis} width={55} />
              <Tooltip labelFormatter={monthLabel} formatter={(v: number, n: string) => [percent(v), n]} contentStyle={tip} />
              <Legend />
              <Line dataKey="late_share" name="Any delay" stroke={C.amber} strokeWidth={2.4} dot={false} />
              <Line dataKey="late_3d_share" name="More than 3 days late" stroke={C.red} strokeWidth={2.4} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </Panel>
      </div>
      <div className="grid3">
        <Panel title="Delivery against the estimated date" caption={`${integer(delivery.n)} delivered orders`} height={240}>
          <ResponsiveContainer>
            <BarChart data={delivery.buckets} margin={margin}>
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="label" stroke={C.axis} interval={0} tick={{ fontSize: 11 }} />
              <YAxis tickFormatter={integer} stroke={C.axis} width={55} />
              <Tooltip formatter={(v: number) => [integer(v), "Orders"]} contentStyle={tip} cursor={{ fill: "rgba(15,23,42,.06)" }} />
              <Bar dataKey="orders" name="Orders" fill={C.blue} radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Panel>
        <Panel title="Sellers by late-delivery rate" caption={sellers.summary} height={240}>
          <ResponsiveContainer>
            <BarChart data={sellers.bins} margin={margin}>
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="label" stroke={C.axis} interval={0} tick={{ fontSize: 11 }} />
              <YAxis allowDecimals={false} stroke={C.axis} width={45} />
              <Tooltip formatter={(v: number) => [integer(v), "Sellers"]} contentStyle={tip} cursor={{ fill: "rgba(15,23,42,.06)" }} />
              <Bar dataKey="sellers" name="Sellers" fill={C.amber} radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Panel>
        <section className="card" aria-labelledby="pay-title">
          <h3 id="pay-title">Payment methods</h3>
          <p className="caption">{payments.summary}</p>
          <Donut label="Payment methods by value" onOpen={setPay}
            slices={payments.methods.map((m, i) => ({ id: m.type, label: label(m.type), value: m.value, text: m.share === null ? "n/a" : percent(m.share), color: PAY[i % PAY.length] }))} />
        </section>
      </div>
      {k && <StatDrawer name={k.name} value={k.value_text} plain={k.plain} definition={k.definition} limitation={k.limitation} availability={k.availability} evidence={k.evidence} sample={k.sample_size} onClose={() => setKpi(null)} />}
      {method && (
        <Drawer title={label(method.type)} onClose={() => setPay(null)}>
          <Facts rows={[["Payment value", money(method.value)], ["Share of value", method.share === null ? "n/a" : percent(method.share)], ["Payments", integer(method.payments)]]} />
          <div className="dpart"><h3>Keep in mind</h3><p>{payments.limitation}</p></div>
        </Drawer>
      )}
    </div>
  );
}
