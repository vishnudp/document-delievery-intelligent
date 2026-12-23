import { useCallback, useState } from "react";

/** Form input kept in the browser, so a refresh or a visit to another step does not lose it. */
const PREFIX = "docgen.draft";

export function readStored<T>(key: string): T | null {
  try {
    const raw = localStorage.getItem(key);
    return raw === null ? null : (JSON.parse(raw) as T);
  } catch { return null; }
}

export function writeStored(key: string, value: unknown) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* storage full or unavailable: not kept */ }
}

export const hasDraft = (scope: string, field: string) => readStored(`${PREFIX}.${scope}.${field}`) !== null;

export function clearDraft(scope: string) {
  try {
    Object.keys(localStorage).filter((k) => k.startsWith(`${PREFIX}.${scope}.`)).forEach((k) => localStorage.removeItem(k));
  } catch { /* storage unavailable */ }
}

/** useState whose value is stored under scope and field until clearDraft(scope). */
export function useDraft<T>(scope: string, field: string, initial: T | (() => T)) {
  const key = `${PREFIX}.${scope}.${field}`;
  const [value, setValue] = useState<T>(() =>
    readStored<T>(key) ?? (typeof initial === "function" ? (initial as () => T)() : initial));
  const set = useCallback((next: T | ((prev: T) => T)) => {
    setValue((prev) => {
      const v = typeof next === "function" ? (next as (p: T) => T)(prev) : next;
      writeStored(key, v);
      return v;
    });
  }, [key]);
  return [value, set] as const;
}
