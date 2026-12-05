import { useEffect, useState } from "react";

/** A sticky "jump to" bar for long pages. Plain in-page links, so keyboard and screen readers work; the section in view is marked. */
export function SectionNav({ items }: { items: readonly (readonly [string, string])[] }) {
  const [current, setCurrent] = useState<string>(items[0]?.[0] ?? "");
  useEffect(() => {
    const onScroll = () => {
      let now = items[0]?.[0] ?? "";
      for (const [id] of items) {
        const el = document.getElementById(id);
        if (el && el.getBoundingClientRect().top < 140) now = id;
      }
      setCurrent(now);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [items]);
  return (
    <nav aria-label="On this page" className="section-nav">
      {items.map(([id, label]) => <a key={id} href={`#${id}`} aria-current={current === id ? "location" : undefined}>{label}</a>)}
    </nav>
  );
}
