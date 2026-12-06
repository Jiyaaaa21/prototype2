import { useLinkedChart } from "./Explore";
import { useState } from "react";
import { Bar, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis, BarChart } from "recharts";
import type { SalesCustomers } from "../api/types";
import { compactMoney, integer, money, monthLabel, monthShort, percent, shortId } from "../format";
import { Drawer } from "./Drawer";
import { PageInsights } from "./PageInsights";
import { BarList, Panel, Stat, StatDrawer, YearSwitch, inYearOf, yearsOf } from "./Product";

const C = { blue: "#5b8cff", cyan: "#5ad1e6", amber: "#f2c14e", green: "#4fd1a1", grid: "#E5E7EB", axis: "#6B7280" };
const tip = { background: "#FFFFFF", border: "1px solid #E5E7EB", borderRadius: 8 };
const margin = { top: 8, right: 8, left: 8, bottom: 8 };

const cap = (t: string) => { const s = t.replace(/_/g, " "); return s.charAt(0).toUpperCase() + s.slice(1); };

export function SalesCustomersTab({ data, details = false }: { data: SalesCustomers; details?: boolean }) {
  const link = useLinkedChart();
  const { category, sellers } = data;
  const [year, setYear] = useState<number | null>(null);
  const [kpi, setKpi] = useState<string | null>(null);
  const [pick, setPick] = useState<{ kind: "category" | "seller"; id: string } | null>(null);
  const monthly = inYearOf(data.monthly, year).map((r) => (r.sparse ? { ...r, aov: null } : r));   // an average from a handful of orders is left off the line
  const k = data.kpis.find((x) => x.key === kpi);
  const cat = pick?.kind === "category" ? category.top.find((c) => c.category === pick.id) : undefined;
  const sel = pick?.kind === "seller" ? sellers.top.find((s) => s.seller_id === pick.id) : undefined;
  return (
    <div className="stack">
      {!details && (
        <>
          <div className="kpi-grid" role="group" aria-label="Sales and customer indicators">
            {data.kpis.map((x) => <Stat key={x.key} name={x.name} value={x.value_text} onOpen={() => setKpi(x.key)} />)}
          </div>
          <PageInsights keys={["gmv", "orders", "aov"]} />
        </>
      )}
      <YearSwitch years={yearsOf(data.monthly)} value={year} onChange={setYear} />
      <div className="grid2">
        <Panel title="Sales and average order value" caption="" height={290}>
          <ResponsiveContainer>
            <ComposedChart data={monthly} margin={margin} {...link.chart}>
              {link.marks("g")}
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
              <YAxis yAxisId="g" tickFormatter={compactMoney} stroke={C.axis} width={70} />
              <YAxis yAxisId="a" orientation="right" tickFormatter={(v: number) => `R$ ${v.toFixed(0)}`} stroke={C.axis} width={60} />
              <Tooltip labelFormatter={monthLabel} formatter={(v: number, n: string) => [n === "Sales (GMV)" ? money(v) : `R$ ${v.toFixed(2)}`, n]} contentStyle={tip} cursor={{ fill: "rgba(15,23,42,.06)" }} />
              <Legend />
              <Bar yAxisId="g" dataKey="gmv" name="Sales (GMV)" fill={C.blue} radius={[3, 3, 0, 0]} />
              <Line yAxisId="a" dataKey="aov" name="Average order value" stroke={C.amber} strokeWidth={2.4} dot={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </Panel>
        <Panel title="First-time and repeat customers' orders" height={290}>
          <ResponsiveContainer>
            <BarChart data={monthly} margin={margin} {...link.chart}>
              {link.marks()}
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} />
              <YAxis tickFormatter={integer} stroke={C.axis} width={60} />
              <Tooltip labelFormatter={monthLabel} formatter={(v: number, n: string) => [integer(v), n]} contentStyle={tip} cursor={{ fill: "rgba(15,23,42,.06)" }} />
              <Legend />
              <Bar dataKey="first_time_orders" name="First-time" stackId="o" fill={C.cyan} />
              <Bar dataKey="repeat_orders" name="Repeat" stackId="o" fill={C.green} />
            </BarChart>
          </ResponsiveContainer>
        </Panel>
      </div>
      <div className="grid2">
        <section className="card" aria-labelledby="cat-title">
          <h3 id="cat-title">Sales by product category</h3>
          <p className="caption">{category.summary}</p>
          <BarList label="Largest categories by sales" tone="blue" onOpen={(id) => setPick({ kind: "category", id })}
            rows={category.top.map((c) => ({ id: c.category, label: cap(c.category), value: c.share, text: percent(c.share) }))} />
        </section>
        <section className="card" aria-labelledby="seller-title">
          <h3 id="seller-title">Sales by seller</h3>
          <p className="caption">{sellers.summary}</p>
          <BarList label="Largest sellers by sales" tone="blue" onOpen={(id) => setPick({ kind: "seller", id })}
            rows={sellers.top.map((s) => ({ id: s.seller_id, label: shortId(s.seller_id), value: s.share, text: percent(s.share) }))} />
        </section>
      </div>
      {k && <StatDrawer name={k.name} value={k.value_text} plain={k.plain} definition={k.definition} limitation={k.limitation} availability={k.availability} evidence={k.evidence} sample={k.sample_size} onClose={() => setKpi(null)} />}
      {cat && (
        <Drawer title={cap(cat.category)} onClose={() => setPick(null)}>
          <Facts rows={[["Sales", money(cat.gmv)], ["Share of all sales", percent(cat.share)], ["Orders", integer(cat.orders)]]} />
          <div className="dpart"><h3>Keep in mind</h3><p>{category.limitation}</p></div>
        </Drawer>
      )}
      {sel && (
        <Drawer title={`Seller ${shortId(sel.seller_id)}`} onClose={() => setPick(null)}>
          <Facts rows={[["Sales", money(sel.gmv)], ["Share of all sales", percent(sel.share)], ["Orders", integer(sel.orders)]]} />
          <div className="dpart"><h3>Keep in mind</h3><p>{sellers.limitation}</p></div>
        </Drawer>
      )}
    </div>
  );
}

export function Facts({ rows }: { rows: [string, string][] }) {
  return <dl className="facts">{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
}
