import { useEffect, useId, useState } from "react";
import { api } from "../api";
import type { GapEarlier, GapResult, GapTicket, SimilarTicket, TicketDraft } from "../types";
import { ConfirmDialog } from "./ConfirmDialog";

const WHY = { false_positive: "False positive", not_needed: "Not needed" } as const;
const day = (s: string) => new Date(s).toLocaleDateString();
const isGap = (g: GapResult) => !["implemented", "unchecked"].includes(g.override?.classification ?? g.classification);

type Open = { kind: "ticket" | "link" } | { kind: "dismiss"; from?: GapEarlier };

/** What a person does about one result: create a ticket, link one, or dismiss it. Nothing is sent before they confirm it. */
export function GapActions({ g, runId, fid, reload, onSettings }: { g: GapResult; runId: string; fid: string; reload: () => Promise<void>; onSettings: () => void }) {
  const id = g.requirement.replace("REQ:", "");
  const [open, setOpen] = useState<Open | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const d = g.dismissed;
  async function takeBack(action: string) {
    setError(null);
    try { await api.undoGapAction(runId, fid, id, action); await reload(); } catch (e) { setError((e as Error).message); }
  }
  async function linkNow(key: string) {
    setError(null);
    try { await api.linkTicket(runId, fid, id, { key }); await reload(); } catch (e) { setError((e as Error).message); }
  }
  const p = { g, id, runId, fid, reload, onClose: () => setOpen(null), onSettings };
  return (
    <div className="gap-do">
      {g.tickets.map((t) => <Ticket key={t.id} t={t} gap={isGap(g) && !d} onRemove={() => takeBack(t.id)} />)}
      {d ? (
        <p className="small"><strong>{WHY[d.why]}.</strong> {d.reason} <span className="muted">Dismissed by {d.by} on {day(d.at)}{d.earlier_run ? ", in an earlier run" : ""}.</span>{" "}
          <button type="button" className="link" onClick={() => takeBack(d.id)}>Count it again</button></p>
      ) : (
        <>
          {g.earlier.map((e) => (
            <p key={e.id} className="small gap-do__hint">{e.kind === "ticket"
              ? <>A similar requirement has the ticket <strong>{e.key}</strong>. {e.tool === "jira" && <button type="button" className="link" onClick={() => linkNow(e.key)}>Link it here too</button>}</>
              : <>A similar requirement was dismissed before by {e.by}: “{e.reason}” <button type="button" className="link" onClick={() => setOpen({ kind: "dismiss", from: e })}>Dismiss this one too</button></>}
              {" "}<span className="muted">It said: “{e.text}”</span></p>
          ))}
          <div className="gap-do__buttons">
            <button type="button" className="secondary small" onClick={() => setOpen({ kind: "ticket" })}>{g.tickets.length ? "Create another ticket" : "Create ticket"}</button>
            <button type="button" className="secondary small" onClick={() => setOpen({ kind: "link" })}>Link existing ticket</button>
            <button type="button" className="secondary small" onClick={() => setOpen({ kind: "dismiss" })}>Dismiss / false positive</button>
          </div>
        </>
      )}
      {note && <p className="small warn-text" role="status">{note}</p>}
      {error && <p className="field__error" role="alert">{error}</p>}
      {open?.kind === "ticket" && <CreateTicket {...p} onNote={setNote} />}
      {open?.kind === "link" && <LinkTicket {...p} />}
      {open?.kind === "dismiss" && <Dismiss {...p} from={open.from} />}
    </div>
  );
}

function Ticket({ t, gap, onRemove }: { t: GapTicket; gap: boolean; onRemove: () => void }) {
  return (
    <p className="small gap-do__ticket">
      {t.url ? <a href={t.url} target="_blank" rel="noreferrer">{t.key}</a> : <strong>{t.key}</strong>}
      {t.status && <span className={`status ${t.closed ? "gap--implemented" : "gap--partial"}`}>{t.status}</span>}
      <span>{t.title}</span>
      <span className="muted">{t.origin === "created" ? "Created" : "Linked"} by {t.by} on {day(t.at)}{t.mock && ", example data"}</span>
      <button type="button" className="link" aria-label={`Remove the link to ${t.key}`} onClick={onRemove}>Remove link</button>
      {t.closed && gap && <span className="warn-text">The ticket is closed, but the gap is still found.</span>}
    </p>
  );
}

