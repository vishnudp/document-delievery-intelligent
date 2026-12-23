import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import type { EpicRow, Feature, IssueSearch, TicketRow } from "../types";
import { Epic, Kinds } from "./FeatureChecklist";

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** Everything in Jira that could belong to a feature, to tick. Several ticked issues are documented as one feature. */
export function IssuePicker({ runId, f, busy, onUse }: {
  runId: string; f: Feature; busy: boolean; onUse: (keys: string[], name: string) => void;
}) {
  const start = f.input_label;
  const [q, setQ] = useState(start);
  const [asked, setAsked] = useState({ q: start, refresh: false });
  const [data, setData] = useState<IssueSearch | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [name, setName] = useState(f.jira_issues.length ? f.name ?? start : start);
  // what is ticked stays ticked when other words are searched
  const [picks, setPicks] = useState<Set<string>>(() => new Set(f.jira_issues.length ? f.jira_issues.map((i) => i.key) : f.jira_key ? [f.jira_key] : []));

  useEffect(() => {
    let live = true;
    setLoading(true);
    setError(null);
    api.possibleIssues(runId, f.id, asked.q, asked.refresh)
      .then((r) => { if (live) setData(r); })
      .catch((e) => { if (live) { setData(null); setError((e as Error).message); } })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [runId, f.id, asked]);

  const epics = data?.epics ?? [];
  const tickets = data?.tickets ?? [];
  const under = epics.reduce((n, e) => n + e.children.length, 0);
  const shownKeys = useMemo(() => new Set([...epics.flatMap((e) => [e.key, ...e.children.map((k) => k.key)]), ...tickets.map((t) => t.key)]), [data]); // eslint-disable-line react-hooks/exhaustive-deps
  const elsewhere = [...picks].filter((k) => !shownKeys.has(k));
  const withTickets = epics.filter((e) => e.children.length > 0);

  /** An Epic brings its tickets, so single ticks under it are dropped. */
  const tickEpics = (es: EpicRow[], on: boolean) => setPicks((p) => {
    const n = new Set(p);
    es.forEach((e) => { e.children.forEach((k) => on && n.delete(k.key)); if (on) n.add(e.key); else n.delete(e.key); });
    return n;
  });
  const tick = (ts: TicketRow[], on: boolean) => setPicks((p) => {
    const n = new Set(p);
    ts.forEach((t) => (on ? n.add(t.key) : n.delete(t.key)));
    return n;
  });
  const nEpics = epics.filter((e) => picks.has(e.key)).length;
  const nTickets = tickets.filter((t) => picks.has(t.key)).length;

  return (
    <fieldset className="decide__group issuepick">
      <legend>Possible matches in Jira</legend>
      <div className="issues__search">
        <label className="sr-only" htmlFor={`iq-${f.id}`}>Words in the title</label>
        <input id={`iq-${f.id}`} value={q} onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && q.trim()) { e.preventDefault(); setAsked({ q: q.trim(), refresh: false }); } }} />
        <button type="button" className="secondary" disabled={loading || !q.trim()} onClick={() => setAsked({ q: q.trim(), refresh: asked.q === q.trim() })}>Search Jira</button>
      </div>
      <p className="muted small">Finds titles that contain all of these words. Use fewer words to find more, for example “event”.</p>
      {loading && <p className="muted"><span className="spinner spinner--inline" aria-hidden="true" /> Searching Jira…</p>}
      {error && <p className="field__error" role="alert">{error}</p>}
      {data && !loading && (
        <>
          {data.error && <p className="small warn-text">Some tickets could not be read: {data.error}</p>}
          {data.truncated && <p className="small warn-text">Jira has more matches than are listed here. Add a word to narrow the search.</p>}
          <div className="row-actions">
            <button type="button" className="link" disabled={!epics.length} onClick={() => tickEpics(epics, true)}>Select all {plural(epics.length, "Epic")}</button>
            <button type="button" className="link" disabled={!picks.size} onClick={() => setPicks(new Set())}>Clear selection</button>
            {withTickets.length > 0 && <button type="button" className="link" onClick={() => setOpen(open.size ? new Set() : new Set(withTickets.map((e) => e.key)))}>
              {open.size ? "Collapse all" : "Expand all"}</button>}
            <span className="muted">{plural(epics.length, "Epic")} with {plural(under, "ticket")}, {plural(tickets.length, "other ticket")}</span>
          </div>
          {!epics.length && !tickets.length && <p className="muted">No Epic or ticket has these words in its title.</p>}
          {epics.length > 0 && (
            <section className="issues__list" aria-label="Epics">
              <h3><label className="check">
                <input type="checkbox" checked={nEpics === epics.length} ref={(el) => { if (el) el.indeterminate = nEpics > 0 && nEpics < epics.length; }}
                  onChange={(e) => tickEpics(epics, e.target.checked)} />
                <span>Epics <span className="muted small">{nEpics} of {epics.length} selected. An Epic includes all of its tickets.</span></span></label></h3>
              <ul>
                {epics.map((e) => <Epic key={e.key} s={{ epic: e, own: true, kids: e.children }} open={open.has(e.key)} picked={picks}
                  onToggle={() => setOpen((o) => { const n = new Set(o); if (!n.delete(e.key)) n.add(e.key); return n; })}
                  onEpic={(on) => tickEpics([e], on)} onTicket={(t, on) => tick([t], on)} />)}
              </ul>
            </section>
          )}
          {tickets.length > 0 && (
            <section className="issues__list loose" aria-label="Other tickets">
              <h3><label className="check">
                <input type="checkbox" checked={nTickets === tickets.length} ref={(el) => { if (el) el.indeterminate = nTickets > 0 && nTickets < tickets.length; }}
                  onChange={(e) => tick(tickets, e.target.checked)} />
                <span>Other tickets <span className="muted small">{nTickets} of {tickets.length} selected</span></span></label></h3>
              <Kinds list={tickets} covered={false} picked={picks} onTicket={(t, on) => tick([t], on)} />
            </section>
          )}
        </>
      )}
      {elsewhere.length > 0 && !loading && <p className="small">Also selected: {elsewhere.map((k) => (
        <button key={k} type="button" className="link" aria-label={`Remove ${k}`} onClick={() => setPicks((p) => new Set([...p].filter((x) => x !== k)))}>{k} ×</button>))}</p>}
      <div className="issues__use">
        {picks.size > 1 && (
          <label className="inline-field">Feature name
            <input value={name} maxLength={300} onChange={(e) => setName(e.target.value)} /></label>
        )}
        <button type="button" className="primary" disabled={busy || !picks.size || (picks.size > 1 && !name.trim())} onClick={() => onUse([...picks], name.trim())}>
          {busy ? "Reading from Jira…" : picks.size > 1 ? `Use ${picks.size} issues as one feature` : picks.size ? `Use ${[...picks][0]}` : "Tick at least one issue"}</button>
      </div>
    </fieldset>
  );
}
