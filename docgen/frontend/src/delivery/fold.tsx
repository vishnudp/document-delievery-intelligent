import { useState, type ReactNode } from "react";
import "../components/folds.css";
import "./delivery.css";

/** Sections that fold, for the Plan and the Work tabs: the running quarter or sprint first and open, the rest one line each. */

export interface Dated { starts_on: string | null; status: string }

// ------------------------------------------------------------------ folding: the latest plan on top and open, the rest one click away

const today = () => new Date().toISOString().slice(0, 10);
/** Newest first: by start date, latest on top; periods without a date last. */
export function newestFirst<T>(list: T[], period: (x: T) => Dated | null): T[] {
  return [...list].sort((a, b) => (period(b)?.starts_on ?? "").localeCompare(period(a)?.starts_on ?? ""));
}
/** The latest plan: the active period; otherwise the newest that has started; otherwise the oldest still to come. */
export function latestOf<T>(list: T[], period: (x: T) => Dated | null): T | undefined {
  const withP = list.filter((x) => period(x));
  return withP.find((x) => period(x)!.status === "active")
    ?? newestFirst(withP.filter((x) => (period(x)!.starts_on ?? "") <= today()), period)[0]
    ?? [...withP].sort((a, b) => (period(a)?.starts_on ?? "").localeCompare(period(b)?.starts_on ?? ""))[0];
}

/** The running one first (the current quarter, the active sprint), then the others newest first. */
export function runningFirst<T>(list: T[], period: (x: T) => Dated | null): T[] {
  const now = latestOf(list, period);
  return now === undefined ? newestFirst(list, period) : [now, ...newestFirst(list.filter((x) => x !== now), period)];
}

/** Which sections are open. Until somebody opens or closes one: the latest plan, or everything while filters are on. */
export function useFolds(ids: string[], first: string[], everything: boolean) {
  const [picked, setPicked] = useState<Set<string> | null>(null);
  const open = picked ?? new Set(everything ? ids : first);
  const flip = (id: string) => { const n = new Set(open); if (n.has(id)) n.delete(id); else n.add(id); setPicked(n); };
  const some = (which: string[], on: boolean) => { const n = new Set(open); which.forEach((id) => (on ? n.add(id) : n.delete(id))); setPicked(n); };
  return { open, flip, some, all: () => setPicked(new Set(ids)), none: () => setPicked(new Set()), reset: () => setPicked(null) };
}

export function FoldBar({ ids, open, all, none, what }: { ids: string[]; open: Set<string>; all: () => void; none: () => void; what: string }) {
  const n = ids.filter((id) => open.has(id)).length;
  return <div className="folds__bar di-foldbar" role="group" aria-label="Open or close the sections">
    <span className="small muted">{what} · {n} open</span>
    <button type="button" className="folds__all" disabled={n === ids.length} onClick={all}>Expand all</button>
    <button type="button" className="folds__all" disabled={n === 0} onClick={none}>Collapse all</button>
  </div>;
}

/** The head of a section that folds: the whole title row opens and closes it; what is said in it stays visible when closed. */
export function FoldHead({ id, open, flip, level, title, aside }: { id: string; open: boolean; flip: (id: string) => void; level: 2 | 3; title: ReactNode; aside?: ReactNode }) {
  const H = level === 2 ? "h2" : "h3";
  return <div className={`di-foldhead di-foldhead--${level}`}>
    <H className={level === 2 ? "settings__h" : undefined}>
      <button type="button" className="di-foldhead__btn" aria-expanded={open} aria-controls={`fold-${id}`} onClick={() => flip(id)}>{title}</button>
    </H>
    {aside && <span className="di-foldhead__aside muted small">{aside}</span>}
  </div>;
}

