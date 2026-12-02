import { useRef } from "react";
import type { KeyboardEvent } from "react";

/** Accessible tab list: arrow keys, Home and End move between tabs; only the selected tab is in the tab order. */
export function Tabs<T extends string | number>({ tabs, value, onChange, label, idPrefix, panelId }: {
  tabs: { id: T; label: string }[]; value: T; onChange: (id: T) => void; label: string; idPrefix: string; panelId: string;
}) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});

  function onKeyDown(e: KeyboardEvent<HTMLButtonElement>, index: number) {
    const move = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 }[e.key];
    if (move === undefined) return;
    e.preventDefault();
    const next = tabs[(move + tabs.length) % tabs.length];
    onChange(next.id);
    refs.current[String(next.id)]?.focus();
  }

  return (
    <div role="tablist" aria-label={label} className="tabs">
      {tabs.map((t, i) => (
        <button key={t.id} id={`${idPrefix}-${String(t.id)}`} role="tab" type="button" className="tab" aria-selected={value === t.id}
          aria-controls={panelId} tabIndex={value === t.id ? 0 : -1} ref={(el) => { refs.current[String(t.id)] = el; }}
          onClick={() => onChange(t.id)} onKeyDown={(e) => onKeyDown(e, i)}>
          {t.label}
        </button>
      ))}
    </div>
  );
}
