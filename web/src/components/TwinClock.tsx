import { Pause, Play } from "lucide-react";
import { createContext, useContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { fetchOverview, fetchTwin } from "../api/client";
import { useTwin } from "../api/hooks";
import { twinProblem } from "./TwinAccuracy";

/** Time between clock steps while playing. */
export const STEP_MS = 1600;

type Clock = { asOf: string | null; setAsOf: (asOf: string | null) => void };
const Ctx = createContext<Clock>({ asOf: null, setAsOf: () => {} });

/** The twin clock month shared by the header control and the pages that follow it. null is the latest view. */
export function TwinClockProvider({ children }: { children: ReactNode }) {
  const [asOf, setAsOf] = useState<string | null>(null);
  return <Ctx.Provider value={{ asOf, setAsOf }}>{children}</Ctx.Provider>;
}

export const useTwinClock = () => useContext(Ctx);

/** Header control: move the twin through the months, or play them in order. The stops come from the API. */
export function TwinClockBar() {
  const { asOf, setAsOf } = useTwinClock();
  const { data, error } = useTwin(null);
  const qc = useQueryClient();
  const [playing, setPlaying] = useState(false);
  const stops = data?.clock.stops ?? [];
  const last = stops.length - 1;
  const found = asOf === null ? last : stops.findIndex((s) => s.key === asOf);
  const idx = found < 0 ? last : found;
  const go = (i: number) => setAsOf(stops[i].key === "latest" ? null : stops[i].key);

  useEffect(() => {
    if (!playing) return;
    if (idx >= last) { setPlaying(false); return; }
    const t = setTimeout(() => go(idx + 1), STEP_MS);
    return () => clearTimeout(t);
  }, [playing, idx, last]);

  useEffect(() => {
    const next = stops[idx + 1];
    if (!next || next.key === "latest") return;
    void qc.prefetchQuery({ queryKey: ["overview", next.key], queryFn: () => fetchOverview(next.key), staleTime: 60_000 });
    void qc.prefetchQuery({ queryKey: ["twin", next.key], queryFn: () => fetchTwin(next.key), staleTime: 5 * 60_000 });
  }, [idx, stops, qc]);

  if (!data) {
    if (error && error.kind !== "preparing") {
      return <div className="clock"><span className="clock-label" title={twinProblem(error)}>Twin unavailable</span></div>;
    }
    return <div className="clock" aria-busy="true"><span className="clock-label">Twin syncing…</span></div>;
  }
  const stop = stops[idx];
  return (
    <div className="clock" role="group" aria-label="Twin clock">
      <button type="button" className="icon-btn clock-play" aria-label={playing ? "Pause" : "Play the months"} aria-pressed={playing}
        onClick={() => {
          if (!playing && idx >= last) go(0);
          setPlaying((p) => !p);
        }}>
        {playing ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
      </button>
      <span className="clock-label">Twin as of</span>
      <input type="range" className="clock-range" min={0} max={last} step={1} value={idx} aria-label="Twin as of" aria-valuetext={stop.label}
        onChange={(e) => { setPlaying(false); go(Number(e.target.value)); }} />
      <span className={`clock-month${stop.key === "latest" ? " live" : ""}`}>{stop.label}</span>
    </div>
  );
}
