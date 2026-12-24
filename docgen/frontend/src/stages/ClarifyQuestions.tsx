import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { ClarifyAnswer, ClarifyBody, ClarifyChannel, Clarifications } from "../types";

const CHANNEL: Record<string, string> = { meeting: "Meeting", email: "Email", call: "Call", chat: "Chat", document: "Document", other: "Other" };
const TYPES = [["functional", "Functional"], ["business", "Business"], ["non_functional", "Non-functional"], ["constraint", "Constraint"]] as const;
const today = () => new Date().toISOString().slice(0, 10);

/** Requirement runs, between Consolidate the requirements (step 9) and Approve the requirements (step 10): the answer to each open
 * question, who gave it, when and how. An answer can add a requirement, which the product owner reviews in step 10. No model is asked. */
export function ClarifyQuestions({ runId, after, before, onChanged, onGoto }: {
  runId: string; /** shown numbers of steps 9 and 10 */ after: string; before: string;
  onChanged: () => void; onGoto: (no: number) => void;
}) {
  const [data, setData] = useState<Clarifications | null>(null);
  const [error, setError] = useState("");
  const [onlyOpen, setOnlyOpen] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);     // `${feature id}|${question}`
  const load = useCallback(async () => {
    try { setData(await api.clarifications(runId)); setError(""); } catch (e) { setError((e as Error).message); }
  }, [runId]);
  useEffect(() => { void load(); }, [load]);
  const done = async () => { setEditing(null); await load(); onChanged(); };
  const locked = data?.why_locked ?? null;
  const total = (data?.open ?? 0) + (data?.answered ?? 0);

  return (
    <section className="panel clarify">
      <header className="panel__head">
        <p className="panel__step">Between step {after} and step {before}</p>
        <h1>Clarify open questions</h1>
        <p className="lede">Step {after} lists what the inputs leave open: missing decisions, questions asked in meetings and contradictions.
          Record each answer here, who gave it, when and how. An answer can add a requirement: the product owner accepts or rejects it in
          step {before}, like every other. Unanswered questions do not stop the approval; they appear in the documents as open questions.
          No model is asked.</p>
      </header>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {locked && <p className="notice notice--warn small">{locked}</p>}
      {data && (
        <div className="clarify__bar">
          <p className="small"><strong>{data.open}</strong> open, <strong>{data.answered}</strong> answered{total ? "" : ": step " + after + " found no open questions"}.</p>
          {total > 0 && <label className="small"><input type="checkbox" checked={onlyOpen} onChange={(e) => setOnlyOpen(e.target.checked)} /> Only the open ones</label>}
        </div>
      )}
      {data?.features.filter((f) => f.questions.length).map((f) => {
        const qs = f.questions.filter((q) => !onlyOpen || (!q.answer && q.asked));
        const open = f.questions.filter((q) => q.asked && !q.answer).length;
        return (
          <details key={f.feature.id} className="accordion" open>
            <summary><strong>{f.feature.label}</strong> <span className="small muted">{open ? `${open} open` : "all answered"} · {f.questions.length} question(s)</span></summary>
            {!qs.length && <p className="small muted">No open questions here.</p>}
            <ol className="clarify__list">
              {qs.map((q) => {
                const key = `${f.feature.id}|${q.question}`;
                return (
                  <li key={key} className={`clarify__q${q.answer ? " is-answered is-discussed" : ""}`}>
                    <p className="clarify__text">{q.question}</p>
                    {!q.asked && <p className="small muted">Step {after} no longer asks this, since it ran again. The answer is kept.</p>}
                    {editing === key
                      ? <AnswerForm runId={runId} fid={f.feature.id} question={q.question} had={q.answer} channels={data.channels}
                          onDone={done} onCancel={() => setEditing(null)} />
                      : q.answer ? <Answered a={q.answer} runId={runId} locked={!!locked} onChange={() => setEditing(key)} onDone={done} />
                        : !locked && <button type="button" className="secondary small" onClick={() => setEditing(key)}>Answer</button>}
                  </li>
                );
              })}
            </ol>
          </details>
        );
      })}
      <div className="actions">
        <button type="button" onClick={() => onGoto(10)}>Go to step {before}: Approve the requirements</button>
        <button type="button" className="link" onClick={() => onGoto(9)}>Back to step {after}</button>
      </div>
    </section>
  );
}

