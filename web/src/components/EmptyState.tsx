export type EmptyKind = "moving" | "planned";

const BADGE: Record<EmptyKind, string> = {
  moving: "Not available in this version yet",
  planned: "Planned",
};

export function EmptyState({ title, kind, reason, next }: { title: string; kind: EmptyKind; reason: string; next?: string }) {
  return (
    <>
      <header className="page-head">
        <h1>{title}</h1>
      </header>
      <section className="card empty" aria-labelledby="empty-title">
        <span className="badge inc">{BADGE[kind]}</span>
        <h2 id="empty-title" className="sr-only">{title}: {BADGE[kind]}</h2>
        <p>{reason}</p>
        {next && <p className="caption">{next}</p>}
      </section>
    </>
  );
}
