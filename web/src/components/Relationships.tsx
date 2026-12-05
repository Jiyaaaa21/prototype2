import { useState } from "react";
import type { Relationship } from "../api/types";
import { Drawer } from "./Drawer";
import { useExplain } from "./PageGuide";

const KIND_TAG: Record<string, string> = { identity: "obs", association: "ext", association_ns: "asm", assumption: "asm", untestable: "asm" };
const DIRECTION: Record<string, string> = { positive: "moves the same way", negative: "moves the opposite way", none: "no measured direction" };

export function Relationships({ items, note }: { items: Relationship[]; note: string }) {
  const explain = useExplain();
  const [open, setOpen] = useState<Relationship | null>(null);
  return (
    <section className="section" aria-labelledby="rel-title">
      <h2 id="rel-title">How the components depend on each other</h2>
      <table className="data-table">
        <caption className="sr-only">Links between business components</caption>
        <thead><tr><th scope="col">From</th><th scope="col">To</th><th scope="col">Measured links</th></tr></thead>
        <tbody>
          {items.map((r) => (
            <tr key={`${r.from_component}>${r.to_component}`}>
              <th scope="row">{r.from_component}</th>
              <td>{r.to_component}</td>
              <td>
                <button type="button" className="linkbtn" aria-label={`Open links from ${r.from_component} to ${r.to_component}`} onClick={() => setOpen(r)}>
                  {r.links.length} {r.links.length === 1 ? "link" : "links"}
                </button>
                {[...new Set(r.links.filter((l) => l.kind !== "association_ns").map((l) => l.kind_label))].map((k) => <span key={k} className={`tag ${KIND_TAG[r.links.find((l) => l.kind_label === k)!.kind] ?? "asm"}`} title={explain(k)}>{k}</span>)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="caption">{note}</p>
      {open && (
        <Drawer title={`${open.from_component} → ${open.to_component}`} onClose={() => setOpen(null)}>
          <ul className="comp-list">
            {open.links.map((l) => (
              <li key={`${l.cause}>${l.effect}`}>
                <b>{l.cause} → {l.effect}</b> <span className={`tag ${KIND_TAG[l.kind] ?? "asm"}`} title={explain(l.kind_label)}>{l.kind_label}</span>
                <p className="row">{l.summary}</p>
                <p className="caption">{DIRECTION[l.direction]} · {l.evidence}</p>
              </li>
            ))}
          </ul>
          <p className="caption">{note}</p>
        </Drawer>
      )}
    </section>
  );
}
