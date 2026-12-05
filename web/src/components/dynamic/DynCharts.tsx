import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { DynamicResult } from "../../api/types";
import { compactMoney, monthLabel, monthShort } from "../../format";
import { Chart } from "../TrendCharts";

const C = { slate: "#6B7280", red: "#F87171", blue: "#3B82F6", cyan: "#22D3EE", amber: "#FBBF24", green: "#34D399", violet: "#A78BFA", grid: "#E5E7EB", axis: "#6B7280" };
const tip = { background: "#FFFFFF", border: "1px solid #E5E7EB" };
const margin = { top: 8, right: 12, left: 8, bottom: 8 };
type Months = DynamicResult["months"];

function Frame({ rows, picked, yLabel, yFormat, children, tooltipFormat }: {
  rows: Months; picked: string; yLabel: string; yFormat?: (v: number) => string; tooltipFormat?: (v: number) => string; children: React.ReactNode;
}) {
  return (
    <ResponsiveContainer>
      <LineChart data={rows} margin={margin}>
        <CartesianGrid vertical={false} stroke={C.grid} />
        <XAxis dataKey="month" tickFormatter={monthShort} stroke={C.axis} minTickGap={24} />
        <YAxis stroke={C.axis} width={64} tickFormatter={yFormat} label={{ value: yLabel, angle: -90, position: "insideLeft", fill: C.axis, fontSize: 11, dx: -2 }} domain={["auto", "auto"]} />
        <Tooltip labelFormatter={monthLabel} formatter={(v: number, name: string) => [tooltipFormat ? tooltipFormat(v) : v, name]} contentStyle={tip} />
        <Legend />
        <ReferenceLine x={picked} stroke={C.amber} strokeDasharray="3 3" />
        {children}
      </LineChart>
    </ResponsiveContainer>
  );
}

export function OrdersChart({ rows, picked }: { rows: Months; picked: string }) {
  return (
    <Chart title="Orders: goal, doing nothing, and with the controllers" caption="1.00 is orders as planned. Dashed: goal. Red: doing nothing. Blue: with controllers.">
      <Frame rows={rows} picked={picked} yLabel="Orders vs plan" tooltipFormat={(v) => v.toFixed(3)}>
        <Line dataKey="target" name="Goal" stroke={C.slate} strokeDasharray="6 4" dot={false} strokeWidth={1.8} isAnimationActive={false} />
        <Line dataKey="uncontrolled_index" name="Doing nothing" stroke={C.red} strokeDasharray="2 3" dot={false} strokeWidth={1.8} isAnimationActive={false} />
        <Line dataKey="orders_index" name="With controllers" stroke={C.blue} dot={false} strokeWidth={2.8} isAnimationActive={false} />
      </Frame>
    </Chart>
  );
}

export function LeverChart({ rows, picked, discountLimit, commissionLow, commissionHigh }: {
  rows: Months; picked: string; discountLimit: number; commissionLow: number; commissionHigh: number;
}) {
  return (
    <Chart title="What the controllers did each month" caption={`Dotted lines are your limits: discount up to ${discountLimit}%, commission ${commissionLow}% to ${commissionHigh}%.`}>
      <Frame rows={rows} picked={picked} yLabel="Percent" tooltipFormat={(v) => `${v.toFixed(1)}%`}>
        <ReferenceLine y={discountLimit} stroke={C.cyan} strokeDasharray="2 4" strokeOpacity={0.5} />
        <ReferenceLine y={commissionLow} stroke={C.amber} strokeDasharray="2 4" strokeOpacity={0.5} />
        <ReferenceLine y={commissionHigh} stroke={C.amber} strokeDasharray="2 4" strokeOpacity={0.5} />
        <Line dataKey="discount_pct" name="Discount (%)" stroke={C.cyan} dot={false} strokeWidth={2.6} isAnimationActive={false} />
        <Line dataKey="commission_pct" name="Commission (%)" stroke={C.amber} dot={false} strokeWidth={2.6} isAnimationActive={false} />
      </Frame>
    </Chart>
  );
}

export function MarginChart({ rows, picked }: { rows: Months; picked: string }) {
  return (
    <Chart title="What sellers keep, as a share of sales" caption="Dashed: the level sellers keep today. Seller costs are an estimate.">
      <Frame rows={rows} picked={picked} yLabel="% of sales" tooltipFormat={(v) => `${v.toFixed(1)}%`}>
        <Line dataKey="margin_target_pct" name="Level today" stroke={C.slate} strokeDasharray="6 4" dot={false} strokeWidth={1.8} isAnimationActive={false} />
        <Line dataKey="margin_pct" name="With controllers" stroke={C.green} dot={false} strokeWidth={2.8} isAnimationActive={false} />
      </Frame>
    </Chart>
  );
}

export function RevenueChart({ rows, picked }: { rows: Months; picked: string }) {
  return (
    <Chart title="Marketplace commission income" caption="Watched, not steered: it depends on how customers react.">
      <Frame rows={rows} picked={picked} yLabel="R$" yFormat={compactMoney} tooltipFormat={(v) => `R$ ${Math.round(v).toLocaleString("en-US")}`}>
        <Line dataKey="uncontrolled_commission_revenue" name="Doing nothing" stroke={C.red} strokeDasharray="2 3" dot={false} strokeWidth={1.8} isAnimationActive={false} />
        <Line dataKey="commission_revenue" name="With controllers" stroke={C.violet} dot={false} strokeWidth={2.8} isAnimationActive={false} />
      </Frame>
    </Chart>
  );
}
