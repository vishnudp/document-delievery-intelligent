import { useMemo, useState } from "react";
import { api } from "../api";
import type { BrowseItem, EpicRow, LooseRow, TicketKind, TicketRow } from "../types";
import { useLoad } from "./useLoad";

type SetPicks = (fn: (p: BrowseItem[]) => BrowseItem[]) => void;
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const GROUPS = [["todo", "To do"], ["doing", "In progress"], ["done", "Done"], ["other", "Other"]] as const;
const KINDS: [TicketKind, string, string, string][] = [
  ["story", "Stories", "story", "stories"], ["task", "Tasks", "task", "tasks"],
  ["improvement", "Improvements", "improvement", "improvements"], ["hotfix", "Hotfixes", "hotfix", "hotfixes"],
  ["other", "Other tickets", "other", "others"],
];
const statusOf = (t: TicketRow) => t.status ?? "No status";

/** An Epic after filtering. `own`: the Epic itself matches; otherwise it is shown only as the heading of matching tickets. */
interface Shown { epic: EpicRow; own: boolean; kids: TicketRow[] }

/** The Epics of the workspace's quarters with the tickets under them, to tick. Ad-hoc requests have their own tab. */
export function FeatureChecklist({ runId, picks, setPicks }: { runId: string; picks: BrowseItem[]; setPicks: SetPicks }) {
  const [tab, setTab] = useState<"features" | "adhoc">("features");
  const [filter, setFilter] = useState("");
  const [kind, setKind] = useState<TicketKind | "">("");
  const [statuses, setStatuses] = useState<string[]>([]);
  const [statusOpen, setStatusOpen] = useState(false);
  const [toggled, setToggled] = useState<Record<string, boolean>>({});
  const [refreshing, setRefreshing] = useState(false);
  const { data, error, reload, setError } = useLoad(() => api.featuresByRelease(runId), [runId]);
  const picked = useMemo(() => new Set(picks.map((p) => p.key)), [picks]);
  const q = filter.trim().toLowerCase();
  const filtering = !!q || !!kind || statuses.length > 0;

  const count = (adhoc: boolean) => new Set((data?.releases ?? []).flatMap((r) => r.items.filter((i) => i.adhoc === adhoc).map((i) => i.key))).size;
  const quarters = useMemo(() => {
    const hit = (t: TicketRow) => !q || `${t.key} ${t.summary ?? ""}`.toLowerCase().includes(q);
    const ok = (t: TicketRow) => !statuses.length || statuses.includes(statusOf(t));
    const type = (t: TicketRow) => !kind || t.kind === kind;
    const noQuarter = data?.no_quarter.length
      ? [{ release: "No quarter", items: [], loose: data.no_quarter, error: null, mock: false, truncated: false }] : [];
    return [...(data?.releases ?? []), ...noQuarter].map((r) => {
      const items = r.items.filter((i) => i.adhoc === (tab === "adhoc"));
      const loose = r.loose.filter((i) => i.adhoc === (tab === "adhoc"));
      const shown = items.map((epic): Shown => {
        const title = hit(epic);
        return { epic, own: !kind && title && ok(epic), kids: epic.children.filter((k) => type(k) && ok(k) && (title || hit(k))) };
      }).filter((s) => s.own || s.kids.length > 0);
      return { ...r, items, shown, loose, looseShown: loose.filter((t) => type(t) && ok(t) && hit(t)) };
    }).filter((r) => r.release !== "No quarter" || r.loose.length > 0);
  }, [data, q, kind, statuses, tab]);

  // every status in this tab, with how many tickets have it
  const options = useMemo(() => {
    const seen = new Map<string, { name: string; group: string; keys: Set<string> }>();
    for (const t of quarters.flatMap((r): TicketRow[] => [...r.items.flatMap((e) => [e as TicketRow, ...e.children]), ...r.loose])) {
      const o = seen.get(statusOf(t)) ?? { name: statusOf(t), group: t.status_group, keys: new Set() };
      o.keys.add(t.key);
      seen.set(o.name, o);
    }
    statuses.forEach((s) => { if (!seen.has(s)) seen.set(s, { name: s, group: "other", keys: new Set() }); });
    return [...seen.values()].sort((a, b) => b.keys.size - a.keys.size);
  }, [quarters, statuses]);

  const own = [...new Map(quarters.flatMap((r) => r.shown).filter((s) => s.own).map((s) => [s.epic.key, s.epic])).values()];
  const kidCount = new Set(quarters.flatMap((r) => r.shown).flatMap((s) => s.kids.map((k) => k.key))).size;

  const looseCount = new Set(quarters.flatMap((r) => r.looseShown.map((k) => k.key))).size;

  /** Ticking an Epic covers the tickets under it, so single ticks under it are dropped. */
  const setEpics = (epics: EpicRow[], on: boolean) => setPicks((p) => {
    const drop = new Set(epics.flatMap((e) => (on ? [e.key, ...e.children.map((k) => k.key)] : [e.key])));
    const rest = p.filter((x) => !drop.has(x.key));
    return on ? [...rest, ...epics.map((e) => ({ key: e.key, summary: e.summary }))] : rest;
  });
  const setTickets = (ts: TicketRow[], on: boolean) => setPicks((p) => {
    const keys = new Set(ts.map((t) => t.key));
    const rest = p.filter((x) => !keys.has(x.key));
    return on ? [...rest, ...ts.map((t) => ({ key: t.key, summary: t.summary }))] : rest;
  });
  const setTicket = (t: TicketRow, on: boolean) => setTickets([t], on);

  async function refresh() {
    setRefreshing(true);
    try { await api.featuresByRelease(runId, true); await reload(); } catch (e) { setError((e as Error).message); } finally { setRefreshing(false); }
  }

  if (!data && !error) return <p className="muted"><span className="spinner spinner--inline" aria-hidden="true" /> Reading tickets from Jira. The first time can take a minute…</p>;
  return (
    <div className="checklist">
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {data?.mock && (
        <p className="notice notice--mock small">
          Jira is using a mock adapter, so these are sample features with MOCK keys. To list your real features, an administrator
          connects Jira under <a href="#organisation/connections">Organisation, Connections</a>.
        </p>
      )}
      {data?.children_error && <div className="notice notice--warn">Some tickets could not be read from Jira: {data.children_error}</div>}
      {data?.children_truncated && <p className="small warn-text">Jira has more tickets than are listed here.</p>}
      {data && (
        <>
          <div className="seg" role="group" aria-label="Kind of work">
            <button type="button" className={tab === "features" ? "is-on" : ""} aria-pressed={tab === "features"} onClick={() => setTab("features")}>
              Features <span className="seg__n">{count(false)}</span></button>
            <button type="button" className={tab === "adhoc" ? "is-on" : ""} aria-pressed={tab === "adhoc"} onClick={() => setTab("adhoc")}>
              Ad-hoc requests <span className="seg__n">{count(true)}</span></button>
          </div>
          <div className="checklist__bar">
            <label className="sr-only" htmlFor="fc-filter">Filter tickets</label>
            <input id="fc-filter" placeholder="Filter by title or key" value={filter} onChange={(e) => setFilter(e.target.value)} />
            <label className="sr-only" htmlFor="fc-kind">Ticket type</label>
            <select id="fc-kind" value={kind} onChange={(e) => setKind(e.target.value as TicketKind | "")}>
              <option value="">Type: all</option>
              {KINDS.filter(([k]) => k !== "other").map(([k, title]) => <option key={k} value={k}>Type: {title}</option>)}
            </select>
            <button type="button" className="secondary" aria-expanded={statusOpen} onClick={() => setStatusOpen((o) => !o)}>
              Status: {statuses.length === 0 ? "all" : statuses.length <= 2 ? statuses.join(", ") : `${statuses.length} selected`}</button>
            <button type="button" className="secondary" disabled={refreshing} onClick={refresh}>{refreshing ? "Refreshing…" : "Refresh from Jira"}</button>
          </div>
          {statusOpen && (
            <div className="checklist__status" role="group" aria-label="Show tickets with status">
              {GROUPS.map(([g, label]) => {
                const os = options.filter((o) => o.group === g);
                return os.length > 0 && (
                  <div key={g}>
                    <strong>{label}</strong>
                    {os.map((o) => (
                      <label key={o.name} className="check">
                        <input type="checkbox" checked={statuses.includes(o.name)}
                          onChange={(e) => setStatuses((s) => (e.target.checked ? [...s, o.name] : s.filter((x) => x !== o.name)))} />
                        <span>{o.name} <span className="muted">{o.keys.size}</span></span>
                      </label>
                    ))}
                  </div>
                );
              })}
              <div><button type="button" className="link" disabled={!statuses.length} onClick={() => setStatuses([])}>Show every status</button></div>
            </div>
          )}
          <div className="row-actions">
            <button type="button" className="link" disabled={!own.length} onClick={() => setEpics(own, true)}>Select {filtering ? "the" : "all"} {plural(own.length, "Epic")}{filtering ? " shown" : ""}</button>
            <button type="button" className="link" disabled={!picks.length} onClick={() => setPicks(() => [])}>Clear selection</button>
            <span className="muted">{picks.length} selected. Showing {plural(own.length, "Epic")}, {plural(kidCount, "ticket")} under Epics and {plural(looseCount, "ticket")} without a listed Epic.</span>
          </div>
          <p className="muted small">Tick an Epic to document it as one feature; the tickets under it become its sources. Tick a single ticket to document only that.</p>

          <div className="checklist__groups">
            {quarters.map((r) => {
              if (filtering && !r.shown.length && !r.looseShown.length && !r.error) return null;
              const nl = r.looseShown.filter((t) => picked.has(t.key)).length;
              const mine = r.shown.filter((s) => s.own).map((s) => s.epic);
              const n = mine.filter((e) => picked.has(e.key)).length;
              return (
                <section key={r.release} className="quarter" aria-label={r.release}>
                  <h3>
                    {!r.items.length && r.loose.length > 0 ? r.release : <label className="check">
                      <input type="checkbox" checked={n > 0 && n === mine.length} disabled={!mine.length}
                        ref={(el) => { if (el) el.indeterminate = n > 0 && n < mine.length; }}
                        onChange={(e) => setEpics(mine, e.target.checked)} />
                      <span>{r.release} <span className="muted small">{n} of {plural(mine.length, "Epic")} selected</span></span>
                    </label>}
                  </h3>
                  {r.error && <p className="small bad">Jira could not list {r.release}: {r.error}</p>}
                  {!r.error && !r.items.length && !r.loose.length && <p className="small muted">{tab === "adhoc" ? "No ad-hoc requests in this quarter." : "No matching features in Jira."}</p>}
                  {r.truncated && <p className="small warn-text">Only the first Epics of this quarter are listed.</p>}
                  <ul>
                    {r.shown.map((s) => {
                      const id = `${r.release}-${s.epic.key}`;
                      // opened by itself when only tickets inside match the filter
                      const open = toggled[id] ?? (filtering && !s.own);
                      return <Epic key={s.epic.key} s={s} open={open} onToggle={() => setToggled((t) => ({ ...t, [id]: !open }))}
                        picked={picked} onEpic={(on) => setEpics([s.epic], on)} onTicket={setTicket} />;
                    })}
                  </ul>
                  {r.looseShown.length > 0 && (
                    <div className="loose">
                      <label className="check">
                        <input type="checkbox" checked={nl === r.looseShown.length} ref={(el) => { if (el) el.indeterminate = nl > 0 && nl < r.looseShown.length; }}
                          onChange={(e) => setTickets(r.looseShown, e.target.checked)} />
                        <span><strong>Improvements and hotfixes without a listed Epic</strong> <span className="muted small">{nl} of {r.looseShown.length} selected</span></span>
                      </label>
                      <Kinds list={r.looseShown} covered={false} picked={picked} onTicket={setTicket} />
                    </div>
                  )}
                </section>
              );
            })}
            {filtering && !quarters.some((r) => r.shown.length || r.looseShown.length) && <p className="muted quarter__none">No ticket matches the filter.</p>}
          </div>
        </>
      )}
    </div>
  );
}

