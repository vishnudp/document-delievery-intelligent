import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useLoad } from "./components/useLoad";
import { fmt, Tooltip, type Tip } from "./delivery/Dashboard";
import { di, type HomePeriod, type HomeProject, type HomeBug, type HomeCase, type HomeScope, type OverItem } from "./delivery/client";
import "./delivery/delivery.css";
import "./homeTables.css";

/** A part of a bar: its label for the legend and tooltip, its value and its colour class (with an icon for status colours). */
type Seg = { key: string; label: string; value: number; cls: string };
type BarRow = { name: string; segs: Seg[]; value: string; note?: string; href?: string;
  /** Rows of one project share a heading: the project, shown once above them, so its name is not cut. */
  group?: string;
  /** Lower comes first: the projects that need attention most. Rows of one group share it. Without it, the order given is kept. */
  rank?: number;
  /** The row of all projects together, shown first and always. */
  total?: boolean;
  /** bad: the value is shown in red (for example effort past the estimate). */
  tone?: "bad";
  /** The quarter or sprint the row is about: the full view's second drop-down picks rows by it. */
  period?: string;
  /** Rows under a heading inside their block (a quarter of the project), which opens and closes. */
  section?: string;
  /** The sprint the row is about: the Sprint drop-down picks rows by it. */
  sprint?: string;
  /** Older than the last 3 quarters or sprints: shown in the full view only. */
  cut?: boolean };

/** Inside a card a chart shows the first few projects; in the full view it shows them all. */
const FullView = createContext<{ popup: boolean; open: () => void }>({ popup: false, open: () => {} });
const SHOWN = 5;

