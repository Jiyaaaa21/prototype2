import type { WhatIfResult } from "../../api/types";

// Fixed layout: where each part of the business sits on the picture.
const POS: Record<string, [number, number]> = {
  product_management: [10, 110], seller_management: [330, 10], order_sales_management: [330, 110],
  payment_revenue_management: [650, 10], customer_management: [650, 110], delivery_customer_experience: [650, 210],
};
const W = 250, H = 80;

export function Flow({ nodes, edges }: { nodes: WhatIfResult["flow_nodes"]; edges: WhatIfResult["flow_edges"] }) {
  const pos = (k: string) => POS[k];
  const moved = nodes.filter((n) => n.active).length;
  return (
    <svg className="flow" viewBox="0 0 910 300" role="img"
      aria-label={moved ? `How the change travels: it reaches ${moved} of ${nodes.length} parts of the business` : "Your change does not reach any part of the business"}>
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M 0 0 L 10 5 L 0 10 z" className="flow-arrow" />
        </marker>
      </defs>
      {edges.map((e) => {
        const [x1, y1] = pos(e.source), [x2, y2] = pos(e.target);
        return <line key={`${e.source}>${e.target}`} className={`flow-edge ${e.active ? "active" : "inactive"}`}
          x1={x1 + W} y1={y1 + H / 2} x2={x2} y2={y2 + H / 2} markerEnd="url(#arrow)" />;
      })}
      {nodes.map((n) => {
        const [x, y] = pos(n.key);
        return (
          <foreignObject key={n.key} x={x} y={y} width={W} height={H}>
            <div className={`flow-node ${n.active ? "active" : ""}`}>
              <b>{n.name}</b>
              <span>{n.note}</span>
            </div>
          </foreignObject>
        );
      })}
    </svg>
  );
}
