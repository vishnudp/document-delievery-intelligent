import type { SiteHit } from "./types";

export interface Section { feature_id: string; key: string; heading: string | null; text: string }

/** The same rules as the search of the app (backend/app/api/site.py): filler words left out, plurals as singulars, words matched at their start. */
const STOP = new Set("a an the of to in on for and or is are was be do does did how what where when which who why can i we you it this that with by from at as me my our show find tell about".split(" "));

export function terms(q: string): string[] {
  const words = q.toLowerCase().split(/\s+/).map((w) => w.replace(/^[.,;:!?"'()]+|[.,;:!?"'()]+$/g, "")).filter(Boolean);
  const kept = words.filter((w) => !STOP.has(w));
  return (kept.length ? kept : words).map((w) => (w.length > 3 && w.endsWith("s") && !w.endsWith("ss") ? w.slice(0, -1) : w)).slice(0, 8);
}
const escape = (w: string) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
export const has = (w: string, text: string) => new RegExp(`(^|[^\\p{L}\\p{N}_])${escape(w)}`, "u").test(text);
/** All of one or two words; of more, all but one in three. */
export const need = (words: string[]) => words.length - Math.floor(words.length / 3);

function snippet(text: string, words: string[]): string {
  const clean = text.replace(/^_?generated from[^.]*\.\s*/i, "");
  const low = clean.toLowerCase();
  const first = words.find((w) => has(w, low));
  const at = first ? Math.max(0, low.search(new RegExp(`(^|[^\\p{L}\\p{N}_])${escape(first)}`, "u")) - 60) : 0;
  return (at ? "…" : "") + clean.slice(at, at + 180) + (clean.length > at + 180 ? "…" : "");
}

/** The search of the docs site without a server: the best sections first, at most three for each document. */
export function searchSections(sections: Section[], q: string): SiteHit[] {
  const words = terms(q);
  if (!words.length) return [];
  const byDoc = new Map<string, (SiteHit & { score: number })[]>();
  for (const s of sections) {
    const heading = (s.heading ?? "").toLowerCase(), text = s.text.toLowerCase();
    const got = words.filter((w) => has(w, heading) || has(w, text.replace(/^_?generated from[^.]*\.\s*/i, ""))).length;
    if (!got || got < need(words)) continue;
    const top = words.filter((w) => has(w, heading)).length;
    const doc = `${s.feature_id}/${s.key}`;
    byDoc.set(doc, [...(byDoc.get(doc) ?? []), { feature_id: s.feature_id, key: s.key, heading: s.heading, text: snippet(s.text, words), score: got * 2 + top }]);
  }
  return [...byDoc.values()].flatMap((h) => h.sort((a, b) => b.score - a.score).slice(0, 3))
    .sort((a, b) => b.score - a.score).slice(0, 40).map(({ score: _, ...h }) => h);
}
