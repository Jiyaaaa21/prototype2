import { useCallback, useState } from "react";
import type { ExpertIn } from "../../api/types";

const KEY = "biztwin.dynamic.experts";

/** Only well-formed entries are accepted from the browser's storage; anything else is dropped. */
export function parseExperts(raw: string | null): ExpertIn[] {
  if (!raw) return [];
  try {
    const v: unknown = JSON.parse(raw);
    if (!Array.isArray(v)) return [];
    return v.filter((e): e is ExpertIn =>
      typeof e === "object" && e !== null && typeof (e as ExpertIn).name === "string" && (e as ExpertIn).name.trim().length > 0 && (e as ExpertIn).name.length <= 40 &&
      typeof (e as ExpertIn).elasticity === "number" && (e as ExpertIn).elasticity >= -6 && (e as ExpertIn).elasticity <= -0.05 &&
      typeof (e as ExpertIn).confidence === "number" && (e as ExpertIn).confidence >= 0.1 && (e as ExpertIn).confidence <= 1).slice(0, 10);
  } catch {
    return [];
  }
}

function read(): ExpertIn[] {
  try { return parseExperts(window.localStorage.getItem(KEY)); } catch { return []; }
}

/** Experts the owner adds. They live in this browser only; if storage is unavailable they last until the page is closed. */
export function useStoredExperts() {
  const [experts, setExperts] = useState<ExpertIn[]>(read);
  const save = useCallback((next: ExpertIn[]) => {
    setExperts(next);
    try { window.localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* storage blocked: keep in memory */ }
  }, []);
  return [experts, save] as const;
}
