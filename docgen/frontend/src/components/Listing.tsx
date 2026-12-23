import { useEffect, useMemo, useState, type ReactNode } from "react";
import "./listing.css";

const SIZES = [10, 25, 50, 100];

/** Words of the search, all of which must be in one of the fields. Case and accents are ignored. */
export function matches(q: string, ...fields: (string | null | undefined)[]): boolean {
  const norm = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const words = norm(q).split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const text = norm(fields.filter(Boolean).join(" "));
  return words.every((w) => text.includes(w));
}

/**
 * One page of a long list, and the pager under it. The page goes back to the first when the list changes (a search, a filter).
 * `key`: a name for the list, so the chosen page size is kept in this browser.
 */
export function usePaged<T>(items: T[], key: string, size = 10): { rows: T[]; pager: ReactNode; total: number } {
  const stored = (() => { try { return Number(localStorage.getItem(`pager.${key}`)) || size; } catch { return size; } })();
  const [per, setPer] = useState(SIZES.includes(stored) ? stored : size);
  const [page, setPage] = useState(1);
  const pages = Math.max(1, Math.ceil(items.length / per));
  useEffect(() => { setPage(1); }, [items.length, per]);
  useEffect(() => { if (page > pages) setPage(pages); }, [page, pages]);
  const rows = useMemo(() => items.slice((page - 1) * per, page * per), [items, page, per]);
  const choose = (n: number) => { setPer(n); try { localStorage.setItem(`pager.${key}`, String(n)); } catch { /* this page only */ } };
  const pager = items.length > SIZES[0] ? <Pager page={page} pages={pages} total={items.length} per={per} onPage={setPage} onPer={choose} /> : null;
  return { rows, pager, total: items.length };
}

/** Numbers around the page you are on, the first and the last, and … between. */
function around(page: number, pages: number): (number | "…")[] {
  const keep = new Set([1, pages, page - 1, page, page + 1].filter((n) => n >= 1 && n <= pages));
  const out: (number | "…")[] = [];
  [...keep].sort((a, b) => a - b).forEach((n, i, all) => { if (i && n - all[i - 1] > 1) out.push("…"); out.push(n); });
  return out;
}

export function Pager({ page, pages, total, per, onPage, onPer }: { page: number; pages: number; total: number; per: number; onPage: (n: number) => void; onPer: (n: number) => void }) {
  const first = (page - 1) * per + 1, last = Math.min(total, page * per);
  return (
    <nav className="pager" aria-label="Pages">
      <span className="pager__count">{first}–{last} of {total}</span>
      <div className="pager__pages">
        <button type="button" className="pager__btn" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page">‹</button>
        {around(page, pages).map((n, i) => n === "…" ? <span key={`g${i}`} className="pager__gap">…</span>
          : <button key={n} type="button" className="pager__btn" aria-current={n === page ? "page" : undefined} onClick={() => onPage(n)}>{n}</button>)}
        <button type="button" className="pager__btn" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Next page">›</button>
      </div>
      <label className="pager__per">Per page
        <select value={per} onChange={(e) => onPer(Number(e.target.value))}>{SIZES.map((n) => <option key={n} value={n}>{n}</option>)}</select>
      </label>
    </nav>
  );
}

/** The search field above a list, with how many match. */
export function SearchBox({ value, onChange, placeholder, label, found, total, children }: {
  value: string; onChange: (v: string) => void; placeholder: string; label: string; found?: number; total?: number; children?: ReactNode;
}) {
  return (
    <div className="listing__tools" role="search">
      <input className="listing__search" type="search" aria-label={label} placeholder={placeholder} value={value} onChange={(e) => onChange(e.target.value)} />
      {children}
      {value.trim() && found !== undefined && <span className="small muted" role="status">{found} of {total} match</span>}
    </div>
  );
}