const RUN = [
  { key: "running", label: "Running", cls: "di-viz__s1" },
  { key: "waiting", label: "◔ Waiting for a person", cls: "di-viz__warn" },
  { key: "failed", label: "✕ Failed", cls: "di-viz__bad" },
  { key: "completed", label: "✓ Completed", cls: "di-viz__good" },
];
const HEALTH = [
  { key: "green", label: "✓ On track", cls: "di-viz__good" },
  { key: "amber", label: "! Tight", cls: "di-viz__warn" },
  { key: "red", label: "✕ Will not fit", cls: "di-viz__bad" },
  { key: "none", label: "No forecast yet", cls: "di-viz__none" },
];
const UAT = [
  { key: "approved", label: "✓ Approved", cls: "di-viz__good" },
  { key: "pending", label: "◔ Waiting", cls: "di-viz__warn" },
  { key: "rejected", label: "✕ Rejected", cls: "di-viz__bad" },
];
const DEPLOY = [
  { key: "succeeded", label: "✓ Succeeded", cls: "di-viz__good" },
  { key: "failed", label: "✕ Failed", cls: "di-viz__bad" },
  { key: "rolled_back", label: "↶ Rolled back", cls: "di-viz__warn" },
];
const TESTS = [
  { key: "passed", label: "✓ Passed", cls: "di-viz__good" },
  { key: "failed", label: "✕ Failed", cls: "di-viz__bad" },
  { key: "blocked", label: "! Blocked", cls: "di-viz__warn" },
  { key: "skipped", label: "Skipped", cls: "di-viz__s1" },
  { key: "not_run", label: "Not run yet", cls: "di-viz__none" },
];
const BUGS = [
  { key: "critical", label: "Critical", cls: "di-viz__bad" },
  { key: "high", label: "High", cls: "di-viz__s2" },
  { key: "medium", label: "Medium", cls: "di-viz__warn" },
  { key: "low", label: "Low", cls: "di-viz__s1" },
  { key: "none", label: "No priority", cls: "di-viz__none" },
];
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${Math.round(v * 100)}%`);
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);

function Legend({ keys }: { keys: { label: string; cls: string }[] }) {
  return <div className="di-viz__legend small home-viz__legend">{keys.map((k) => <span key={k.label}><i className={`di-viz__sw ${k.cls}`} />{k.label}</span>)}</div>;
}

/**
 * Horizontal bars, one row per name; a row is one bar or a stack of parts with a 2px gap between them. `max` is the value of a full
 * track (100 for shares). Hover or focus a row for its figures.
 */
function Bars({ rows: given, max, label, mark, unitLabel = "Project", periodLabel = "Quarter", shown: cap = SHOWN }: { rows: BarRow[]; max: number; label: string;
  /** How many blocks a card shows (the full view shows them all). */ shown?: number;
  /** A reference line across the tracks, in the units of max (100: the estimate). */ mark?: number;
  /** The names of the full view's drop-downs: what a block is (a project, a quarter) and what a row's period is. */ unitLabel?: string; periodLabel?: string }) {
  const [tip, setTip] = useState<Tip>(null);
  const [fu, setFu] = useState("");
  const [fp, setFp] = useState<Record<string, string>>({});
  const [fs, setFs] = useState<Record<string, string>>({});
  const [openSec, setOpenSec] = useState<Record<string, boolean>>({});
  const [allOpen, setAllOpen] = useState<boolean | null>(null);
  const full = useContext(FullView);
  const all = full.popup ? given : given.filter((r) => !r.cut);
  const older = !full.popup && given.some((r) => r.cut);
  // in the full view, the chart narrows like the table: by block (project, quarter) and by the period of a row
  const allUnits = [...new Set(all.filter((r) => !r.total).map((r) => r.group ?? r.name))];
  const grouped = all.some((r) => r.group);
  const hasSections = all.some((r) => r.section) || (grouped && allUnits.length > 1);
  // the full view narrows by project; each project's block has its own Quarter and Sprint drop-downs
  const filtering = (full.popup && (allUnits.length > 1 || grouped)) || hasSections;
  const chosen = Object.values(fp).some(Boolean) || Object.values(fs).some(Boolean);
  const rows = all.filter((r) => (r.total ? !fu : !fu || (r.group ?? r.name) === fu));
  /** The rows of a block its own drop-downs leave. */
  const inBlock = (u: string, rs: BarRow[]) => rs.filter((r) => (!fp[u] || r.period === fp[u]) && (!fs[u] || r.sprint === fs[u]));
  // closed at first, except the running quarter of the top block; a filter opens what it shows
  const isOpen = (k: string, sec: string, top: boolean, picked: boolean) => openSec[k] ?? (picked ? true : allOpen ?? (top && / · running$/.test(sec)));
  const top = Math.max(1, max);
  // the projects (a group of rows counts once), the ones that need attention first; then only the first few inside a card
  const unit = (r: BarRow) => r.group ?? r.name;
  const units = [...new Set(rows.filter((r) => !r.total).map(unit))];
  const rank = new Map(units.map((u) => [u, rows.find((r) => unit(r) === u)?.rank ?? 0]));
  const order = rows.some((r) => r.rank !== undefined) ? [...units].sort((a, b) => rank.get(a)! - rank.get(b)!) : units;
  const keep = new Set(full.popup ? order : order.slice(0, cap));
  const hidden = order.length - keep.size;
  // one block per project (its rows, under its name when it has several), the total first; a line between the blocks
  const blocks = [{ key: "\u0000total", rows: rows.filter((r) => r.total) }, ...order.filter((u) => keep.has(u)).map((u) => ({ key: u, rows: rows.filter((r) => !r.total && unit(r) === u) }))]
    .filter((b) => b.rows.length);
  const line = (r: BarRow, shortName?: string) => {
    const show = (e: React.MouseEvent | React.FocusEvent) => {
      const el = e.currentTarget as HTMLElement, box = el.closest(".di-viz__plot")!.getBoundingClientRect(), me = el.getBoundingClientRect();
      setTip({ x: Math.min(Math.max(me.left - box.left + me.width / 2, 150), box.width - 150), y: me.top - box.top - 4, title: r.group ? `${r.group} · ${r.name}` : r.name,
               rows: [...r.segs.map((s): [string, string] => [s.label, fmt(s.value)]), ...(r.note ? [[r.note, ""] as [string, string]] : [])] });
    };
    const name = r.href && !r.group ? <a href={r.href}>{r.name}</a> : r.name;
    return <div key={r.name} role="listitem" tabIndex={0} className={`di-viz__hrow${shortName ? " home-viz__subrow" : ""}`} onMouseMove={show} onMouseLeave={() => setTip(null)} onFocus={show} onBlur={() => setTip(null)}>
      <span className="di-viz__hname small" title={r.name}>{shortName ?? name}</span>
      <span className="di-viz__htrack">{r.segs.filter((s) => s.value > 0).map((s) =>
        <span key={s.key} className={`di-viz__hbar ${s.cls}`} style={{ width: `${(100 * s.value) / top}%` }} />)}
        {mark !== undefined && mark < top && <i className="home-viz__mark" style={{ left: `${(100 * mark) / top}%` }} aria-hidden="true" />}</span>
      <span className={`di-viz__hval small${r.tone === "bad" ? " home-viz__bad" : ""}`}>{r.href ? <a className="home-num" href={r.href} title="Open the detail">{r.value}</a> : r.value}</span>
    </div>;
  };
  return (
    <div className="di-viz__plot" onMouseLeave={() => setTip(null)}>
      {filtering && <div className="home-tbl__tools home-viz__tools" onMouseEnter={() => setTip(null)} onFocus={() => setTip(null)}>
        {full.popup && (allUnits.length > 1 || grouped) && <label className={`home-tbl__field${fu ? " home-tbl__field--on" : ""}`}>{unitLabel}
          <select value={fu} onChange={(e) => setFu(e.target.value)}><option value="">All ({allUnits.length})</option>
            {allUnits.map((u) => <option key={u} value={u}>{u}</option>)}</select></label>}
        {hasSections && <span className="home-viz__expand">
          <button type="button" className="link small" onClick={() => { setOpenSec({}); setAllOpen(true); }}>Expand all</button>
          <span className="home-viz__pipe" aria-hidden="true">|</span>
          <button type="button" className="link small" onClick={() => { setOpenSec({}); setAllOpen(false); }}>Collapse all</button></span>}
        {(fu || chosen) && <button type="button" className="btn small" onClick={() => { setFu(""); setFp({}); setFs({}); }}>Clear filters</button>}
      </div>}
      {!rows.length && <p className="muted small">No bar matches these filters.</p>}
      <div className="home-viz__bars home-viz__blocks" role="list" aria-label={label}>
        {blocks.map((b) => {
          const g = b.rows[0].group, u = b.key;
          // the block's own drop-downs: its quarters, and the sprints of the chosen quarter
          const qs = [...new Set(b.rows.map((r) => r.period).filter((x): x is string => !!x))];
          const ss = [...new Set(b.rows.filter((r) => r.sprint && (!fp[u] || r.period === fp[u])).map((r) => r.sprint!))];
          const shown = inBlock(u, b.rows), picked = !!(fp[u] || fs[u]);
          return <div key={b.key} className={`home-viz__unit${b.rows[0].total ? " home-viz__unit--total" : ""}${g ? " home-viz__unit--group" : ""}`}>
            {g && b.rows[0].total && <div className="home-viz__group small">{g}</div>}
            {g && !b.rows[0].total && (() => {
              const pk = `\u0001${u}`, top_ = b === blocks.find((x) => !x.rows[0].total);
              const po = openSec[pk] ?? (picked || fu ? true : allOpen ?? (top_ || allUnits.length === 1));
              return <button type="button" className="home-viz__group home-viz__grouptog small" aria-expanded={po} onClick={() => setOpenSec({ ...openSec, [pk]: !po })}>
                <span aria-hidden="true">{po ? "▾" : "▸"}</span> {g}</button>;
            })()}
            {g && !b.rows[0].total && b.rows[0].href && (() => {
              return <a className="home-viz__grouplink small" href={b.rows[0].href} title={`Open ${g}`}>Open ↗</a>;
            })()}
            {g && !b.rows[0].total && !(openSec[`\u0001${u}`] ?? (picked || fu ? true : allOpen ?? (b === blocks.find((x) => !x.rows[0].total) || allUnits.length === 1))) ? null : <>
            {g && (qs.length > 0 || ss.length > 0) && <div className="home-viz__blockf" role="group" aria-label={`Narrow ${g}`} onMouseEnter={() => setTip(null)} onFocus={() => setTip(null)}>
              {qs.length > 0 && <label className={`home-viz__mini${fp[u] ? " is-on" : ""}`}>{periodLabel}
                <select value={fp[u] ?? ""} onChange={(e) => { setFp({ ...fp, [u]: e.target.value }); setFs({ ...fs, [u]: "" }); }}>
                  <option value="">All ({qs.length})</option>{qs.map((x) => <option key={x} value={x}>{x}</option>)}</select></label>}
              {ss.length > 0 && <label className={`home-viz__mini${fs[u] ? " is-on" : ""}`}>Sprint
                <select value={fs[u] ?? ""} onChange={(e) => setFs({ ...fs, [u]: e.target.value })}>
                  <option value="">All ({ss.length})</option>{ss.map((x) => <option key={x} value={x}>{x}</option>)}</select></label>}
              {picked && <button type="button" className="link small" onClick={() => { setFp({ ...fp, [u]: "" }); setFs({ ...fs, [u]: "" }); }}>Clear</button>}
            </div>}
            {!shown.length && <p className="muted small">Nothing for this choice.</p>}
            {shown.filter((r) => !r.section).map((r) => line(r))}
            {[...new Set(shown.filter((r) => r.section).map((r) => r.section!))].map((sec) => {
              const k = `${b.key}|${sec}`, open = isOpen(k, sec, b === blocks.find((x) => !x.rows[0].total), picked), rs = shown.filter((r) => r.section === sec);
              const n = new Set(rs.map((r) => r.sprint).filter(Boolean)).size, live = rs.find((r) => r.sprint && r.name.includes(" ●"))?.sprint;
              return <div key={k} className={`home-viz__sec${open ? " is-open" : ""}`}>
                <button type="button" className="home-viz__sectog small" aria-expanded={open} onClick={() => setOpenSec({ ...openSec, [k]: !open })}>
                  <span aria-hidden="true">{open ? "▾" : "▸"}</span> {sec} <span className="muted">· {n ? plural(n, "sprint") : "no sprint figures"}{live ? `, ${live} running` : ""}</span></button>
                {open && <>
                  {rs.filter((r) => !r.sprint).map((r) => line(r))}
                  {[...new Set(rs.filter((r) => r.sprint).map((r) => r.sprint!))].map((sp) => {
                    const sr = rs.filter((r) => r.sprint === sp), run = sr.some((r) => r.name.includes(" ●"));
                    if (sr.length === 1 && !sr[0].name.includes(": ")) return line(sr[0], `${sp}${run ? " · running" : ""}`);
                    return <div key={sp} className="home-viz__sprint">
                      <div className="home-viz__sprinthead small">{sp}{run && <span className="home-viz__live">running</span>}</div>
                      {sr.map((r) => line(r, r.name.slice(r.name.indexOf(": ") + 2)))}
                    </div>;
                  })}
                </>}
              </div>;
            })}
            </>}
          </div>;
        })}
      </div>
      {older && <p className="home-viz__more small">The card shows the last 3 quarters and 3 sprints; <button type="button" className="link" onClick={full.open}>older ones in Full view</button>.</p>}
      {units.length > 1 && <p className="home-viz__more small">
        {rows.some((r) => r.rank !== undefined) ? (full.popup ? `All ${units.length}, the latest first.` : `The latest ${keep.size} of ${units.length}.`) : ""}
        {hidden > 0 && <> <button type="button" className="link" onClick={full.open}>+ {hidden} more in Full view</button></>}</p>}
      <Tooltip tip={tip} />
    </div>
  );
}

/** A figure that opens its detail: a page of the project, or else the card's full view. */
function Num({ to, open, children, tone }: { to?: string; children: ReactNode; tone?: "bad";
  /** A view to open on the page: "deviation" opens Plan, Estimation, Deviation report, items over their estimate. */ open?: string }) {
  const full = useContext(FullView);
  return to ? <a className={`home-num${tone === "bad" ? " home-viz__bad" : ""}`} href={to} title="Open the detail"
    onClick={() => { if (open) sessionStorage.setItem("di.plan.open", open); }}>{children}</a>
    : <button type="button" className="home-num" title="Show every project" onClick={full.open}>{children}</button>;
}

/** A count line as coloured chips: the lead says what is counted, each chip one state (zero chips fade). */
function Chips({ lead, items }: { lead: ReactNode; items: { n: number; label: string; tone: "good" | "warn" | "bad" | "info" | "none"; to?: string;
  /** Opens a list on the page (test cases, bugs) instead of a link. */ onClick?: () => void; /** Shown in place of n (a share). */ text?: string }[] }) {
  return <span className="home-pills"><span className="home-pills__lead">{lead}</span>
    {items.map((c) => <span key={c.label} className={`home-pill home-pill--${c.tone}${c.n ? "" : " home-pill--zero"}`}>
      <i aria-hidden="true" />{c.onClick ? <button type="button" className="home-num" onClick={c.onClick} title="Show the list">{c.text ?? c.n}</button>
        : <Num to={c.to}>{c.text ?? c.n}</Num>} {c.label}</span>)}</span>;
}

function Tile({ label, value, note, tone, to }: { label: string; value: string; note?: string; tone?: "good" | "warn" | "bad";
  /** Where the figure is detailed: a page of the project, or the card below (#home-card-N). */ to?: string }) {
  return <div className={`di-tile home-tile${tone ? ` home-tile--${tone}` : ""}`}>
    <div className="di-tile__label small">{label}</div><div className="di-tile__value">{to ? <a className="home-num" href={to} title="Open the detail"
      onClick={(e) => { if (to.startsWith("#home-card-")) { e.preventDefault(); document.getElementById(to.slice(1))?.scrollIntoView({ behavior: "smooth", block: "start" }); } }}>{value}</a> : value}</div>{note && <div className="muted small">{note}</div>}</div>;
}

/** A figure in a table cell: a number, a share, hours or a count. */
const isFigure = (c: ReactNode) => typeof c === "number" || (typeof c === "string" && /^[+]?[\d.,]+( h|%)?( \(.*\))?$/.test(c.trim()));

/** The colour of a figure in a table: by its column (failures red, successes green) or its value (past 100% red, 100% green). */
const GOOD_COL = /passed|succeeded|approved|completed|finished$/i, BAD_COL = /failed|rolled back|blocked|at risk|critical|high|rejected|without an estimate/i;
function cellTone(head: string, c: ReactNode): string {
  const t = typeof c === "number" ? String(c) : typeof c === "string" ? c : "";
  const n = parseFloat(t.replace(/[^\d.-]/g, ""));
  if (/%/.test(t) && !Number.isNaN(n)) return n > 100 ? "bad" : n === 100 && !BAD_COL.test(head) ? "good" : BAD_COL.test(head) && n > 0 ? "bad" : "";
  if (/^(failed|rolled_back|rolled back|rejected|blocked)$/i.test(t)) return "bad";
  if (/^(succeeded|passed|approved|done|closed|completed)$/i.test(t)) return "good";
  if (/^(active|running|in progress|in_progress)$/i.test(t)) return "info";
  if (!Number.isNaN(n) && n > 0 && t.trim() === String(n)) return BAD_COL.test(head) ? "bad" : GOOD_COL.test(head) ? "good" : "";
  return "";
}
const FILTER_COL = /^(project|quarter|sprint|environment|status|state|result|priority|kind|section|last result|last status|latest result)$/i;
const textOf = (c: ReactNode): string => (typeof c === "string" || typeof c === "number" ? String(c) : "");
const numOf = (c: ReactNode): number => { const n = parseFloat(textOf(c).replace(/[^\d.-]/g, "")); return Number.isNaN(n) ? -Infinity : n; };

/**
 * The table of a card: search, sort by any column, rows in sections (a project's environments, a quarter's sprints), figures in colour
 * (with a small bar behind each share). hrefs: for each row, the page that details it; its figures (not 0) link there.
 */
function Table({ head, rows, hrefs, groups }: { head: string[]; rows: ReactNode[][]; hrefs?: (string | undefined)[];
  /** The section of each row; a header row starts each section. */ groups?: (string | undefined)[] }) {
  const [q, setQ] = useState("");
  const [sortBy, setSortBy] = useState(-1);
  const [desc, setDesc] = useState(true);
  const [sections, setSections] = useState(true);
  const [pick, setPick] = useState<Record<number, string>>({});
  // A drop-down for each column that names something (project, quarter, sprint, environment, state) with two or more values.
  const filters = head.map((h, j) => ({ h, j, values: FILTER_COL.test(h) && rows.every((r) => typeof r[j] === "string" || typeof r[j] === "number")
    ? [...new Set(rows.map((r) => textOf(r[j])).filter((v) => v && v !== "–"))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true })) : [] }))
    .filter((f) => (f.values.length > 1 || (f.values.length === 1 && /^(project|quarter|sprint)$/i.test(f.h))) && f.values.length <= 200);
  let idx = rows.map((_, i) => i).filter((i) => filters.every((f) => !pick[f.j] || textOf(rows[i][f.j]) === pick[f.j]))
    .filter((i) => !q.trim() || [...rows[i].map(textOf), groups?.[i] ?? ""].join(" ").toLowerCase().includes(q.trim().toLowerCase()));
  if (sortBy >= 0) idx = [...idx].sort((a, b) => {
    const x = numOf(rows[a][sortBy]), y = numOf(rows[b][sortBy]);
    const v = x !== -Infinity || y !== -Infinity ? x - y : textOf(rows[a][sortBy]).localeCompare(textOf(rows[b][sortBy]));
    return desc ? -v : v;
  });
  const grouped = !!groups && sections && sortBy < 0;
  const count = (g: string | undefined) => idx.filter((i) => groups?.[i] === g).length;
  // sections: the first open at first, the others closed; a search or a filter opens them all
  const [secOpen, setSecOpen] = useState<Record<string, boolean>>({});
  const [secAll, setSecAll] = useState<boolean | null>(null);
  const firstSec = groups?.[idx[0]];
  const narrowed = !!q.trim() || Object.values(pick).some(Boolean);
  const isOpen = (g: string | undefined) => !grouped || g === undefined || (secOpen[g] ?? (narrowed ? true : secAll ?? g === firstSec));
  return (
    <div className="home-tbl">
      <div className="home-tbl__tools">
        {filters.map((f) => <label key={f.j} className={`home-tbl__field${pick[f.j] ? " home-tbl__field--on" : ""}`}>{f.h}
          <select value={pick[f.j] ?? ""} onChange={(e) => setPick({ ...pick, [f.j]: e.target.value })}>
            <option value="">All ({f.values.length})</option>
            {f.values.map((v) => <option key={v} value={v}>{v.replace(/_/g, " ")}</option>)}
          </select>
        </label>)}
        {Object.values(pick).some(Boolean) && <button type="button" className="btn small" onClick={() => setPick({})}>Clear filters</button>}
        <input type="search" className="home-tbl__search" placeholder="Search the rows" aria-label="Search the rows" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="home-tbl__field">Sort by
          <select value={sortBy} onChange={(e) => setSortBy(Number(e.target.value))}>
            <option value={-1}>As listed</option>
            {head.map((h, j) => <option key={h} value={j}>{h}</option>)}
          </select>
        </label>
        {sortBy >= 0 && <label className="home-tbl__field">Order
          <select value={desc ? "desc" : "asc"} onChange={(e) => setDesc(e.target.value === "desc")}>
            <option value="desc">Highest first</option><option value="asc">Lowest first</option>
          </select>
        </label>}
        {groups && <label className="home-tbl__check"><input type="checkbox" checked={sections} onChange={(e) => setSections(e.target.checked)} disabled={sortBy >= 0} /> In sections</label>}
        {grouped && <span className="home-viz__expand">
          <button type="button" className="link small" onClick={() => { setSecOpen({}); setSecAll(true); }}>Expand all</button>
          <span className="home-viz__pipe" aria-hidden="true">|</span>
          <button type="button" className="link small" onClick={() => { setSecOpen({}); setSecAll(false); }}>Collapse all</button></span>}
        <span className="muted small">{idx.length} of {rows.length} rows</span>
      </div>
      <table className="small home-tbl__table"><thead><tr>{head.map((h, j) => <th key={h} aria-sort={sortBy === j ? (desc ? "descending" : "ascending") : undefined}
        onClick={() => { if (sortBy === j) setDesc(!desc); else { setSortBy(j); setDesc(true); } }} title="Sort by this column">{h}{sortBy === j ? (desc ? " ▾" : " ▴") : ""}</th>)}</tr></thead>
        <tbody>{idx.map((i, k) => {
          const g = groups?.[i];
          const head_ = grouped && g !== undefined && g !== groups?.[idx[k - 1]]
            ? <tr key={`s-${g}-${i}`} className="home-tbl__sec"><td colSpan={head.length}>
                <button type="button" className="home-tbl__sectog" aria-expanded={isOpen(g)} onClick={() => setSecOpen({ ...secOpen, [g]: !isOpen(g) })}>
                  <span aria-hidden="true">{isOpen(g) ? "▾" : "▸"}</span> {g} <span className="muted">· {count(g)} {count(g) === 1 ? "row" : "rows"}</span></button></td></tr> : null;
          if (!isOpen(g)) return [head_];
          return [head_, <tr key={i} className={grouped && g !== undefined ? "home-tbl__inrow" : undefined}>{rows[i].map((c, j) => {
            const tone = j > 0 ? cellTone(head[j], c) : "";
            const share = typeof c === "string" && /^\d+(\.\d+)?%$/.test(c.trim()) ? Math.min(100, parseFloat(c)) : null;
            const body = j > 0 && hrefs?.[i] && isFigure(c) && c !== 0 && c !== "0" ? <a className="home-num" href={hrefs[i]} title="Open the detail">{c}</a> : c;
            return <td key={j} className={`${tone ? `home-tbl__${tone}` : ""}${share !== null ? " home-tbl__pct" : ""}`}
              style={share !== null ? ({ "--w": `${share}%` } as React.CSSProperties) : undefined}>
              {tone === "info" || (tone && typeof c === "string" && !/[\d]/.test(c)) ? <span className={`home-chip home-chip--${tone}`}>{body}</span> : body}</td>;
          })}</tr>];
        })}</tbody></table>
      {!idx.length && <p className="muted small">No row matches{q.trim() ? ` “${q.trim()}”` : " these filters"}.</p>}
    </div>
  );
}

const Empty = ({ children }: { children: ReactNode }) => <p className="muted small">{children}</p>;

const STAGE: Record<string, string> = { "1": "define", "2": "plan", "3": "deliver", "4": "deliver", "5": "deliver", "6": "test", "7": "release", "8": "document" };

/**
 * A chart card of the home page: a numbered stage of the project's life above the title, the chart, and a button that opens the
 * figures as a table in a popup, at full width.
 */
function HomeCard({ kicker, title, headline, sub, table, children }: { kicker: string; title: string;
  /** What the chart says, in one plain sentence. */ headline?: ReactNode;
  /** How to read the chart. */ sub?: string; table: ReactNode; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [asTable, setAsTable] = useState(false);
  const [no, ...rest] = kicker.split(" · ");
  const stage = STAGE[no] ?? "deliver";
  const show = () => { setOpen(true); setAsTable(false); requestAnimationFrame(() => ref.current?.showModal()); };
  return (
    <section id={`home-card-${no}`} className={`home-card home-card--${stage} di-viz`}>
      <header className="home-card__head">
        <div>
          <p className="home-card__kicker"><span className="home-card__no">{no}</span>{rest.join(" · ")}</p>
          <h3 className="home-card__title">{title}</h3>
        </div>
        <button type="button" className="home-card__table" title="Open the chart and its figures in a larger view" aria-haspopup="dialog"
          onClick={show}>
          <span aria-hidden="true">⤢</span> Full view</button>
      </header>
      {headline && <p className="home-card__headline"><FullView.Provider value={{ popup: false, open: show }}>{headline}</FullView.Provider></p>}
      {sub && <p className="home-card__sub">{sub}</p>}
      <div className="home-card__body"><FullView.Provider value={{ popup: false, open: show }}>{children}</FullView.Provider></div>
      {open && <dialog ref={ref} className="home-table" aria-label={`${title}: table`} onClose={() => setOpen(false)}
        onClick={(e) => { if (e.target === ref.current) ref.current?.close(); }}>
        <header className="home-table__head">
          <div><p className="home-card__kicker"><span className="home-card__no">{no}</span>{rest.join(" · ")}</p><h2>{title}</h2>{sub && <p className="muted small">{sub}</p>}</div>
          <div className="home-table__tools">
            <div className="as-seg home-seg" role="tablist" aria-label="Show as">
              <button type="button" role="tab" aria-selected={!asTable} className={!asTable ? "is-on" : ""} onClick={() => setAsTable(false)}>Chart</button>
              <button type="button" role="tab" aria-selected={asTable} className={asTable ? "is-on" : ""} onClick={() => setAsTable(true)}>Table</button>
            </div>
            <button type="button" className="secondary" onClick={() => ref.current?.close()}>Close</button>
          </div>
        </header>
        {headline && <p className="home-card__headline home-table__headline"><FullView.Provider value={{ popup: true, open: show }}>{headline}</FullView.Provider></p>}
        {asTable ? <div className="table-wrap home-table__body">{table}</div> : <div className={`home-table__body home-table__chart home-card--${stage}`}><FullView.Provider value={{ popup: true, open: show }}>{children}</FullView.Provider></div>}
      </dialog>}
    </section>
  );
}

/** Opens one work item on its project's Work page: the page finds it and opens its detail (effort, estimate, reasons). */
export const openItem = (item: { id: string; key: string }) => sessionStorage.setItem("di.work.open", JSON.stringify({ id: item.id, key: item.key }));

/** One view of a list popup: a tab with its rows. */
type ListView = { key: string; label: string; rows: ReactNode[][] };

/** The records behind a figure, in a popup: tabs of rows (each row links to its record), at full width. */
function ListDialog({ no, kicker, title, sub, head, views, start, onClose }: { no: string; kicker: string; title: string; sub: string; head: string[];
  views: ListView[]; start: string; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [on, setOn] = useState(views.some((v) => v.key === start) ? start : views[0]?.key);
  useEffect(() => { ref.current?.showModal(); }, []);
  const v = views.find((x) => x.key === on) ?? views[0];
  return (
    <dialog ref={ref} className="home-table" aria-label={title} onClose={onClose} onClick={(e) => { if (e.target === ref.current) ref.current?.close(); }}>
      <header className="home-table__head">
        <div><p className="home-card__kicker"><span className="home-card__no">{no}</span>{kicker}</p><h2>{title}</h2><p className="muted small">{sub}</p></div>
        <div className="home-table__tools">
          {views.length > 1 && <div className="as-seg home-seg" role="tablist" aria-label="Show">
            {views.map((x) => <button key={x.key} type="button" role="tab" aria-selected={x.key === on} className={x.key === on ? "is-on" : ""} onClick={() => setOn(x.key)}>{x.label} ({x.rows.length})</button>)}
          </div>}
          <button type="button" className="secondary" onClick={() => ref.current?.close()}>Close</button>
        </div>
      </header>
      <div className="table-wrap home-table__body">
        {v && v.rows.length ? <table className="small home-over__table"><thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
          <tbody>{v.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody></table> : <p className="muted">Nothing here.</p>}
      </div>
    </dialog>
  );
}

/** A link that opens one work item on its project's Work page. */
const ItemLink = ({ p, item, children, bad }: { p: HomeProject; item: { id: string; key: string }; children?: ReactNode; bad?: boolean }) =>
  <a className={`home-num${bad ? " home-viz__bad" : ""}`} href={`#ws-${p.id}/delivery/work`} onClick={() => openItem(item)} title="Open the item">{children ?? item.key}</a>;