function Answered({ a, runId, locked, onChange, onDone }: { a: ClarifyAnswer; runId: string; locked: boolean; onChange: () => void; onDone: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const reopen = async () => {
    setBusy(true);
    try { await api.reopenQuestion(runId, a.id); await onDone(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="clarify__answer">
      {a.outcome === "not_needed"
        ? <p><span className="chip-static">Not needed</span> {a.answer}</p>
        : <p><span className="chip-static">Answered</span> {a.answer}</p>}
      <p className="small muted">{a.outcome === "not_needed" ? `Marked by ${a.recorded_by}` : `${a.source[0].toUpperCase()}${a.source.slice(1)}`}
        {a.outcome !== "not_needed" && a.recorded_by ? `; recorded by ${a.recorded_by}` : ""}.</p>
      {a.req_id && <p className="small">Adds requirement <strong>{a.req_id}</strong>: {a.statement}</p>}
      {error && <p className="field__error" role="alert">{error}</p>}
      {!locked && (
        <div className="row-actions">
          <button type="button" className="link" disabled={busy} onClick={onChange}>Change</button>
          <button type="button" className="link" disabled={busy} onClick={() => void reopen()}
            title={a.req_id ? `Also removes ${a.req_id}` : undefined}>Take the answer back</button>
        </div>
      )}
    </div>
  );
}

function AnswerForm({ runId, fid, question, had, channels, onDone, onCancel }: {
  runId: string; fid: string; question: string; had: ClarifyAnswer | null; channels: ClarifyChannel[];
  onDone: () => Promise<void>; onCancel: () => void;
}) {
  const id = (s: string) => `cq-${fid}-${s}-${question.length}`;
  const [outcome, setOutcome] = useState<ClarifyBody["outcome"]>(had?.outcome ?? "answered");
  const [answer, setAnswer] = useState(had?.answer ?? "");
  const [by, setBy] = useState(had?.answered_by ?? "");
  const [channel, setChannel] = useState<ClarifyChannel>(had?.channel ?? "meeting");
  const [on, setOn] = useState(had?.answered_on || today());
  const [adds, setAdds] = useState(!!had?.statement);
  const [statement, setStatement] = useState(had?.statement ?? "");
  const [type, setType] = useState<NonNullable<ClarifyBody["req_type"]>>((had?.req_type as ClarifyBody["req_type"]) ?? "functional");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const answered = outcome === "answered";
  const ready = answer.trim() && (!answered || by.trim()) && (!answered || !adds || statement.trim().length >= 5);
  const save = async () => {
    setBusy(true); setError("");
    try {
      await api.clarify(runId, fid, answered
        ? { question, outcome, answer, answered_by: by, channel, answered_on: on, ...(adds ? { statement, req_type: type } : {}) }
        : { question, outcome, answer });
      await onDone();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <form className="clarify__form" onSubmit={(e) => { e.preventDefault(); if (ready) void save(); }}>
      <div className="seg seg--small" role="radiogroup" aria-label="Outcome">
        <button type="button" role="radio" aria-checked={answered} className={answered ? "is-on" : ""} onClick={() => setOutcome("answered")}>Answered</button>
        <button type="button" role="radio" aria-checked={!answered} className={!answered ? "is-on" : ""} onClick={() => setOutcome("not_needed")}>Not needed</button>
      </div>
      <div className="field"><label htmlFor={id("a")}>{answered ? "The answer" : "Why it is not needed"}</label>
        <textarea id={id("a")} rows={2} value={answer} maxLength={4000} onChange={(e) => setAnswer(e.target.value)} /></div>
      {answered && (
        <div className="clarify__who">
          <div className="field"><label htmlFor={id("by")}>Answered by</label>
            <input id={id("by")} value={by} maxLength={200} placeholder="Name and role, e.g. Asha Rao, product owner" onChange={(e) => setBy(e.target.value)} /></div>
          <div className="field"><label htmlFor={id("ch")}>How</label>
            <select id={id("ch")} value={channel} onChange={(e) => setChannel(e.target.value as ClarifyChannel)}>
              {channels.map((c) => <option key={c} value={c}>{CHANNEL[c] ?? c}</option>)}
            </select></div>
          <div className="field"><label htmlFor={id("on")}>On</label>
            <input id={id("on")} type="date" value={on} max={today()} onChange={(e) => setOn(e.target.value)} /></div>
        </div>
      )}
      {answered && (
        <>
          <label className="small clarify__adds"><input type="checkbox" checked={adds} onChange={(e) => setAdds(e.target.checked)} /> The answer adds a requirement</label>
          {adds && (
            <div className="clarify__who">
              <div className="field clarify__stmt"><label htmlFor={id("st")}>Requirement</label>
                <textarea id={id("st")} rows={2} value={statement} maxLength={2000} placeholder="The system shall …" onChange={(e) => setStatement(e.target.value)} /></div>
              <div className="field"><label htmlFor={id("ty")}>Type</label>
                <select id={id("ty")} value={type} onChange={(e) => setType(e.target.value as typeof type)}>
                  {TYPES.map(([k, t]) => <option key={k} value={k}>{t}</option>)}
                </select></div>
            </div>
          )}
        </>
      )}
      {error && <p className="field__error" role="alert">{error}</p>}
      <div className="row-actions">
        <button type="submit" disabled={busy || !ready}>{busy ? "Saving…" : "Save"}</button>
        <button type="button" className="link" disabled={busy} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
