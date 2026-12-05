import { useState } from "react";

/** Opens or closes every "details" section on the page, so an owner can read everything at once or just the headlines. */
export function DetailsToggle() {
  const [open, setOpen] = useState(false);
  const toggle = () => {
    const next = !open;
    document.querySelectorAll<HTMLDetailsElement>("main details").forEach((d) => { d.open = next; });
    setOpen(next);
  };
  return (
    <button type="button" className="ghost-btn" aria-pressed={open} onClick={toggle}>
      {open ? "Hide all details" : "Show all details"}
    </button>
  );
}
