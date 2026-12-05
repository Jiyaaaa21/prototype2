import { FlaskConical } from "lucide-react";
import { useState } from "react";
import { Drawer } from "../Drawer";

/** How the simulator works, opened from the page header so it does not take up room on the page. */
export function Guide({ glossary }: { glossary: { term: string; meaning: string }[] }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="ghost-btn" onClick={() => setOpen(true)}>How this works</button>
      {open && (
        <Drawer title="Try a decision before you make it" kicker={<FlaskConical size={18} aria-hidden="true" />} onClose={() => setOpen(false)}>
          <section aria-label="Try a decision before you make it">
            <p>
              Change one or more levers and press <b>Show me what happens</b>. You will see how your sales, the marketplace&rsquo;s
              commission and what sellers receive would have changed. This is a <b>what-if</b>: an estimate for the past period, not a
              forecast, and it does not decide anything for you.
            </p>
            <ol className="guide-steps">
              <li>Choose what to look at: the whole business or one product.</li>
              <li>Choose what to change, or start from a common situation.</li>
              <li>Say how strongly you think customers will react to price. Nobody can measure this from your data, so you choose.</li>
            </ol>
            <h3 className="dsub">Plain-language glossary</h3>
            <dl className="glossary">
              {glossary.map((g) => <div key={g.term}><dt>{g.term}</dt><dd>{g.meaning}</dd></div>)}
            </dl>
          </section>
        </Drawer>
      )}
    </>
  );
}
