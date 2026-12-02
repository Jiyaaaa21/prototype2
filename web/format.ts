// Formatting only. The API supplies every number and sentence; nothing is calculated here.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function parts(ym: string): [number, number] {
  const [y, m] = ym.split("-").map(Number);
  return [y, m];
}

/** "2018-08" -> "Aug 2018" */
export function monthLabel(ym: string): string {
  const [y, m] = parts(ym);
  return `${MONTHS[m - 1]} ${y}`;
}

/** "2018-08" -> "Aug 18" (chart axis) */
export function monthShort(ym: string): string {
  const [y, m] = parts(ym);
  return `${MONTHS[m - 1]} ${String(y).slice(2)}`;
}

/** "2018-06 to 2018-08" -> "Jun to Aug 2018"; across years "Nov 2017 to Jan 2018" */
export function prettySpan(span: string): string {
  const [a, b] = span.split(" to ");
  const [ya, ma] = parts(a);
  const [yb] = parts(b);
  return ya === yb ? `${MONTHS[ma - 1]} to ${monthLabel(b)}` : `${monthLabel(a)} to ${monthLabel(b)}`;
}

export function compactMoney(v: number): string {
  if (Math.abs(v) >= 1e6) return `R$ ${(v / 1e6).toFixed(1)}M`;
  if (Math.abs(v) >= 1e3) return `R$ ${(v / 1e3).toFixed(0)}k`;
  return `R$ ${v.toFixed(0)}`;
}

export const integer = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 0 });

export function signed(v: number, digits: number): string {
  const s = v.toFixed(digits);
  return v > 0 ? `+${s}` : s;
}

export function formatDateTime(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
}

export const percent = (v: number, digits = 1) => `${(v * 100).toFixed(digits)}%`;
export const shortId = (id: string) => `${id.slice(0, 8)}\u2026`;
export const money = (v: number) => `R$ ${v.toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
