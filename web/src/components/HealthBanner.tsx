import { useState } from "react";
import type { Health } from "../api/types";
import { Drawer, DrawerPart } from "./Drawer";

const CLASS: Record<string, string> = { "Performing Well": "pw", "Needs Attention": "na", "At Risk": "ar" };

/** The one-line status of the business: the label, the biggest concern and the biggest positive. The reasons open in a panel. */
export function HealthBanner({ health }: { health: Health }) {
  const [open, setOpen] = useState(false);
  const { main_concern: bad, main_positive: good } = health;
  return (
    <section className={`card health ${CLASS[health.label] ?? ""}`} aria-labelledby="health-label">
      <div className="health-head">
        <span className="health-dot" aria-hidden="true" />
        <h2 id="health-label" className="health-label">{health.label}</h2>
      </div>
      {(bad || good) && (
        <div className="health-facts">
          {bad && <p className="health-fact bad"><span>{bad.name}</span> <b>{bad.change_text}</b> <small>against {bad.against}</small></p>}
          {good && <p className="health-fact good"><span>{good.name}</span> <b>{good.change_text}</b> <small>against {good.against}</small></p>}
        </div>
      )}
      <button type="button" className="link-button why-btn" onClick={() => setOpen(true)}>Why this status</button>
      {open && (
        <Drawer title="Why this status" kicker={<span className="badge">{health.label}</span>} onClose={() => setOpen(false)}>
          <ul className="reasons">{health.triggers.map((t) => <li key={t}>{t}</li>)}</ul>
          <DrawerPart title="Context" text={health.context} />
        </Drawer>
      )}
    </section>
  );
}
