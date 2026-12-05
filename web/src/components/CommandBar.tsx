import { Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

const typing = (t: EventTarget | null) => t instanceof HTMLElement && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName));

/** Ask from anywhere. The question is answered on the Ask page, from the twin's own calculations. Press / to start typing. */
export function CommandBar() {
  const navigate = useNavigate();
  const [text, setText] = useState("");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !typing(e.target)) { e.preventDefault(); input.current?.focus(); }
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  return (
    <form className="cmd" role="search" aria-label="Ask your twin" onSubmit={(e) => {
      e.preventDefault();
      const q = text.trim();
      if (!q) return;
      setText("");
      input.current?.blur();
      navigate(`/ask?q=${encodeURIComponent(q)}`);
    }}>
      <Search size={16} aria-hidden="true" />
      <input ref={input} type="text" value={text} maxLength={300} placeholder="Ask your twin…" aria-label="Ask your twin" onChange={(e) => setText(e.target.value)} />
      <kbd aria-hidden="true">/</kbd>
    </form>
  );
}
