import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { useLoad } from "../components/useLoad";
import { usePaged } from "../components/Listing";
import { day, di, type Meeting, type Suggested } from "./client";
import { confirmThen, fileToText, useAct } from "./common";
import { NotesPreview } from "../components/FullScreen";

const today = () => new Date().toISOString().slice(0, 10);
const many = (n: number | undefined, word: string) => `${n ?? 0} ${word}${n === 1 ? "" : "s"}`;
const blank = { title: "", kind: "meeting", held_on: today(), period_id: "", attendees: "", notes: "" };

/** Meeting notes or Teams transcripts; the action items, decisions and risks found in them; actions proposed as work items. */
export function Meetings({ ws, can, onDecisions, defaultKinds, onSaved }: { ws: string; can: Set<string>; onDecisions: () => void;
  /** The kind a new meeting starts with: the first of these that the project offers (Requirement Intelligence: requirements workshop, discovery). */
  defaultKinds?: string[];
  /** After a meeting was added, changed or deleted. */
  onSaved?: () => void;
}) {
  const list = useLoad(() => di.meetings(ws), [ws]);
  const page = usePaged(list.data?.meetings ?? [], "di-meetings");
  const periods = useLoad(() => di.periods(ws), [ws]);
  const cfg = useLoad(() => di.config(ws), [ws]);
  const kinds = (cfg.data?.settings.find((s) => s.key === "meetings.kinds")?.value as string[] | undefined) ?? ["meeting"];
  const kindFirst = defaultKinds?.find((k) => kinds.includes(k));
  const fresh = () => ({ ...blank, kind: kindFirst ?? blank.kind });
  const [f, setF] = useState(blank);
  // the kinds come from the settings, after the first render
  useEffect(() => { if (kindFirst && !edit) setF((x) => (x.kind === blank.kind && !x.title ? { ...x, kind: kindFirst } : x)); }, [kindFirst]); // eslint-disable-line react-hooks/exhaustive-deps
  const [vtt, setVtt] = useState<string | null>(null);
  const [edit, setEdit] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const { act, banner, busy } = useAct(async () => { await list.reload(); onSaved?.(); });
  const work = can.has("delivery_work");
  const save = (e: FormEvent) => {
    e.preventDefault();
    const body = { ...f, period_id: f.period_id || null, attendees: f.attendees.split(",").map((s) => s.trim()).filter(Boolean), transcript_vtt: vtt };
    void act(() => (edit ? di.changeMeeting(ws, edit, body) : di.addMeeting(ws, body)), (m: Meeting) => `Saved. Found ${m.counts.actions} action item(s), ${m.counts.decisions} decision(s), ${m.counts.risks} risk(s).`)
      .then((m) => { if (m) { setF(fresh()); setVtt(null); setEdit(null); setOpen(m.id); } });
  };
  const startEdit = async (id: string) => {
    const m = await di.meeting(ws, id);
    setEdit(id);
    setF({ title: m.title, kind: m.kind, held_on: m.held_on, period_id: m.period_id ?? "", attendees: m.attendees.join(", "), notes: m.notes ?? "" });
  };
  return (
    <div>
      {banner}
      <h2 className="settings__h">Meetings</h2>
      <p className="muted small">Write lines such as <code>Action: … @person by 2027-01-15</code>, <code>Decision: …</code>, <code>Risk: …</code>; they are found by fixed rules, with their line.
        Action items become work items only when somebody approves the proposal in Decisions.</p>
      {(list.data?.meetings ?? []).length === 0 ? <p className="muted">No meeting yet. Use Add a meeting below to paste the notes, or upload a Teams transcript (.vtt).</p> : <div className="table-wrap"><table>
        <thead><tr><th>Held</th><th>Meeting</th><th>Kind</th><th>Found</th><th>Source</th><th /></tr></thead>
        <tbody>{page.rows.map((m) => <>
          <tr key={m.id}><td className="nowrap">{day(m.held_on)}</td><td>{m.title}</td><td>{m.kind}</td><td className="small">{many(m.counts.actions, "action")} · {many(m.counts.decisions, "decision")} · {many(m.counts.risks, "risk")}</td><td>{m.source}</td>
            <td className="nowrap"><button type="button" className="link" onClick={() => setOpen(open === m.id ? null : m.id)}>{open === m.id ? "Close" : "View"}</button>{" "}
              <NotesPreview title={m.title} label="Preview" load={async () => (await di.meeting(ws, m.id)).notes ?? ""} />{" "}
              {work && <><button type="button" className="di-editbtn" onClick={() => void startEdit(m.id)}>Edit</button>{" "}
                <button type="button" className="link bad" onClick={() => confirmThen(`Delete the notes of ${m.title}? Work items made from them stay.`, () => void act(() => di.deleteMeeting(ws, m.id), "Deleted."))}>Delete</button></>}</td></tr>
          {open === m.id && <tr key={`${m.id}-v`} className="row-open"><td colSpan={6}><MeetingView ws={ws} id={m.id} work={work} busy={busy} act={act} onDecisions={onDecisions} /></td></tr>}
        </>)}</tbody></table>{page.pager}</div>}
      {work && <form className="panel di-edit" onSubmit={save}>
        <h3>{edit ? "Change the meeting" : "Add a meeting"}</h3>
        <div className="di-fields">
          <label className="field"><span>Title</span><input required minLength={3} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
          <label className="field"><span>Kind</span><select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>{kinds.map((k) => <option key={k}>{k}</option>)}</select></label>
          <label className="field"><span>Held on</span><input type="date" max={today()} value={f.held_on} onChange={(e) => setF({ ...f, held_on: e.target.value })} /></label>
          <label className="field"><span>Sprint or period</span><select value={f.period_id} onChange={(e) => setF({ ...f, period_id: e.target.value })}><option value="">None</option>
            {(periods.data?.periods ?? []).map((p) => <option key={p.id} value={p.id}>{p.kind}: {p.name}</option>)}</select></label>
          <label className="field"><span>Attendees</span><input value={f.attendees} placeholder="comma separated" onChange={(e) => setF({ ...f, attendees: e.target.value })} /></label>
          <label className="field"><span>Teams transcript (.vtt)</span><input type="file" accept=".vtt,.txt" onChange={async (e: ChangeEvent<HTMLInputElement>) => { const file = e.target.files?.[0]; setVtt(file ? await fileToText(file) : null); }} /></label>
        </div>
        <label className="field"><span>Notes</span><textarea rows={8} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} placeholder={"Action: write the OTP service @asha by 2027-01-20\nDecision: the SMS gateway is Acme\nRisk: the bank API is late"} /></label>
        <div className="di-inline"><button type="submit" className="primary" disabled={busy}>{edit ? "Save" : "Add"}</button>{edit && <button type="button" className="link" onClick={() => { setEdit(null); setF(fresh()); }}>Cancel</button>}
          {vtt && <span className="muted small">The transcript is added to the notes.</span>}</div>
      </form>}
    </div>
  );
}