const RESULT: Record<string, string> = { passed: "✓ Passed", failed: "✕ Failed", blocked: "! Blocked", skipped: "Skipped", not_run: "Not run yet" };

/** Figures of a scope: the whole project, one quarter or one sprint. */
type Scope = Pick<HomePeriod, "items" | "open" | "blocked" | "at_risk" | "blocked_share" | "risk_share" | "effort" | "deployments" | "qa" | "unestimated" | "overrun">;
/** A block of the cards: a project, or a quarter or sprint of the chosen project. */
type Unit = { key: string; name: string; p: HomeProject; scope: Scope; period?: HomePeriod; uat?: Record<string, number> };
type Picked = { p: HomeProject; d: NonNullable<HomeProject["delivery"]>; q: HomePeriod | null; s: HomePeriod | null; scope: Scope };

const byStartDesc = (a: HomePeriod, b: HomePeriod) => (b.starts_on ?? "").localeCompare(a.starts_on ?? "");
const uniq = (xs: string[]) => [...new Set(xs)];

/**
 * The home page charts: the state of Requirement Intelligence, Delivery Intelligence and the Documentation Pipeline across the projects
 * this person may see, narrowed by project, quarter and sprint. Read from GET /api/organisation/delivery/home (fixed rules, no model);
 * every chart can be shown as a table. Quarter and sprint follow the project: they are chosen once a project is, from that project's own.
 */
