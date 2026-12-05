import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useAsk, useAskCatalog } from "../api/hooks";
import type { AskAnswer, AskCatalog } from "../api/types";
import { Drawer } from "../components/Drawer";
import { ErrorState, LoadingState } from "../components/StateViews";

const TAG: Record<string, string> = { "Empirically validated": "obs", "Model-based estimate": "ext", "Assumption-based simulation": "asm" };

function AnswerCard({ a, explain, onPick }: { a: AskAnswer; explain: AskCatalog["explain"]; onPick: (id: string) => void }) {
  if (a.status === "not_sure") {
    return (
      <div className="card ask-answer">
        <p className="caption">You asked: {a.asked}</p>
        <p><span className="tag asm" title={explain["Insufficient evidence"]}>Insufficient evidence</span></p>
        {a.note && <p className="pred-main">{a.note}</p>}
        <div className="chips">
          {a.suggestions.map((s) => <button key={s.id} type="button" className="qchip" onClick={() => onPick(s.id)}>{s.text}</button>)}
        </div>
      </div>
    );
  }
  return (
    <div className="card ask-answer">
      <p className="caption">You asked: {a.asked}</p>
      {a.asked !== a.question && <p className="caption">Answered as: {a.question}</p>}
      {a.evidence && <p><span className={`tag ${TAG[a.evidence] ?? "asm"}`} title={explain[a.evidence]}>{a.evidence}</span></p>}
      {a.answer.map((t, i) => <p key={i} className={i === 0 ? "pred-main" : "pred-sub"}>{t}</p>)}
      {a.note && <p className="caption">{a.note}</p>}
      {a.source_path && <p><Link className="ghost-btn" to={a.source_path}>See the details on {a.source_label}</Link></p>}
    </div>
  );
}

export function AskPage() {
  const { data, error, isPending, refetch } = useAskCatalog();
  const ask = useAsk();
  const [text, setText] = useState("");
  const [limits, setLimits] = useState(false);
  const [params] = useSearchParams();
  const fromBar = params.get("q")?.trim().slice(0, 300) || null;       // a question typed in the top bar is answered on arrival
  const answered = useRef<string | null>(null);
  useEffect(() => {
    if (fromBar && answered.current !== fromBar) { answered.current = fromBar; setText(fromBar); ask.mutate({ question: fromBar }); }
  }, [fromBar, ask]);
  if (error) return <ErrorState error={error} onRetry={() => void refetch()} short="questions" />;
  if (isPending || !data) return <LoadingState preparing={false} subject="questions" />;
  const pick = (id: string) => ask.mutate({ question_id: id });
  return (
    <>
      <header className="page-head">
        <div>
          <h1>Ask Your Business Twin</h1>
          <p className="page-sub">Plain-language questions, answered only from the twin's own calculations</p>
        </div>
        <button type="button" className="ghost-btn" onClick={() => setLimits(true)}>What to keep in mind</button>
      </header>
      <section className="section" aria-labelledby="ask-form-title">
        <h2 id="ask-form-title" className="sr-only">Your question</h2>
        <form className="card ask-form askbox" onSubmit={(e) => { e.preventDefault(); if (text.trim()) ask.mutate({ question: text.trim() }); }}>
          <label className="late-field-label">Type a question
            <input type="text" value={text} maxLength={300} placeholder="For example: should I raise prices?" onChange={(e) => setText(e.target.value)} />
          </label>
          <button type="submit" className="primary" disabled={!text.trim() || ask.isPending}>{ask.isPending ? "Looking…" : "Ask"}</button>
        </form>
        <div role="region" aria-label="Answer" aria-live="polite">
          {ask.error && (
            <div className="card" role="alert">
              <p>{ask.error.kind === "preparing" ? "The twin is still preparing the numbers for this answer. Try again in a moment."
                : ask.error.kind === "network" ? "Cannot reach the BizTwin API." : ask.error.message}</p>
            </div>
          )}
          {ask.data && !ask.isPending && !ask.error && <AnswerCard a={ask.data} explain={data.explain} onPick={pick} />}
        </div>
      </section>
      <section className="section" aria-labelledby="ask-list-title">
        <h2 id="ask-list-title">Questions the twin can answer</h2>
        <div className="ask-groups">
          {data.groups.map((g) => (
            <div key={g.title} className="card" role="group" aria-label={g.title}>
              <h3>{g.title}</h3>
              <div className="chips">
                {g.questions.map((q) => <button key={q.id} type="button" className="qchip" disabled={ask.isPending} onClick={() => pick(q.id)}>{q.text}</button>)}
              </div>
            </div>
          ))}
        </div>
      </section>
      {limits && (
        <Drawer title="What to keep in mind" onClose={() => setLimits(false)}>
          <p>{data.intro}</p>
          <ul>{data.limits.map((l, i) => <li key={i}>{l}</li>)}</ul>
        </Drawer>
      )}
    </>
  );
}