function MeetingView({ ws, id, work, busy, act, onDecisions }: { ws: string; id: string; work: boolean; busy: boolean; act: <T>(f: () => Promise<T>, d?: string | ((r: T) => string)) => Promise<T | undefined>; onDecisions: () => void }) {
  const { data, reload } = useLoad(() => di.meeting(ws, id), [id]);
  const [pick, setPick] = useState<number[] | null>(null);
  const [mpick, setMpick] = useState<number[] | null>(null);
  const [asking, setAsking] = useState(false);
  if (!data?.extracted) return null;
  const ex = data.extracted;
  const chosen = pick ?? ex.actions.map((a) => a.line);
  const sug: Suggested | undefined = ex.suggested;
  const mchosen = mpick ?? (sug?.actions ?? []).map((a) => a.line);
  const ask = async () => { setAsking(true); try { await act(() => di.suggestMeeting(ws, id), (r: { suggested: Suggested }) => `The local model ${r.suggested.model} suggested ${r.suggested.actions.length} more action item(s); ${r.suggested.dropped.length} left out because they were not in the notes.`); reload(); setMpick(null); } finally { setAsking(false); } };
  return (
    <div className="di-detail">
      <p className="small muted">Attendees: {data.attendees.join(", ") || "–"}</p>
      <h4>Action items</h4>
      {ex.actions.length === 0 ? <p className="muted small">None found.</p> : <ul className="plain-list small">{ex.actions.map((a) => <li key={a.line}>
        {work && <input type="checkbox" aria-label={`Propose line ${a.line}`} checked={chosen.includes(a.line)} onChange={() => setPick(chosen.includes(a.line) ? chosen.filter((x) => x !== a.line) : [...chosen, a.line])} />}{" "}
        <strong>{a.title}</strong>{a.assignee && <> · {a.assignee}</>}{a.due_on && <> · due {day(a.due_on)}</>} <span className="muted">(line {a.line})</span></li>)}</ul>}
      {work && ex.actions.length > 0 && <button type="button" disabled={busy || !chosen.length} onClick={() => void act(() => di.proposeActions(ws, id, chosen), "Proposed. It waits in Decisions.").then((d) => d && onDecisions())}>
        Propose {chosen.length} as work items</button>}
      <h4>Suggested by the local model</h4>
      {!sug && <p className="muted small">The rules only see lines that start with Action:, Decision: or Risk:. A local model can read the rest; each suggestion must quote the notes, and you choose what to propose.</p>}
      {sug && <>
        <p className="muted small">By {sug.model}, {day(sug.at.slice(0, 10))}. Owners are kept only when they are attendees or in the team; dates only when they are after the meeting.
          {sug.dropped.length > 0 && <> Left out: {sug.dropped.map((x) => `${x.title} (${x.why})`).join("; ")}.</>}</p>
        {sug.actions.length === 0 ? <p className="muted small">No more action items.</p> : <ul className="plain-list small">{sug.actions.map((a) => <li key={a.line}>
          {work && <input type="checkbox" aria-label={`Propose suggestion on line ${a.line}`} checked={mchosen.includes(a.line)} onChange={() => setMpick(mchosen.includes(a.line) ? mchosen.filter((x) => x !== a.line) : [...mchosen, a.line])} />}{" "}
          <span className="pill">model</span> <strong>{a.title}</strong>{a.assignee ? <> · {a.assignee}</> : a.owner_said ? <> · <span className="muted">owner “{a.owner_said}” not in the team</span></> : null}
          {a.due_on && <> · due {day(a.due_on)}</>} <span className="muted">(line {a.line}: “{a.text}”)</span></li>)}</ul>}
        {[...sug.decisions.map((x) => ["Decision", x] as const), ...sug.risks.map((x) => ["Risk", x] as const)].length > 0 && <ul className="small">
          {sug.decisions.map((x) => <li key={`d${x.line}`}><span className="pill">model</span> Decision: {x.text} <span className="muted">(line {x.line})</span></li>)}
          {sug.risks.map((x) => <li key={`r${x.line}`}><span className="pill">model</span> Risk: {x.text} <span className="muted">(line {x.line})</span></li>)}</ul>}
        {work && sug.actions.length > 0 && <button type="button" disabled={busy || !mchosen.length} onClick={() => void act(() => di.proposeActions(ws, id, [], mchosen), "Proposed. It waits in Decisions.").then((d) => d && onDecisions())}>
          Propose {mchosen.length} suggestion(s) as work items</button>}
      </>}
      {work && <p><button type="button" disabled={busy || asking} onClick={() => void ask()}>{asking ? "The local model is reading the notes…" : sug ? "Ask the local model again" : "Ask the local model"}</button></p>}
      <h4>Decisions</h4>{ex.decisions.length === 0 ? <p className="muted small">None found.</p> : <ul className="small">{ex.decisions.map((x) => <li key={x.line}>{x.text} <span className="muted">(line {x.line})</span></li>)}</ul>}
      <h4>Risks</h4>{ex.risks.length === 0 ? <p className="muted small">None found.</p> : <ul className="small">{ex.risks.map((x) => <li key={x.line}>{x.text} <span className="muted">(line {x.line})</span></li>)}</ul>}
      <details><summary className="small">Notes</summary><pre className="small di-pre">{data.notes}</pre></details>
    </div>
  );
}