export function Epic({ s, open, onToggle, picked, onEpic, onTicket }: {
  s: Shown; open: boolean; onToggle: () => void; picked: Set<string>; onEpic: (on: boolean) => void; onTicket: (t: TicketRow, on: boolean) => void;
}) {
  const on = picked.has(s.epic.key);
  const parts = KINDS.map(([k, , one, many]) => [s.kids.filter((x) => x.kind === k).length, one, many] as const).filter(([n]) => n);
  return (
    <li className="epic">
      <div className={`ticket ${s.own ? "" : "ticket--context"}`}>
        <label className="check">
          <input type="checkbox" checked={on} onChange={(e) => onEpic(e.target.checked)} />
          <span><strong>{s.epic.key}</strong> {s.epic.summary}</span>
        </label>
        {s.kids.length > 0
          ? <button type="button" className="link small" aria-expanded={open} onClick={onToggle}
              aria-label={`${open ? "Hide" : "Show"} tickets of ${s.epic.key}`}>
              {open ? "Hide" : "Show"} {parts.map(([n, one, many]) => plural(n, one, many)).join(", ")}</button>
          : <span className="muted small">{s.epic.children.length ? "No matching tickets" : "No tickets"}</span>}
        <Status t={s.epic} />
      </div>
      {open && s.kids.length > 0 && <Kinds list={s.kids} covered={on} picked={picked} onTicket={onTicket} />}
    </li>
  );
}

