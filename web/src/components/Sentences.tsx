/** Shows a paragraph the API wrote as short lines, one sentence per line. Display only: the words are never changed. */
export const SENTENCE_BREAK = /(?<=[.!?])\s+(?=[A-Z0-9])/;

export function Sentences({ text, className }: { text: string; className?: string }) {
  const parts = text.split(SENTENCE_BREAK);
  if (parts.length < 2) return <p className={className}>{text}</p>;
  return <ul className={`sentences${className ? ` ${className}` : ""}`}>{parts.map((s, i) => <li key={i}>{s}</li>)}</ul>;
}
