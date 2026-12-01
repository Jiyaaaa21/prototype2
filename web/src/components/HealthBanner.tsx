import type { Health } from "../api/types";

const CLASS: Record<string, string> = { "Performing Well": "pw", "Needs Attention": "na", "At Risk": "ar" };

export function HealthBanner({ health }: { health: Health }) {
  return (
    <section className={`card health ${CLASS[health.label] ?? ""}`} aria-labelledby="health-label">
      <div className="health-head">
        <h2 id="health-label" className="health-label">{health.label}</h2>
        <span className="chip">Sales trend: {health.trend}</span>
      </div>
      {health.main_positive && (
        <p className="health-line"><b>Main positive:</b> {health.main_positive.name} {health.main_positive.change_text} against {health.main_positive.against}.</p>
      )}
      {health.main_concern && (
        <p className="health-line"><b>Main concern:</b> {health.main_concern.name} {health.main_concern.change_text} against {health.main_concern.against}.</p>
      )}
      {health.context && <p className="health-line"><b>Context:</b> {health.context}</p>}
      <details>
        <summary>Why this label?</summary>
        <ul>{health.triggers.map((t) => <li key={t}>{t}</li>)}</ul>
        <p className="caption">{health.rule_note}</p>
      </details>
    </section>
  );
}
