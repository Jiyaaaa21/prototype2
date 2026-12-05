import { createContext, useContext, useState } from "react";
import type { Guide } from "../api/types";
import { Drawer } from "./Drawer";

/** Label text to plain-language meaning, supplied by the API with each page. */
const ExplainContext = createContext<Record<string, string>>({});
export const ExplainProvider = ExplainContext.Provider;
/** Returns the plain-language meaning of a label, or undefined when the API gave none (nothing is invented here). */
export function useExplain(): (label: string) => string | undefined {
  const map = useContext(ExplainContext);
  return (label) => map[label];
}

/** A short "what is this page for" card at the top of a page. */
export function PageIntro({ guide, id }: { guide: Guide; id: string }) {
  return (
    <section className="card guide" aria-labelledby={id}>
      <h2 id={id}>How to read this page</h2>
      <p>{guide.intro}</p>
    </section>
  );
}

/** The words used on the page, and what each label that appears on the page means. */
export function PageHelp({ guide, labels }: { guide: Guide; labels: Array<string | null | undefined> }) {
  const seen = new Set<string>();
  const used = labels.filter((l): l is string => !!l && !seen.has(l) && !!guide.explain[l] && !!seen.add(l));
  return (
    <section className="section" aria-label="Help with the words on this page">
      <details className="card">
        <summary>Words used on this page</summary>
        <dl className="glossary">
          {guide.glossary.map((g) => <div key={g.term}><dt>{g.term}</dt><dd>{g.meaning}</dd></div>)}
        </dl>
      </details>
      {used.length > 0 && (
        <details className="card">
          <summary>What the labels on this page mean</summary>
          <dl className="glossary">
            {used.map((l) => <div key={l}><dt>{l}</dt><dd>{guide.explain[l]}</dd></div>)}
          </dl>
        </details>
      )}
    </section>
  );
}

/** Labels on the page that the API explains, once each, in the order they first appear. Nothing is invented. */
function usedLabels(guide: Guide, labels: Array<string | null | undefined>): string[] {
  const seen = new Set<string>();
  return labels.filter((l): l is string => !!l && !seen.has(l) && !!guide.explain[l] && !!seen.add(l));
}

/** The same help as PageHelp, opened from a button in the page header instead of sitting at the bottom of the page. */
export function HelpButton({ guide, labels }: { guide: Guide; labels: Array<string | null | undefined> }) {
  const [open, setOpen] = useState(false);
  const used = usedLabels(guide, labels);
  return (
    <>
      <button type="button" className="ghost-btn" onClick={() => setOpen(true)}>Help</button>
      {open && (
        <Drawer title="Words used on this page" onClose={() => setOpen(false)}>
          <dl className="glossary">
            {guide.glossary.map((g) => <div key={g.term}><dt>{g.term}</dt><dd>{g.meaning}</dd></div>)}
          </dl>
          {used.length > 0 && (
            <>
              <h3 className="dsub">What the labels on this page mean</h3>
              <dl className="glossary">
                {used.map((l) => <div key={l}><dt>{l}</dt><dd>{guide.explain[l]}</dd></div>)}
              </dl>
            </>
          )}
        </Drawer>
      )}
    </>
  );
}