export function HomeFigures() {
  const { data, error } = useLoad(() => di.home(), []);
  const [only, setOnly] = useState("");
  const [quarter, setQuarter] = useState("");       // "" all, "running", or a quarter's name
  const [sprint, setSprint] = useState("");         // "" all, "running", or a sprint's name
  /** The list popup open: what and which tab. */
  const [list, setList] = useState<null | { what: "over" | "tests" | "bugs"; start: string }>(null);
  if (error) return <div className="notice notice--error">{error}</div>;
  if (!data) return <p className="muted small">Loading the figures…</p>;
  if (!data.projects.length) return null;

  const projects = only ? data.projects.filter((p) => p.id === only) : data.projects;
  const all = projects.flatMap((p) => p.delivery?.periods ?? []);
  const quarters = uniq(all.filter((x) => x.kind === "quarter").sort(byStartDesc).map((x) => x.name));
  const quarterIds = new Set(all.filter((x) => x.kind === "quarter" && (quarter === "running" ? x.running : x.name === quarter)).map((x) => x.id));
  const sprints = uniq(all.filter((x) => x.kind === "sprint" && (!quarter || (x.parent_id !== null && quarterIds.has(x.parent_id)))).sort(byStartDesc).map((x) => x.name));

  // per project: the chosen quarter and sprint, and the scope the tiles and charts show (the most precise of them, else the whole project)
  const picked: Picked[] = projects.flatMap((p) => {
    const d = p.delivery;
    if (!d) return [];
    const find = (kind: string, choice: string, parent?: string) => !choice ? null
      : d.periods.find((x) => x.kind === kind && (choice === "running" ? x.running : x.name === choice) && (!parent || x.parent_id === parent)) ?? undefined;
    const q = find("quarter", quarter);
    const s = find("sprint", sprint, q?.id);
    if (q === undefined || s === undefined) return [];                // the project has no such quarter or sprint
    return [{ p, d, q, s, scope: s ?? q ?? d }];
  });
  const dropped = projects.filter((p) => p.delivery).length - picked.length;
  // how the cards split: by project (every project), by quarter (one project, all quarters), by sprint (one quarter, all sprints), or one sprint
  const by: "project" | "quarter" | "sprint" | "one" = !only ? "project" : sprint ? "one" : quarter ? "sprint" : "quarter";
  const one = picked[0];
  const runningFirst = (xs: HomePeriod[]) => [...xs].sort((a, b) => Number(b.running) - Number(a.running) || byStartDesc(a, b));
  const today = data.as_of.slice(0, 10);
  const begun = (x: HomePeriod) => !x.starts_on || x.starts_on <= today;
  /** The running period, then the latest begun, then the nearest to come: a card keeps the first 3. */
  const recent = (xs: HomePeriod[]) => [...xs].sort((a, b) => Number(b.running) - Number(a.running) || Number(begun(b)) - Number(begun(a))
    || (begun(a) ? byStartDesc(a, b) : -byStartDesc(a, b)));
  const LAST = 3;
  /** Projects on the cards: the latest first (a running sprint or quarter, then the latest period or run); the full view shows all. */
  const lastOf = (p: HomeProject) => [...(p.delivery?.periods ?? []).filter(begun).map((x) => x.starts_on ?? ""), ...Object.values(p.latest_run ?? {}).map((r) => r?.at?.slice(0, 10) ?? "")]
    .reduce((a, b) => (b > a ? b : a), "");
  const fresh = new Map([...data.projects].sort((a, b) => Number(!!(b.delivery?.sprint || b.delivery?.quarter)) - Number(!!(a.delivery?.sprint || a.delivery?.quarter))
    || lastOf(b).localeCompare(lastOf(a))).map((p, i) => [p.id, i]));
  const label = (x: HomePeriod) => `${x.name}${x.running ? " · running" : ""}`;
  /** The blocks of the cards: projects, or the quarters or sprints of the chosen project. */
  const units: Unit[] = by === "project" ? picked.map((x) => ({ key: x.p.id, name: x.p.name, p: x.p, scope: x.scope, uat: x.d.qa.uat }))
    : !one ? []
    : by === "quarter" ? recent(one.d.periods.filter((x) => x.kind === "quarter")).map((x) => ({ key: x.id, name: label(x), p: one.p, scope: x, period: x }))
    : by === "sprint" ? runningFirst(one.d.periods.filter((x) => x.kind === "sprint" && x.parent_id === one.q?.id)).map((x) => ({ key: x.id, name: label(x), p: one.p, scope: x, period: x }))
    : one.s ? [{ key: one.s.id, name: label(one.s), p: one.p, scope: one.s, period: one.s }] : [];
  const unitHead = { project: "Project", quarter: "Quarter", sprint: "Sprint", one: "Sprint" }[by];
  const totalName = { project: "All projects", quarter: "Whole project", sprint: "Whole quarter", one: "" }[by];
  /** Projects are ordered by the attention they need; quarters and sprints keep their order (the running one first). */
  const rk = (v: number) => (by === "project" ? v : undefined);
  const scopeName = sprint ? (sprint === "running" ? "the running sprint" : sprint) : quarter ? (quarter === "running" ? "the running quarter" : quarter) : "";
  const inScope = scopeName ? ` in ${scopeName}` : "";

  const open = sum(picked.map((x) => x.scope.open));
  const blocked = sum(picked.map((x) => x.scope.blocked)), late = sum(picked.map((x) => x.scope.at_risk));
  const dep = (k: "succeeded" | "failed" | "rolled_back") => sum(picked.map((x) => x.scope.deployments[k]));
  const ran = dep("succeeded") + dep("failed") + dep("rolled_back");
  const est = sum(picked.map((x) => x.scope.effort.estimate_h)), spent = sum(picked.map((x) => x.scope.effort.spent_h));
  const share = (n: number, of: number) => (of ? n / of : null);
  const tone = (v: number | null, warn: number, bad: number) => (v === null ? undefined : v >= bad ? "bad" : v >= warn ? "warn" : "good");
  const runs = (k: "requirements" | "documentation") => Object.fromEntries(RUN.map((s) => [s.key, sum(projects.map((p) => p.runs[k]?.[s.key] ?? 0))]));
  const deliv = projects.filter((p) => p.delivery);
  const health = Object.fromEntries(HEALTH.map((h) => [h.key, deliv.filter((p) => (p.delivery!.forecast ?? "none") === h.key).length]));
  const envs = new Map<string, Record<string, number>>();
  for (const x of picked) for (const e of x.scope.deployments.environments) {
    const t = envs.get(e.environment) ?? { succeeded: 0, failed: 0, rolled_back: 0 };
    for (const k of ["succeeded", "failed", "rolled_back"] as const) t[k] += e[k];
    envs.set(e.environment, t);
  }
  const link = (p: HomeProject, tab = "overview") => `#ws-${p.id}/delivery/${tab}`;
  const stack = (keys: typeof RUN, counts: Record<string, number>) => keys.map((k) => ({ ...k, value: counts[k.key] ?? 0 }));
  const progress = (p: HomeProject, x: HomePeriod, as: "project" | "period" | { group: string }): BarRow => ({
    ...(as === "project" ? { name: p.name, rank: x.estimate_h > 0 ? x.progress ?? 0 : 2 } : as === "period" ? { name: label(x) } : { group: as.group, name: label(x), period: x.name }), href: link(p, "plan"),
    segs: [{ key: "done", label: "% of the estimate finished", value: Math.round((x.progress ?? 0) * 100), cls: "di-viz__s1" }], value: pct(x.progress),
    note: `${x.name}: ${fmt(x.done_h)} of ${fmt(x.estimate_h)} h${x.days_left !== null ? `, ${x.days_left} days left` : x.status === "closed" ? ", closed" : ""}` });
  // quarter card: the chosen quarter, else the running one; sprint card: the chosen sprint, else every sprint of the chosen quarter, else the running sprint
  // by project: each project's running quarter and sprint; by quarter: every quarter, and every sprint under its quarter;
  // by sprint: the chosen quarter and its sprints; one: the chosen quarter and sprint
  type PRow = { x: Picked; q: HomePeriod; group?: string; cut?: boolean };
  // by project: every quarter of each project, and the sprints of its running quarter (else its running sprint), each project a block
  const qList: PRow[] = by === "project" ? picked.flatMap((x) => recent(x.d.periods.filter((y) => y.kind === "quarter")).map((q, i) => ({ x, q, group: x.p.name, cut: i >= LAST })))
    : !one ? [] : by === "quarter" ? units.map((u) => ({ x: one, q: u.period! })) : one.q ? [{ x: one, q: one.q }] : [];
  const sList: PRow[] = by === "project" ? picked.flatMap((x) => {
      const inQ = x.d.quarter ? recent(x.d.periods.filter((y) => y.kind === "sprint" && y.parent_id === x.d.quarter!.id)) : [];
      return (inQ.length ? inQ : x.d.sprint ? [x.d.sprint] : []).map((q, i) => ({ x, q, group: x.p.name, cut: i >= LAST }));
    })
    : !one ? [] : by === "quarter" ? units.flatMap((u) => recent(one.d.periods.filter((y) => y.kind === "sprint" && y.parent_id === u.period!.id)).map((q, i): PRow => ({ x: one, q, group: u.name, cut: i >= LAST })))
      .concat(runningFirst(one.d.periods.filter((y) => y.kind === "sprint" && !y.parent_id)).map((q) => ({ x: one, q, group: "Not in a quarter" })))
    : units.map((u) => ({ x: one, q: u.period! }));
  const asOf = (r: PRow) => (r.group ? { group: r.group } : "period" as const);
  /** By project the blocks are ranked by their running period, the one furthest behind first. */
  const ranked = (rows: PRow[]) => rows.map((r) => {
    const b = { ...progress(r.x.p, r.q, asOf(r)), ...(r.cut ? { cut: true } : {}) };
    return by !== "project" ? b : { ...b, rank: fresh.get(r.x.p.id) ?? 0 };
  });
  const running = (rows: PRow[]) => by === "project" ? rows.filter((r) => r.q.running || r.q.id === r.x.d.sprint?.id) : rows;
  /** The total above the quarters or sprints of one project: the whole project or the whole quarter. */
  const scopeTotal = (what: string): BarRow[] => {
    const t = by === "quarter" ? one?.d : by === "sprint" ? one?.q : null;
    if (!t || !t.estimate_h) return [];
    return [{ name: totalName, total: true, value: pct(t.progress), note: `${fmt(t.done_h)} of ${fmt(t.estimate_h)} h of the ${what} finished`,
      segs: [{ key: "done", label: "% of the estimate finished", value: Math.round((t.progress ?? 0) * 100), cls: "di-viz__s1" }] }];
  };
  /** All projects together, by estimate: finished hours / planned hours. */
  const together = (xs: HomePeriod[], what: string): BarRow[] => {
    if (xs.length < 2) return [];
    const e = sum(xs.map((x) => x.estimate_h)), d = sum(xs.map((x) => x.done_h)), v = e ? d / e : null;
    return [{ name: "All projects", total: true, value: pct(v), note: `${fmt(d)} of ${fmt(e)} h of the ${what}s finished`,
      segs: [{ key: "done", label: "% of the estimate finished", value: Math.round((v ?? 0) * 100), cls: "di-viz__s1" }] }];
  };
  const byP = only ? "" : " by project";
  /** With every project shown, each project's block also lists its quarters (the running one first). */
  const qsOf = (p: HomeProject) => (by === "project" ? recent((p.delivery?.periods ?? []).filter((y) => y.kind === "quarter")) : []);
  const spOf = (p: HomeProject, q: HomePeriod) => recent((p.delivery?.periods ?? []).filter((y) => y.kind === "sprint" && y.parent_id === q.id));
  /** A project's quarters as sections: the quarter's own rows (pre ""), then each sprint's that has figures (pre "Sprint 3: "). */
  const perQuarter = (p: HomeProject, group: string, extra: Partial<BarRow>, has: (x: HomePeriod) => boolean,
    make: (x: HomePeriod, pre: string, extra: Partial<BarRow>) => BarRow[]): BarRow[] =>
    qsOf(p).filter((q) => has(q) || spOf(p, q).some(has)).flatMap((q, i) => {
      const at = { ...extra, group, section: label(q), period: q.name, ...(i >= LAST ? { cut: true } : {}) };
      return [...(has(q) ? make(q, "", at) : []), ...spOf(p, q).filter(has).flatMap((x, j) => make(x, `${x.name}${x.running ? " ●" : ""}: `, { ...at, sprint: x.name, ...(j >= LAST ? { cut: true } : {}) }))];
    });
  /** Rows of the tables: per project the whole project, then each quarter and its sprints; else the cards' blocks. */
  type TU = { p: HomeProject; name: string; period: string; sprint: string; scope: Scope };
  const tUnits: TU[] = by === "project" ? units.flatMap((u) => [{ p: u.p, name: u.name, period: "Whole project", sprint: "–", scope: u.scope },
      ...qsOf(u.p).flatMap((q) => [{ p: u.p, name: u.name, period: label(q), sprint: "Whole quarter", scope: q as Scope },
        ...spOf(u.p, q).map((x) => ({ p: u.p, name: u.name, period: label(q), sprint: label(x), scope: x as Scope }))])])
    : units.map((u) => ({ p: u.p, name: u.name, period: "", sprint: "", scope: u.scope }));
  const tHead = by === "project" ? [unitHead, "Quarter", "Sprint"] : [unitHead];
  const tCols = (u: TU) => (by === "project" ? [u.name, u.period, u.sprint] : [u.name]);
  const tGroups = by === "project" ? tUnits.map((u) => u.name) : undefined;
  const reset = () => { setQuarter(""); setSprint(""); };

  // what each card says, in one sentence
  /** The page of one project where a figure is detailed; with every project shown, undefined: the number opens the card's full view. */
  const dTo = (tab: string) => (only ? `#ws-${only}/delivery/${tab}` : undefined);
  const runRows = (k: "requirements" | "documentation"): BarRow[] => {
    const has = projects.filter((p) => sum(Object.values(p.runs[k] ?? {})));
    const r = runs(k);
    const n = sum(Object.values(r));
    return [...(has.length > 1 ? [{ name: "All projects", total: true, value: String(n), note: "runs, and each state as a share of them",
      segs: RUN.map((x) => ({ ...x, label: `% ${x.label.replace(/^\W+ /, "").toLowerCase()}`, value: n ? Math.round((100 * (r[x.key] ?? 0)) / n) : 0 })) }] : []),
      ...has.map((p) => { const x = p.runs[k] ?? {}, n = sum(Object.values(x));
        return { name: p.name, href: k === "requirements" ? `#ws-${p.id}/requirements` : `#ws-${p.id}`, value: String(n), rank: fresh.get(p.id) ?? 0,
          note: RUN.map((r) => `${x[r.key] ?? 0} ${r.label.replace(/^\W+ /, "").toLowerCase()}`).join(", "),
          segs: RUN.map((r) => ({ ...r, label: `% ${r.label.replace(/^\W+ /, "").toLowerCase()}`, value: n ? Math.round((100 * (x[r.key] ?? 0)) / n) : 0 })) }; })];
  };
  const runLine = (k: "requirements" | "documentation", what: string, runTo: string | undefined) => {
    const r = runs(k), n = sum(Object.values(r));
    return n ? <Chips lead={<>{plural(n, what)}</>} items={[
      { n: r.waiting, label: "waiting for a person", tone: "warn", to: runTo }, { n: r.running, label: "running", tone: "info", to: runTo },
      { n: r.failed, label: "failed", tone: "bad", to: runTo }, { n: r.completed, label: "completed", tone: "good", to: runTo }]} />
      : <>No {what}s yet.</>;
  };
  const behind = (all: { name: string; x: HomePeriod }[], what: string, to = dTo("plan")) => {
    const rows = all.filter((r) => r.x.estimate_h > 0 && r.x.status !== "closed");      // only periods with estimated work still to finish
    if (!rows.length) return all.length ? <>Every {what} here is closed or has no estimated work.</> : null;
    const low = [...rows].sort((a, b) => (a.x.progress ?? 0) - (b.x.progress ?? 0))[0];
    const days = low.x.days_left !== null ? [{ n: low.x.days_left, text: plural(low.x.days_left, "day"), label: "left", tone: (low.x.days_left <= 3 ? "warn" : "info") as "warn" | "info" }] : [];
    const figures = [
      { n: low.x.done_h, text: `${fmt(low.x.done_h)} h`, label: "finished", tone: "good" as const, to },
      { n: low.x.estimate_h, text: `${fmt(low.x.estimate_h)} h`, label: "estimated", tone: "none" as const, to }, ...days];
    return rows.length === 1 ? <Chips lead={<><Num to={to}>{pct(low.x.progress)}</Num> of the {what}'s planned work finished</>} items={figures} />
      : <Chips lead={<>Furthest behind: <Num to={to}>{low.name}</Num>, {pct(low.x.progress)} finished</>} items={figures} />;
  };
  const tests = Object.fromEntries(TESTS.map((t) => [t.key, sum(picked.map((x) => x.scope.qa.tests[t.key as keyof HomeScope["qa"]["tests"]]))]));
  const bugs = Object.fromEntries(BUGS.map((b) => [b.key, sum(picked.map((x) => x.scope.qa.open_bugs[b.key as keyof HomeScope["qa"]["open_bugs"]]))]));
  const runTests = tests.passed + tests.failed, allTests = sum(Object.values(tests)), allBugs = sum(Object.values(bugs));
  const uat = { approved: 0, pending: 0, rejected: 0 };
  if (!quarter && !sprint) for (const x of picked) for (const k of ["approved", "pending", "rejected"] as const) uat[k] += x.d.qa.uat?.[k] ?? 0;

  // effort as a share of the estimate, so projects of any size compare; past 100% the work costs more than estimated
  const effortRow = (name: string, e: HomeScope["effort"], extra: Partial<BarRow>, unest = 0, ov?: HomeScope["overrun"]): BarRow => {
    const of = (h: number) => (e.estimate_h ? Math.round((100 * h) / e.estimate_h) : 0);
    const total = e.spent_h + e.remaining_h, over = e.estimate_h ? Math.max(0, total - e.estimate_h) : 0;
    // within the estimate: logged, then remaining; what goes past it is red
    const inLogged = Math.min(e.spent_h, e.estimate_h || e.spent_h), inLeft = Math.max(0, Math.min(e.remaining_h, (e.estimate_h || total) - inLogged));
    const why = ov && ov.items ? `; ${ov.items} items over their estimate${ov.unexplained ? `, ${ov.unexplained} without a reason` : ""}` : "";
    return { name, value: e.estimate_h ? `${of(total)}%${over ? ` · +${fmt(over)} h` : ""}` : "–", tone: over > 0 ? "bad" : undefined,
      note: `${fmt(e.spent_h)} h logged + ${fmt(e.remaining_h)} h remaining, of ${fmt(e.estimate_h)} h estimated${unest ? `; ${unest} items without an estimate` : ""}${why}`,
      segs: [{ key: "s", label: "% of the estimate logged", value: of(inLogged), cls: "di-viz__s2" }, { key: "r", label: "% of the estimate remaining", value: of(inLeft), cls: "di-viz__none" },
        ...(over ? [{ key: "o", label: "% past the estimate", value: of(over), cls: "di-viz__bad" }] : [])], ...extra };
  };
  const ovAll = { items: sum(picked.map((x) => x.scope.overrun?.items ?? 0)), hours: sum(picked.map((x) => x.scope.overrun?.hours ?? 0)),
    unexplained: sum(picked.map((x) => x.scope.overrun?.unexplained ?? 0)),
    reasons: Object.entries(picked.flatMap((x) => x.scope.overrun?.reasons ?? []).reduce<Record<string, number>>((a, r) => ({ ...a, [r.reason]: (a[r.reason] ?? 0) + r.count }), {}))
      .sort((a, b) => b[1] - a[1]).map(([reason, count]) => ({ reason, count })), list: [] };
  const effortOver = Math.max(0, spent + sum(picked.map((x) => x.scope.effort.remaining_h)) - est);
  const allEffort = { estimate_h: est, spent_h: spent, remaining_h: sum(picked.map((x) => x.scope.effort.remaining_h)) };
  const effortRows: BarRow[] = [...(units.length > 1 ? [effortRow(totalName, allEffort, { total: true }, sum(picked.map((x) => x.scope.unestimated)), ovAll)] : []),
    ...units.flatMap(({ p, name, scope: c }) => {
      const extra = { href: link(p, "plan"), rank: rk(fresh.get(p.id) ?? 0) };
      if (by !== "project") return [effortRow(name, c.effort, extra, c.unestimated, c.overrun)];
      return [effortRow("Whole project", c.effort, { ...extra, group: name }, c.unestimated, c.overrun),
        ...perQuarter(p, name, extra, (x) => !!(x.effort.estimate_h || x.effort.spent_h),
          (x, pre, at) => [effortRow(pre ? pre.slice(0, -2) : "Whole quarter", x.effort, at, x.unestimated, x.overrun)])];
    })];
  const effortMax = Math.min(300, Math.max(100, ...effortRows.map((r) => sum(r.segs.map((x) => x.value)))));
  const riskPair = (group: string, c: { open: number; blocked: number; at_risk: number; blocked_share: number | null; risk_share: number | null }, extra: Partial<BarRow>, pre = ""): BarRow[] => [
    { group, name: `${pre}Blockers`, value: pct(c.blocked_share), note: `${c.blocked} of ${c.open} open items`, ...extra,
      segs: [{ key: "b", label: "% of open items blocked", value: Math.round((c.blocked_share ?? 0) * 100), cls: "di-viz__s1" }] },
    { group, name: `${pre}At risk`, value: pct(c.risk_share), note: `${c.at_risk} of ${c.open} open items`, ...extra,
      segs: [{ key: "r", label: "% of open items late", value: Math.round((c.risk_share ?? 0) * 100), cls: "di-viz__s2" }] }];
  const riskRows: BarRow[] = [...(units.length > 1 ? riskPair(totalName, { open, blocked, at_risk: late, blocked_share: share(blocked, open), risk_share: share(late, open) }, { total: true }) : []),
    ...units.flatMap(({ p, name, scope: c }) => { const extra = { href: link(p, "plan"), rank: rk(fresh.get(p.id) ?? 0) };
      return [...riskPair(name, c, extra), ...perQuarter(p, name, extra, (x) => x.open > 0, (x, pre, at) => riskPair(name, x, at, pre))]; })];
  // tests as shares of each project's test cases
  const testRow = (name: string, t: Record<string, number>, extra: Partial<BarRow>): BarRow => {
    const n = sum(Object.values(t)), ran = (t.passed ?? 0) + (t.failed ?? 0);
    return { name, value: ran ? pct((t.passed ?? 0) / ran) : "–", note: `${n} test cases; pass rate: passed / (passed + failed)`,
      segs: TESTS.map((k) => ({ ...k, value: n ? Math.round((100 * (t[k.key] ?? 0)) / n) : 0 })), ...extra };
  };
  /** Open bugs of a block, as shares by priority; the figure is how many. */
  const bugRow = (group: string, b: Record<string, number>, extra: Partial<BarRow>): BarRow => {
    const n = sum(Object.values(b));
    return { group, name: "Open bugs", value: String(n), tone: (b.critical ?? 0) + (b.high ?? 0) > 0 ? "bad" : undefined,
      note: BUGS.map((k) => `${b[k.key] ?? 0} ${k.label.toLowerCase()}`).join(", "),
      segs: BUGS.map((k) => ({ ...k, label: `% ${k.label.toLowerCase()}`, value: n ? Math.round((100 * (b[k.key] ?? 0)) / n) : 0 })), ...extra };
  };
  /** UAT sign-offs of a project's releases (whole project only): shares by state; the figure is how many are approved. */
  const uatRow = (group: string, u: Record<string, number> | undefined, extra: Partial<BarRow>): BarRow[] => {
    const n = u ? sum(Object.values(u)) : 0;
    if (!u || !n || quarter || sprint) return [];
    return [{ group, name: "UAT sign-offs", value: `${u.approved ?? 0} of ${n}`, tone: (u.rejected ?? 0) > 0 ? "bad" : undefined,
      note: `${u.approved ?? 0} approved, ${u.pending ?? 0} waiting, ${u.rejected ?? 0} rejected`,
      segs: UAT.map((k) => ({ ...k, label: `% ${k.label.replace(/^\W+ /, "").toLowerCase()}`, value: Math.round((100 * (u[k.key] ?? 0)) / n) })), ...extra }];
  };
  const qaBlock = (group: string, t: Record<string, number>, b: Record<string, number>, extra: Partial<BarRow>, u?: Record<string, number>, pre = ""): BarRow[] => [
    sum(Object.values(t)) ? { ...testRow(`${pre}Tests`, t, extra), group } : { group, name: `${pre}Tests`, value: "–", note: "no test cases", segs: [], ...extra },
    { ...bugRow(group, b, extra), name: `${pre}Open bugs` }, ...uatRow(group, u, extra)];
  const qaProjects = units.filter((x) => sum(Object.values(x.scope.qa.tests)) || sum(Object.values(x.scope.qa.open_bugs)) || sum(Object.values(x.uat ?? {})));
  const testRows: BarRow[] = [...(qaProjects.length > 1 || (by === "quarter" && sum(Object.values(one?.d.qa.uat ?? {}))) ? qaBlock(totalName, tests, bugs, { total: true }, by === "project" ? uat : by === "quarter" ? one?.d.qa.uat : undefined) : []),
    ...qaProjects.flatMap(({ p, name, scope: c, uat: u }) => { const extra = { href: link(p, "quality"), rank: rk(fresh.get(p.id) ?? 0) };
      return [...qaBlock(name, c.qa.tests, c.qa.open_bugs, extra, u),
        ...perQuarter(p, name, extra, (x) => !!(sum(Object.values(x.qa.tests)) || sum(Object.values(x.qa.open_bugs))),
          (x, pre, at) => qaBlock(name, x.qa.tests, x.qa.open_bugs, at, undefined, pre))]; })];
  // deployments: one block per project, a row per environment (shares by result; the figure is how many)
  const depRow = (group: string, e: { environment: string; succeeded: number; failed: number; rolled_back: number }, extra: Partial<BarRow>): BarRow => {
    const n = e.succeeded + e.failed + e.rolled_back;
    return { group, name: e.environment, value: String(n), tone: e.failed + e.rolled_back > 0 ? "bad" : undefined,
      note: `${e.succeeded} succeeded, ${e.failed} failed, ${e.rolled_back} rolled back`,
      segs: DEPLOY.map((k) => ({ ...k, label: `% ${k.label.replace(/^\W+ /, "").toLowerCase()}`, value: n ? Math.round((100 * e[k.key as "succeeded"]) / n) : 0 })), ...extra };
  };
  const depProjects = units.filter((x) => x.scope.deployments.environments.length);
  const depRows: BarRow[] = [
    // the whole project's total covers the last 30 days, the quarters their own dates: no total above the quarters
    ...(depProjects.length > 1 && by !== "quarter" ? [...envs.entries()].map(([env, x]) => depRow(totalName, { environment: env, succeeded: x.succeeded, failed: x.failed, rolled_back: x.rolled_back }, { total: true })) : []),
    ...depProjects.flatMap(({ p, name, scope: c }) => {
      const extra = { href: link(p, "devops"), rank: rk(fresh.get(p.id) ?? 0) };
      return [...c.deployments.environments.map((e) => depRow(name, e, extra)),
        ...perQuarter(p, name, extra, (x) => x.deployments.succeeded + x.deployments.failed + x.deployments.rolled_back > 0,
          (x, pre, at) => [depRow(name, { ...x.deployments, environment: pre ? `${pre}all environments` : "All environments" }, at)])];
    })];
  return (
    <section className="home-figures" aria-labelledby="home-figures-title">
      <div className="home-figures__head">
        <h2 id="home-figures-title">{only ? projects[0]?.name ?? "Across your projects" : "Across your projects"}</h2>
        <span className="muted small">As of {data.as_of}. Figures from the records, no model.</span>
      </div>
      <div className="home-filters" role="group" aria-label="Narrow the figures">
        <label className="field">Project
          <select value={only} onChange={(e) => { setOnly(e.target.value); reset(); }}>
            <option value="">All projects ({data.projects.length})</option>
            {data.projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <label className="field">Quarter
          <select value={quarter} onChange={(e) => { setQuarter(e.target.value); setSprint(""); }} disabled={!only || !quarters.length}>
            <option value="">{only ? "All quarters" : "Choose a project first"}</option>
            <option value="running">Running quarter</option>
            {quarters.map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
        <label className="field">Sprint
          <select value={sprint} onChange={(e) => setSprint(e.target.value)} disabled={!only || (!sprints.length && sprint !== "running")}>
            <option value="">{!only ? "Choose a project first" : quarter ? "All sprints of the quarter" : "All sprints"}</option>
            <option value="running">Running sprint</option>
            {sprints.map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
        {(only || quarter || sprint) && <button type="button" className="link small" onClick={() => { setOnly(""); reset(); }}>Clear</button>}
        {dropped > 0 && <span className="muted small">{dropped} {dropped === 1 ? "project has" : "projects have"} no {sprint ? "such sprint" : "such quarter"}: left out.</span>}
      </div>

      <div className="panel di-wide di-tiles home-tiles">
        <Tile label="Projects" to={only ? `#ws-${only}/delivery/overview` : "#delivery"} value={String(projects.length)} note={`${picked.length} with delivery figures${inScope}`} />
        <Tile label="Open work items" to={dTo("work") ?? "#home-card-5"} value={fmt(open)} note={`of ${fmt(sum(picked.map((x) => x.scope.items)))}${inScope}`} />
        <Tile label="Effort logged" to={dTo("plan") ?? "#home-card-4"} value={`${fmt(spent)} h`} note={`of ${fmt(est)} h estimated${inScope}`} />
        <Tile label="Blockers" to={dTo("plan") ?? "#home-card-5"} value={pct(share(blocked, open))} note={`${blocked} open items blocked or waiting`} tone={tone(share(blocked, open), 0.1, 0.2)} />
        <Tile label="At risk" to={dTo("plan") ?? "#home-card-5"} value={pct(share(late, open))} note={`${late} open items late`} tone={tone(share(late, open), 0.1, 0.25)} />
        <Tile label="Deployments succeeded" to={dTo("devops") ?? "#home-card-7"} value={pct(share(dep("succeeded"), ran))} note={`${dep("succeeded")} of ${ran}, ${scopeName ? `during ${scopeName}` : "last 30 days"}`}
          tone={ran ? (dep("succeeded") / ran >= 0.9 ? "good" : dep("succeeded") / ran >= 0.75 ? "warn" : "bad") : undefined} />
        <Tile label="Decisions waiting" to={dTo("decisions") ?? "#delivery"} value={String(sum(picked.map((x) => x.d.decisions_waiting)))} note={quarter || sprint ? "whole project" : undefined} />
      </div>

      <div className="home-figures__grid">
        <HomeCard kicker="1 · Define: Requirement Intelligence" title="Requirement runs"
          headline={runLine("requirements", "requirement run", only ? `#ws-${only}/requirements` : "#requirements")} sub="Each bar is one project's runs (BRD, PRD, FRS), split by state; the figure is how many. Narrowed by project only."
          table={<Table head={["Project", ...RUN.map((r) => r.label)]} rows={projects.map((p) => [p.name, ...RUN.map((r) => p.runs.requirements?.[r.key] ?? 0)])} hrefs={projects.map((p) => `#ws-${p.id}/requirements`)} />}>
          {sum(Object.values(runs("requirements"))) ? <>
            <Legend keys={RUN} />
            <Bars label="Requirement runs (BRD, PRD, FRS)" max={100}
              rows={runRows("requirements")} />
          </> : <Empty>No requirement run yet. Start one in <a href="#requirements">Requirement Intelligence</a> → New requirement run: it turns Jira, Confluence, files and meeting notes into the BRD, PRD and FRS.</Empty>}
        </HomeCard>
        <HomeCard kicker="2 · Plan: the quarter" title={by === "quarter" ? "Quarters" : by === "project" ? `Quarters${byP}` : `Quarter ${one?.q?.name ?? ""}`}
          headline={behind(running(qList).map(({ x, q }) => ({ name: by === "project" ? `${x.p.name} · ${q.name}` : q.name, x: q })), "quarter") ?? <>No quarter is running. Add a quarter with its dates on a project's Delivery → Plan page.</>}
          sub={by === "quarter" ? "Each quarter of the project: the share of its estimate that is finished, the running one first." : by === "project" ? "Each project's quarters, the running one first: the share of each quarter's estimate that is finished." : "Share of the quarter's estimate that is finished."}
          table={<Table head={[...(by === "project" ? ["Project"] : []), "Quarter", "Status", "Finished (h)", "Estimate (h)", "Finished", "Days left"]} rows={qList.map(({ x, q }) =>
            [...(by === "project" ? [x.p.name] : []), label(q), q.status, fmt(q.done_h), fmt(q.estimate_h), pct(q.progress), q.days_left ?? "–"])} hrefs={qList.map(({ x }) => link(x.p, "plan"))} groups={by === "project" ? qList.map((r) => r.group) : undefined} />}>
          {qList.length ? <Bars rows={[...(by === "project" ? together(running(qList).map((r) => r.q), "running quarter") : by === "quarter" ? scopeTotal("project") : []),
            ...ranked(qList)]} max={100} label="quarter progress" unitLabel={unitHead} shown={by === "quarter" ? LAST : SHOWN} />
            : <Empty>{by === "project" ? "No quarter is running." : "This project has no quarters."}</Empty>}
        </HomeCard>
        <HomeCard kicker="3 · Deliver: the sprint" title={by === "quarter" ? "Sprints, by quarter" : by === "sprint" ? `Sprints of ${one?.q?.name ?? "the quarter"}` : by === "one" ? `Sprint ${one?.s?.name ?? ""}` : `Sprints of the running quarter${byP}`}
          headline={behind(running(sList).map(({ x, q, group }) => ({ name: by === "project" ? `${x.p.name} · ${q.name}` : group ? `${group} · ${q.name}` : q.name, x: q })), "sprint") ?? <>No sprint is running. Add a sprint inside a quarter on a project's Delivery → Plan page.</>}
          sub={by === "quarter" ? "Every sprint of the project under its quarter: the share of its estimate that is finished." : by === "project" ? "Each project's sprints in its running quarter, the running one first: the share of each sprint's estimate that is finished." : "Share of the sprint's estimate that is finished."}
          table={<Table head={[by === "project" ? "Project" : "Quarter", "Sprint", "Status", "Finished (h)", "Estimate (h)", "Finished", "Days left"]} rows={sList.map(({ x, q, group }) =>
            [by === "project" ? x.p.name : group ?? one?.q?.name ?? "–", label(q), q.status, fmt(q.done_h), fmt(q.estimate_h), pct(q.progress), q.days_left ?? "–"])} hrefs={sList.map(({ x }) => link(x.p, "plan"))} groups={by === "quarter" || by === "project" ? sList.map((r) => r.group) : undefined} />}>
          {sList.length ? <Bars rows={[...(by === "project" ? together(running(sList).map((r) => r.q), "running sprint") : by === "sprint" ? scopeTotal("quarter") : []),
            ...ranked(sList)]} max={100} label="sprint progress" unitLabel={unitHead} shown={by === "quarter" ? LAST : SHOWN} periodLabel="Sprint" />
            : <Empty>{by === "project" ? "No sprint is running." : "No sprints here."}</Empty>}
        </HomeCard>
        <HomeCard kicker="4 · Deliver: effort" title={by === "quarter" ? "Effort by quarter" : by === "sprint" ? `Effort by sprint${inScope}` : `Effort${byP}${inScope}`}
          headline={<Chips lead={<>Effort{effortOver > 0 && est > 0 ? <>: <b className="home-viz__bad">{pct(effortOver / est)} over the estimate</b></> : null}</>} items={[
            { n: spent, text: `${fmt(spent)} h`, label: "logged", tone: "info", to: dTo("plan") },
            { n: est, text: `${fmt(est)} h`, label: "estimated", tone: "none", to: dTo("plan") },
            { n: allEffort.remaining_h, text: `${fmt(allEffort.remaining_h)} h`, label: "of open work left", tone: "warn", to: dTo("plan") },
            ...(effortOver > 0 && est > 0 ? [{ n: effortOver, text: `${fmt(effortOver)} h`, label: "more than estimated", tone: "bad" as const, to: dTo("plan") }] : []),
            ...(sum(picked.map((x) => x.scope.unestimated)) ? [{ n: sum(picked.map((x) => x.scope.unestimated)), label: "items without an estimate", tone: "warn" as const, to: dTo("plan") }] : [])]} />} sub={`Effort logged plus the remaining estimate, as a share of the estimate (same rules as the Plan page). Past 100%: the work costs more than estimated.${by === "project" ? " Each project: the whole project, then each of its quarters." : ""}`}
          table={<Table head={[...tHead, "Estimate (h)", "Logged (h)", "Remaining (h)", "Logged + remaining", "Without an estimate"]} groups={tGroups} rows={tUnits.map((u) => { const c = u.scope; return [
            ...tCols(u), fmt(c.effort.estimate_h), fmt(c.effort.spent_h), fmt(c.effort.remaining_h), c.effort.estimate_h ? `${Math.round((100 * (c.effort.spent_h + c.effort.remaining_h)) / c.effort.estimate_h)}%` : "–", c.unestimated]; })} hrefs={tUnits.map(({ p }) => link(p, "plan"))} />}>
          {units.length ? <>
            <Legend keys={[{ label: "Logged", cls: "di-viz__s2" }, { label: "Remaining", cls: "di-viz__none" }, { label: "✕ Past the estimate", cls: "di-viz__bad" }]} /><p className="small muted home-viz__legendnote">Dashed line: the estimate (100%).</p>
            <Bars label="effort" max={effortMax} unitLabel={unitHead} shown={by === "quarter" ? LAST : SHOWN} rows={effortRows} mark={100} />
            {ovAll.items > 0 && <div className="home-over" role="note">
              <p><b className="home-viz__bad">⚠ <button type="button" className="home-num home-viz__bad" onClick={() => setList({ what: "over", start: "all" })}>{plural(ovAll.items, "item")}</button> took more effort than estimated</b>, {fmt(ovAll.hours)} h over in all.{" "}
                {ovAll.unexplained ? <><button type="button" className="home-num home-viz__bad" onClick={() => setList({ what: "over", start: "none" })}>{ovAll.unexplained}</button> {ovAll.unexplained === 1 ? "has" : "have"} no reason yet: open {ovAll.unexplained === 1 ? "it" : "them"} to record why.</> : "Every one has a reason."}</p>
              {ovAll.reasons.length > 0 && <p className="small">Why: {ovAll.reasons.slice(0, 4).map((r) => `${r.reason.replace(/_/g, " ")} (${r.count})`).join(", ")}.</p>}
            </div>}

          </> : <Empty>No project has delivery figures for this choice.</Empty>}
        </HomeCard>
        <HomeCard kicker="5 · Deliver: blockers and risk" title={by === "quarter" ? "Blockers, risk and forecast by quarter" : by === "sprint" ? `Blockers and risk by sprint${inScope}` : `Blockers, risk and forecast${inScope}`}
          headline={<Chips lead={<>{plural(open, "open item")}</>} items={[
            { n: blocked, label: `blocked (${pct(share(blocked, open))})`, tone: "bad", to: dTo("plan") },
            { n: late, label: `late (${pct(share(late, open))})`, tone: "warn", to: dTo("plan") }]} />} sub={`Share of open items blocked (or waiting on an unfinished item) and late (past due, or left in an ended sprint).${by === "project" ? " Each project: the whole project, then each quarter with open items." : ""}`}
          table={<Table head={[...tHead, "Open", "Blocked", "Blockers %", "At risk", "Risk %"]} groups={tGroups} rows={tUnits.map((u) => { const c = u.scope; return [
            ...tCols(u), c.open, c.blocked, pct(c.blocked_share), c.at_risk, pct(c.risk_share)]; })} hrefs={tUnits.map(({ p }) => link(p, "plan"))} />}>
          {units.length ? <>
            <Legend keys={[{ label: "Blockers", cls: "di-viz__s1" }, { label: "At risk", cls: "di-viz__s2" }]} />
            <Bars label="blockers and risk" max={100} unitLabel={unitHead} shown={by === "quarter" ? LAST : SHOWN} rows={riskRows} />
          </> : <Empty>No project has delivery figures for this choice.</Empty>}
          <h3 className="home-viz__sub small">Delivery forecast of the projects</h3>
          <Legend keys={HEALTH} />
          <Bars rows={[{ name: "Projects", segs: stack(HEALTH, health), value: String(deliv.length) }]} max={Math.max(1, deliv.length)} label="projects by forecast" />
        </HomeCard>
        <HomeCard kicker="6 · Test: QA" title={by === "quarter" ? "Tests and bugs by quarter" : by === "sprint" ? `Tests and bugs by sprint${inScope}` : `Tests and bugs${inScope}`}
          headline={allTests || allBugs ? <Chips lead={<><button type="button" className="home-num" onClick={() => setList({ what: "tests", start: "passed" })}>{pct(share(tests.passed, runTests))}</button> of tests passed ({tests.passed} of {runTests} at their latest run)</>} items={[
            { n: tests.passed, label: "passed", tone: "good", onClick: () => setList({ what: "tests", start: "passed" }) },
            { n: tests.failed, label: "failed", tone: "bad", onClick: () => setList({ what: "tests", start: "failed" }) },
            ...(tests.blocked ? [{ n: tests.blocked, label: "blocked", tone: "warn" as const, onClick: () => setList({ what: "tests", start: "blocked" }) }] : []),
            { n: tests.not_run, label: "not run yet", tone: "none", onClick: () => setList({ what: "tests", start: "not_run" }) },
            { n: allBugs, label: allBugs === 1 ? "bug open" : "bugs open", tone: "warn", onClick: () => setList({ what: "bugs", start: "all" }) },
            { n: bugs.critical + bugs.high, label: "critical or high", tone: "bad", onClick: () => setList({ what: "bugs", start: "high" }) }]} /> : <>No test cases or open bugs yet. Add test cases, or upload JUnit results, under a project's Delivery → Quality and testing.</>}
          sub={`Each ${unitHead.toLowerCase()}: its test cases by latest result (the figure is the pass rate), and its open bugs by priority (the figure is how many).${by === "quarter" ? " UAT sign-offs are for the whole project." : by === "project" ? " Each project: the whole project, then each quarter with tests or bugs." : ""}`}
          table={<Table head={[...tHead, ...TESTS.map((t) => t.label), "Pass rate", ...BUGS.map((b) => `${b.label} bugs`)]} groups={tGroups} rows={tUnits.map(({ scope: c, ...u }) =>
            [...tCols({ ...u, scope: c }), ...TESTS.map((t) => c.qa.tests[t.key as keyof HomeScope["qa"]["tests"]]), pct(c.qa.pass_rate), ...BUGS.map((b) => c.qa.open_bugs[b.key as keyof HomeScope["qa"]["open_bugs"]])])} hrefs={tUnits.map(({ p }) => link(p, "quality"))} />}>
          {testRows.length ? <>
            <Legend keys={TESTS} />
            <Legend keys={BUGS.map((b) => ({ ...b, label: `${b.label} bug` }))} />
            {!quarter && !sprint && uat.approved + uat.pending + uat.rejected > 0 && <Legend keys={UAT.map((u) => ({ ...u, label: `UAT ${u.label.replace(/^\W+ /, "").toLowerCase()}` }))} />}
            <Bars label="tests and bugs" max={100} unitLabel={unitHead} shown={by === "quarter" ? LAST : SHOWN} rows={testRows} />
          </> : <Empty>No test cases or open bugs{inScope}.</Empty>}
        </HomeCard>
        <HomeCard kicker="7 · Release: deployments" title={by === "quarter" ? "Deployments by quarter" : by === "sprint" ? `Deployments by sprint of ${scopeName}` : scopeName ? `Deployments during ${scopeName}` : "Deployments, last 30 days"}
          headline={ran ? <Chips lead={<>{plural(ran, "deployment")}, {pct(share(dep("succeeded"), ran))} succeeded</>} items={[
            { n: dep("succeeded"), label: "succeeded", tone: "good", to: dTo("devops") }, { n: dep("failed"), label: "failed", tone: "bad", to: dTo("devops") },
            { n: dep("rolled_back"), label: "rolled back", tone: "warn", to: dTo("devops") }]} /> : <>No deployments{scopeName ? ` during ${scopeName}` : " in the last 30 days"}.</>} sub={`Each ${unitHead.toLowerCase()}, a bar per environment split by result; the figure is how many.${by === "project" ? " Environments cover the last 30 days; then each quarter, all environments between its dates. The latest deployment of each is in the table." : " Deployments made between its dates."}`}
          table={(() => { const dt = tUnits.flatMap((u) => u.scope.deployments.environments.map((e) => ({ u, e })));
            return <Table head={[...tHead, "Environment", "Succeeded", "Failed", "Rolled back", "Latest"]}
              rows={dt.map(({ u, e }) => [...(by === "project" ? [u.name, u.period === "Whole project" ? "Last 30 days" : u.period, u.sprint] : [u.name]), e.environment, e.succeeded, e.failed, e.rolled_back, `${e.last_status ?? "–"}${e.last_version ? ` (${e.last_version})` : ""}`])}
              hrefs={dt.map(({ u }) => link(u.p, "devops"))} groups={dt.map(({ u }) => u.name)} />; })()}>
          {depRows.length ? <>
            <Legend keys={DEPLOY} />
            <Bars label="deployments" max={100} unitLabel={unitHead} shown={by === "quarter" ? LAST : SHOWN} rows={depRows} />
          </> : <Empty>{scopeName ? "No deployment between the dates of this period." : "No deployment in the last 30 days."}</Empty>}
        </HomeCard>
        <HomeCard kicker="8 · Document: Documentation Pipeline" title="Documentation runs"
          headline={runLine("documentation", "documentation run", only ? `#ws-${only}` : "#projects")} sub="Each bar is one project's runs, split by state; the figure is how many. Narrowed by project only."
          table={<Table head={["Project", ...RUN.map((r) => r.label)]} rows={projects.map((p) => [p.name, ...RUN.map((r) => p.runs.documentation?.[r.key] ?? 0)])} hrefs={projects.map((p) => `#ws-${p.id}`)} />}>
          {sum(Object.values(runs("documentation"))) ? <>
            <Legend keys={RUN} />
            <Bars label="Documentation runs" max={100}
              rows={runRows("documentation")} />
          </> : <Empty>No documentation run yet. Start one in the <a href="#projects">Documentation Pipeline</a>: choose a project, then its Pipeline.</Empty>}
        </HomeCard>
      </div>
      {list && (() => {
        const close = () => setList(null);
        if (list.what === "over") {
          const rows = picked.flatMap(({ p, scope: c }) => (c.overrun?.list ?? []).map((item) => ({ p, item })))
            .sort((a, b) => Number(a.item.reasons.length > 0) - Number(b.item.reasons.length > 0) || b.item.over_h - a.item.over_h);
          const row = ({ p, item: i }: { p: HomeProject; item: OverItem }): ReactNode[] => [
            <><ItemLink p={p} item={i} /> {i.title}<div className="muted">{i.kind} · {i.status.replace(/_/g, " ")}</div></>, p.name, i.sprint ?? "–",
            `${fmt(i.estimate_h)} h`, `${fmt(i.spent_h)} h`, <span className="home-viz__bad">+{fmt(i.over_h)} h ({pct(i.over)})</span>,
            i.reasons.length ? i.reasons.map((r) => `${r.reason.replace(/_/g, " ")}${r.hours !== null ? ` (${fmt(r.hours)} h)` : ""}${r.note ? `: ${r.note}` : ""}`).join("; ")
              : <ItemLink p={p} item={i} bad>No reason yet: record it</ItemLink>];
          return <ListDialog no="4" kicker="Deliver: effort" title="Items that took more effort than estimated" onClose={close} start={list.start}
            sub="Effort logged past the estimate, beyond the tolerance. Open an item to see its effort and record why it took longer."
            head={["Item", "Project", "Sprint", "Estimate", "Logged", "Over", "Why"]}
            views={[{ key: "none", label: "No reason yet", rows: rows.filter((r) => !r.item.reasons.length).map(row) }, { key: "all", label: "All", rows: rows.map(row) }]} />;
        }
        if (list.what === "tests") {
          const rows = picked.flatMap(({ p, scope: c }) => c.qa.cases.map((t) => ({ p, t })));
          const row = ({ p, t }: { p: HomeProject; t: HomeCase }): ReactNode[] => [
            <><b>{t.key}</b> {t.title}</>, p.name,
            <span className={t.result === "failed" ? "home-viz__bad" : ""}>{RESULT[t.result] ?? t.result}</span>, t.on ?? "–", t.environment ?? "–",
            t.item_id ? <ItemLink p={p} item={{ id: t.item_id, key: t.item_key! }} /> : <a className="home-num" href={`#ws-${p.id}/delivery/quality`}>Quality and testing</a>,
            t.defect_id ? <ItemLink p={p} item={{ id: t.defect_id, key: t.defect_key! }} bad /> : "–"];
          return <ListDialog no="6" kicker="Test: QA" title={`Test cases${inScope}`} onClose={close} start={list.start}
            sub="Each test case with the result of its latest run. Open the work item it tests, or the bug it raised."
            head={["Test case", "Project", "Latest result", "Run on", "Environment", "Tests the item", "Bug raised"]}
            views={[...TESTS.map((k) => ({ key: k.key, label: k.label.replace(/^\W+ /, ""), rows: rows.filter((r) => r.t.result === k.key).map(row) })),
              { key: "all", label: "All", rows: rows.map(row) }]} />;
        }
        const rows = picked.flatMap(({ p, scope: c }) => c.qa.bugs.map((b) => ({ p, b })));
        const row = ({ p, b }: { p: HomeProject; b: HomeBug }): ReactNode[] => [
          <><ItemLink p={p} item={b} bad={b.priority === "critical"} /> {b.title}</>, p.name,
          <span className={b.priority === "critical" || b.priority === "high" ? "home-viz__bad" : ""}>{b.priority === "none" ? "No priority" : b.priority}</span>,
          b.status.replace(/_/g, " "), b.assignee || "–"];
        return <ListDialog no="6" kicker="Test: QA" title={`Open bugs${inScope}`} onClose={close} start={list.start}
          sub="Bugs not done yet, the most urgent first. Open one to see it on the Work page."
          head={["Bug", "Project", "Priority", "Status", "Assignee"]}
          views={[{ key: "high", label: "Critical or high", rows: rows.filter((r) => r.b.priority === "critical" || r.b.priority === "high").map(row) },
            { key: "all", label: "All open", rows: rows.map(row) }]} />;
      })()}
    </section>
  );
}
