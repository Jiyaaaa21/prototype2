import type { ComponentMapData } from "../api/types";

// Where each part of the business sits on the picture: Order & Sales in the middle, the other five around it.
const W = 900, H = 540, NW = 190, NH = 64;
const POS: Record<string, [number, number]> = {
  order_sales: [450, 270], seller: [450, 66], payment_revenue: [764, 211],
  delivery_experience: [644, 424], customer: [256, 424], product: [136, 211],
};
const SAMPLE: Record<string, string> = { identity: "identity", association: "association", untestable: "weak", assumption: "weak", association_ns: "weak" };

/** The point where a line from a box's centre towards (dx, dy) leaves the box. */
function edgePoint([cx, cy]: [number, number], dx: number, dy: number): [number, number] {
  const t = Math.min(dx === 0 ? Infinity : NW / 2 / Math.abs(dx), dy === 0 ? Infinity : NH / 2 / Math.abs(dy));
  return [cx + dx * t, cy + dy * t];
}

export function ComponentMap({ map, onOpen }: { map: ComponentMapData; onOpen?: (key: string) => void }) {
  const names = Object.fromEntries(map.nodes.map((n) => [n.key, n.name]));
  const pairs = new Set(map.edges.map((e) => `${e.source}>${e.target}`));
  const shown = map.nodes.filter((n) => POS[n.key]);
  const attention = map.nodes.filter((n) => n.attention).length;
  return (
    <section className="section" aria-labelledby="map-title">
      <h2 id="map-title">How the six parts connect</h2>
      <div className="card">
        <div className="cmap-scroll">
        <svg className="cmap" viewBox={`0 0 ${W} ${H}`} role="img"
          aria-label={`Map of the six parts of the business: ${map.edges.length} measured connections between parts, and ${attention} ${attention === 1 ? "part has" : "parts have"} an issue that needs attention`}>
          <defs>
            {["identity", "association", "weak"].map((k) => (
              <marker key={k} id={`cmap-arrow-${k}`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto">
                <path d="M 0 0 L 10 5 L 0 10 z" className={`cmap-arrow ${k}`} />
              </marker>
            ))}
          </defs>
          {map.edges.map((e) => {
            const a = POS[e.source], b = POS[e.target];
            if (!a || !b) return null;
            const dx = b[0] - a[0], dy = b[1] - a[1], len = Math.hypot(dx, dy);
            const off = pairs.has(`${e.target}>${e.source}`) ? 9 : 0;           // keep a two-way pair apart
            const px = (-dy / len) * off, py = (dx / len) * off;
            const [x1, y1] = edgePoint(a, dx, dy), [x2, y2] = edgePoint(b, -dx, -dy);
            const style = SAMPLE[e.kind];
            return (
              <line key={`${e.source}>${e.target}`} className={`cmap-edge ${style}`} x1={x1 + px} y1={y1 + py} x2={x2 + px} y2={y2 + py}
                markerEnd={`url(#cmap-arrow-${style})`} data-kind={e.kind}>
                <title>{`${names[e.source]} influences ${names[e.target]}: ${e.kind_label}${e.count > 1 ? ` (${e.count} links)` : ""}`}</title>
              </line>
            );
          })}
          {shown.map((n) => {
            const [cx, cy] = POS[n.key];
            return (
              <foreignObject key={n.key} x={cx - NW / 2} y={cy - NH / 2} width={NW} height={NH}>
                {onOpen ? (
                  <button type="button" className={`cmap-node ${n.attention ? "attention" : ""}`} aria-label={`Open ${n.name}`} onClick={() => onOpen(n.key)}>
                    <b>{n.name}</b>
                    <span>{n.note}</span>
                  </button>
                ) : (
                  <div className={`cmap-node ${n.attention ? "attention" : ""}`}>
                    <b>{n.name}</b>
                    <span>{n.note}</span>
                  </div>
                )}
              </foreignObject>
            );
          })}
        </svg>
        </div>
        <ul className="sr-only" aria-label="Connections between the parts">
          {map.edges.map((e) => <li key={`${e.source}>${e.target}`}>{names[e.source]} influences {names[e.target]}: {e.kind_label}, {e.count} {e.count === 1 ? "link" : "links"}</li>)}
        </ul>
        <ul className="cmap-legend" aria-label="What the lines mean">
          {map.legend.map((l) => (
            <li key={l.kind}>
              <svg width="44" height="10" aria-hidden="true"><line x1="2" y1="5" x2="42" y2="5" className={`cmap-edge ${SAMPLE[l.kind]}`} /></svg>
              <span><b>{l.label}.</b> {l.meaning}</span>
            </li>
          ))}
          <li><span className="cmap-key attention" aria-hidden="true" /><span><b>Amber outline.</b> An issue that is getting worse or needs attention was found in this part.</span></li>
        </ul>
        <p className="caption">{map.caption}</p>
      </div>
    </section>
  );
}