type Props = { g: GapResult; id: string; runId: string; fid: string; reload: () => Promise<void>; onClose: () => void; onSettings: () => void };

/** Tickets that may be about the same thing. Searched by words, so a person decides. */
function Similar({ runId, fid, id, search, onLink, quiet }: { runId: string; fid: string; id: string; search?: boolean; onLink: (key: string) => Promise<void>; /** Say nothing when none is found. */ quiet?: boolean }) {
  const [words, setWords] = useState("");
  const [closed, setClosed] = useState(false);
  const [res, setRes] = useState<{ rows: SimilarTicket[]; words: string; error: string | null; mock: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [linking, setLinking] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function look(w = words, c = closed) {
    setBusy(true);
    setError(null);
    try { setRes(await api.similarTickets(runId, fid, id, w.trim(), c)); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  useEffect(() => { void look(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  async function link(key: string) {
    setLinking(key);
    setError(null);
    try { await onLink(key); } catch (e) { setError((e as Error).message); setLinking(null); }
  }
  const problem = error ?? res?.error;
  const list = (res?.rows.length ?? 0) > 0 && (
    <ul className="similar">{res!.rows.map((r) => (
      <li key={r.key}>
        <div>{r.url ? <a href={r.url} target="_blank" rel="noreferrer">{r.key}</a> : <strong>{r.key}</strong>} {r.title}
          <p className="small muted">{[r.type, r.status, r.updated && `changed ${day(r.updated)}`, r.shared != null && `${r.shared} of ${r.of} words in common`].filter(Boolean).join(", ")}</p></div>
        {r.linked ? <span className="small muted">Linked</span>
          : <button type="button" className="secondary small" disabled={!!linking} onClick={() => link(r.key)}>{linking === r.key ? "Linking…" : "Link this ticket"}</button>}
      </li>
    ))}</ul>
  );
  if (quiet) {
    if (problem) return <p className="small warn-text">It could not be checked whether a similar ticket exists. {problem}</p>;
    if (!res) return <p className="small muted" role="status"><span className="spinner" aria-hidden="true" /> Looking for similar open tickets…</p>;
    return list ? <div className="notice notice--warn small"><p><strong>These open tickets may be about the same.</strong> Link one instead of creating a second.</p>{list}</div>
      : <p className="small muted">No similar open ticket was found in Jira.</p>;
  }
  return (
    <>
      {search && (
        <form className="decide__row" onSubmit={(e) => { e.preventDefault(); void look(); }}>
          <input aria-label="Key or words" placeholder="Key such as KB-123, or words of the title" value={words} onChange={(e) => setWords(e.target.value)} />
          <button type="submit" className="secondary" disabled={busy}>{busy ? "Searching…" : "Search"}</button>
          <label className="check small"><input type="checkbox" checked={closed} onChange={(e) => { setClosed(e.target.checked); void look(words, e.target.checked); }} /><span>Closed tickets too</span></label>
        </form>
      )}
      {problem && <p className="field__error" role="alert">{problem}</p>}
      {!res && !problem && <p className="small muted" role="status"><span className="spinner" aria-hidden="true" /> Searching Jira…</p>}
      {res && !problem && !list && <p className="small muted">{closed ? "No ticket" : "No open ticket"} with similar words was found{res.words && ` (searched: ${res.words})`}. Type a key or other words.</p>}
      {list && !words.trim() && <p className="small muted">{closed ? "Tickets" : "Open tickets"} with words of this requirement, the closest first. Read the ticket before you link it.</p>}
      {list}
    </>
  );
}

function CreateTicket({ g, id, runId, fid, reload, onClose, onSettings, onNote }: Props & { onNote: (s: string | null) => void }) {
  const uid = useId();
  const [d, setD] = useState<TicketDraft | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [criteria, setCriteria] = useState("");
  const [picture, setPicture] = useState(true);
  const [copied, setCopied] = useState(false);
  useEffect(() => { api.ticketDraft(runId, fid, id).then((x) => { setD(x); setCriteria(x.criteria.join("\n")); }).catch((e) => setError((e as Error).message)); }, [runId, fid, id]);
  const set = (p: Partial<TicketDraft>) => setD((x) => ({ ...x!, ...p }));
  const rows = criteria.split("\n").map((c) => c.replace(/^\s*[-*]\s+/, "").trim()).filter(Boolean);
  const ready = !!d?.where.ready;
  const text = d ? [d.title, d.description, ...(rows.length ? [`## Acceptance criteria\n${rows.map((r) => `- ${r}`).join("\n")}`] : []), ...(d.evidence.trim() ? [`## Evidence\n${d.evidence}`] : [])].join("\n\n") : "";
  async function send() {
    if (!ready) {
      try { await navigator.clipboard.writeText(text); } catch { throw new Error("The browser did not allow copying. Mark the text and copy it by hand."); }
      setCopied(true);
      throw new Error("");       // the dialog stays open
    }
    const r = await api.createTicket(runId, fid, id, { title: d!.title, description: d!.description, criteria: rows, evidence: d!.evidence, picture: picture && !!d!.picture, parent: d!.parent, again: g.tickets.length > 0 });
    onNote(r.warning);
    await reload();
  }
  return (
    <ConfirmDialog wide safe title="Create ticket" confirm={!d ? "Create ticket" : ready ? `Create ticket in ${d.where.name}` : copied ? "Copied" : "Copy the text"} working={ready ? "Creating…" : "Copying…"}
      blocked={!d || d.title.trim().length < 3 || !d.description.trim()} onConfirm={send} onClose={onClose}>
      {error && <p className="field__error" role="alert">{error}</p>}
      {!d && !error && <p className="muted">Preparing the ticket…</p>}
      {d && (
        <>
          <p className="small muted">This is a proposal from the requirement and the result. Read it and change what you want. Nothing is sent before you press the button below.</p>
          {!ready && <div className="notice notice--warn small"><p>{d.where.why} You can copy the text, or choose the tool first.</p>
            <button type="button" className="secondary small" onClick={onSettings}>Open the ticket settings</button></div>}
          {d.where.mock && <p className="notice notice--warn small">The ticketing tool is not connected, so no real ticket is created.</p>}
          {d.where.tool === "jira" && <Similar quiet runId={runId} fid={fid} id={id} onLink={async (key) => { await api.linkTicket(runId, fid, id, { key }); await reload(); onClose(); }} />}
          <Field id={`${uid}-t`} label="Title"><input id={`${uid}-t`} maxLength={250} value={d.title} onChange={(e) => set({ title: e.target.value })} /></Field>
          <Field id={`${uid}-d`} label="Description"><textarea id={`${uid}-d`} rows={8} value={d.description} onChange={(e) => set({ description: e.target.value })} /></Field>
          <Field id={`${uid}-a`} label="Acceptance criteria" hint={d.own_criteria ? "One on each line." : "One on each line. The requirement has none of its own, so its sentence is used. Make it testable."}>
            <textarea id={`${uid}-a`} rows={Math.min(8, Math.max(3, rows.length + 1))} value={criteria} onChange={(e) => setCriteria(e.target.value)} /></Field>
          <Field id={`${uid}-e`} label="Code and screen evidence" hint="Remove code that should not be in the ticketing tool."><textarea id={`${uid}-e`} rows={7} value={d.evidence} onChange={(e) => set({ evidence: e.target.value })} /></Field>
          {d.picture && (
            <div className="field">
              <label className="check"><input type="checkbox" checked={picture} onChange={(e) => setPicture(e.target.checked)} /><span>Attach the picture of the screen <span className="small muted">Check that it shows no personal data.</span></span></label>
              {picture && <img className="ticket-shot" src={api.diagramUrl(runId, d.picture)} alt="The screen that will be attached" />}
            </div>
          )}
          {ready && d.where.tool === "jira" && (
            <p className="small">Type: {d.where.type}{d.where.labels?.length ? `, labels: ${d.where.labels.join(", ")}` : ""}
              {d.parents.length > 0 && <>, under <select aria-label="Epic" value={d.parent ?? ""} onChange={(e) => set({ parent: e.target.value || null })}>
                <option value="">no Epic</option>{d.parents.map((x) => <option key={x.key} value={x.key}>{x.key} {x.name}</option>)}</select></>}</p>
          )}
        </>
      )}
    </ConfirmDialog>
  );
}

function Field({ id, label, hint, children }: { id: string; label: string; hint?: string; children: React.ReactNode }) {
  return <div className="field"><label htmlFor={id}>{label}</label>{children}{hint && <p className="field__hint">{hint}</p>}</div>;
}

function LinkTicket({ id, runId, fid, reload, onClose }: Props) {
  const [other, setOther] = useState(false);
  const [key, setKey] = useState("");
  const [url, setUrl] = useState("");
  const link = async (body: { key: string; url?: string; other?: boolean }) => { await api.linkTicket(runId, fid, id, body); await reload(); };
  return (
    <ConfirmDialog wide safe title="Link existing ticket" confirm={other ? "Link this ticket" : null} working="Linking…" blocked={!key.trim()} onConfirm={() => link({ key, url, other: true })} onClose={onClose}>
      <p className="small muted">The link is kept in this app. Nothing is changed in the ticket.</p>
      <div className="checks">
        <label className="check"><input type="radio" name="where" checked={!other} onChange={() => setOther(false)} /><span>Jira</span></label>
        <label className="check"><input type="radio" name="where" checked={other} onChange={() => setOther(true)} /><span>Another tool</span></label>
      </div>
      {other ? (
        <>
          <Field id="lt-k" label="Number of the ticket"><input id="lt-k" maxLength={120} value={key} onChange={(e) => setKey(e.target.value)} /></Field>
          <Field id="lt-u" label="Address (optional)"><input id="lt-u" inputMode="url" maxLength={1000} placeholder="https://…" value={url} onChange={(e) => setUrl(e.target.value)} /></Field>
        </>
      ) : <Similar search runId={runId} fid={fid} id={id} onLink={async (k) => { await link({ key: k }); onClose(); }} />}
    </ConfirmDialog>
  );
}

function Dismiss({ g, id, runId, fid, reload, onClose, from }: Props & { from?: GapEarlier }) {
  const [why, setWhy] = useState<"false_positive" | "not_needed">(from?.why ?? "false_positive");
  const [reason, setReason] = useState(from?.reason ?? "");
  return (
    <ConfirmDialog safe title="Dismiss or mark as false positive" confirm="Dismiss" working="Saving…" blocked={reason.trim().length < 3}
      onConfirm={async () => { await api.dismissGap(runId, fid, id, why, reason); await reload(); }} onClose={onClose}>
      <p className="small">{g.text}</p>
      <div className="gap-amount">
        <label className="check"><input type="radio" name="why" checked={why === "false_positive"} onChange={() => setWhy("false_positive")} /><span>False positive <span className="small muted">The result is wrong: there is no gap.</span></span></label>
        <label className="check"><input type="radio" name="why" checked={why === "not_needed"} onChange={() => setWhy("not_needed")} /><span>Not needed <span className="small muted">The gap is real, but nobody will close it.</span></span></label>
      </div>
      <Field id="dg-r" label="Reason" hint="Shown here, in the report and in the SDD, and again in the next run while the requirement has the same wording.">
        <textarea id="dg-r" rows={3} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
    </ConfirmDialog>
  );
}