/** Tickets under a heading per type. `covered`: their Epic is ticked, so they are part of it. */
export function Kinds({ list, covered, picked, onTicket }: {
  list: (TicketRow | LooseRow)[]; covered: boolean; picked: Set<string>; onTicket: (t: TicketRow, on: boolean) => void;
}) {
  return (
    <div className="epic__kids">
      {KINDS.map(([kind, title]) => {
        const rows = list.filter((t) => t.kind === kind);
        return rows.length > 0 && (
          <div key={kind}>
            <h4>{title}</h4>
            <ul>
              {rows.map((k) => (
                <li key={k.key} className="ticket ticket--child">
                  <label className="check">
                    <input type="checkbox" checked={covered || picked.has(k.key)} disabled={covered} onChange={(e) => onTicket(k, e.target.checked)} />
                    <span><strong>{k.key}</strong> {k.summary}</span>
                  </label>
                  <span className="muted small">{covered ? "Included with the Epic" : "parent_key" in k ? (k.parent_key ? `Under ${k.parent_key} ${k.parent_summary ?? ""}` : "No Epic") : ""}</span>
                  <Status t={k} />
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </div>
  );
}

const Status = ({ t }: { t: TicketRow }) => <span className={`st st--${t.status_group}`}>{statusOf(t)}</span>;
