import { X } from "lucide-react";
import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import type { ReactNode } from "react";
import { Sentences } from "./Sentences";

/** A side panel for the detail behind a summary. Escape, the close button or a click outside closes it; focus returns to where it was opened. */
export function Drawer({ title, kicker, onClose, children }: { title: string; kicker?: ReactNode; onClose: () => void; children: ReactNode }) {
  const close = useRef(onClose);
  close.current = onClose;
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    button.current?.focus();
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") close.current(); };
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("keydown", key); opener?.focus?.(); };
  }, []);
  return createPortal(
    <div className="drawer-wrap">
      <div className="drawer-scrim" data-testid="drawer-scrim" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={title}>
        <div className="drawer-head">
          <div>{kicker}</div>
          <button type="button" className="icon-btn" ref={button} aria-label="Close" onClick={onClose}><X size={18} aria-hidden="true" /></button>
        </div>
        <h2 className="drawer-title">{title}</h2>
        {children}
      </aside>
    </div>,
    document.body,
  );
}

/** One labelled block in a drawer. Shows nothing when the API sent no text, so nothing is invented. */
export function DrawerPart({ title, text }: { title: string; text: string | null | undefined }) {
  if (!text) return null;
  return <div className="dpart"><h3>{title}</h3><Sentences text={text} /></div>;
}
