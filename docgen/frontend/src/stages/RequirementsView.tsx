import { useState } from "react";
import { api } from "../api";
import { SnippetPeek } from "../components/SnippetPeek";
import type { Conflict, FeatureRequirements, Requirement, RequirementStats } from "../types";

function quickText(s: RequirementStats) {
  const skipped = Object.entries(s.skipped ?? {});
  return `${s.requirements ?? 0} requirements, found by rules in ${s.read ?? 0} of ${s.documents ?? 0} sources`
    + (skipped.length ? `. Not used: ${skipped.map(([why, n]) => `${n} × ${why}`).join(", ")}` : "")
    + (s.left_out ? `. ${s.left_out} weaker statements are not listed` : "");
}

const TYPE_TEXT: Record<string, string> = { business: "Business", functional: "Functional", non_functional: "Non-functional", constraint: "Constraint" };

/** Requirement inventory for steps 9 and 10. With `review`, the product reviewer can accept, reject, edit and decide conflicts. */
export function RequirementsView({ runId, data, review, reload }: {
  runId: string; data: FeatureRequirements[]; review?: boolean; reload: () => Promise<void>;
}) {
  const [peek, setPeek] = useState<{ id: string; quote?: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await fn(); await reload(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {data.map((f) => (
        <section key={f.feature.id} className="block">
          <h2>{f.feature.label}</h2>
          {f.set && (
            <p className="muted small">
              {f.set.status === "done" ? f.set.stats.mode === "quick" ? quickText(f.set.stats) : `${f.set.stats.requirements ?? 0} requirements from ${f.set.stats.candidates ?? 0} candidates in ${f.set.stats.snippets ?? 0} source sections` :
                f.set.status === "failed" ? `Failed: ${f.set.error}` : f.set.open_questions[0]}
              {f.set.models.length ? `. Model: ${f.set.models.join(", ")}` : ""}
              {f.set.stats.dropped_batches ? `. ${f.set.stats.dropped_batches} batch(es) dropped because they could not be grounded` : ""}.
            </p>
          )}
          {f.set?.conflicts.map((c, i) => (
            <ConflictBox key={i} c={c} index={i} review={review} busy={busy}
              decide={(body) => act(() => api.decideConflict(runId, f.feature.id, i, body))} />
          ))}
          <div className="table-wrap">
            <table className="req-table">
              <thead><tr><th>ID</th><th>Requirement</th><th>Evidence</th>{review && <th>Decision</th>}</tr></thead>
              <tbody>
                {f.requirements.map((r) => (
                  <ReqRow key={r.id} r={r} review={review} busy={busy} onPeek={setPeek}
                    edit={(body) => act(() => api.editRequirements(runId, { ids: [r.id], ...body }))} />
                ))}
              </tbody>
            </table>
          </div>
          {f.set && f.set.open_questions.length > 0 && (
            <details className="small"><summary>Open questions ({f.set.open_questions.length})</summary>
              <ul>{f.set.open_questions.map((q, i) => <li key={i}>{q}</li>)}</ul></details>
          )}
        </section>
      ))}
      {peek && <SnippetPeek runId={runId} id={peek.id} quote={peek.quote} onClose={() => setPeek(null)} />}
    </>
  );
}

function ReqRow({ r, review, busy, onPeek, edit }: {
  r: Requirement; review?: boolean; busy: boolean; onPeek: (p: { id: string; quote?: string }) => void;
  edit: (b: { status?: string; statement?: string }) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(r.statement);
  return (
    <tr className={[r.status === "rejected" ? "is-excluded" : "", r.origin === "human" ? "is-discussed" : ""].join(" ").trim()}
      title={r.origin === "human" ? (r.original ? "Changed after a discussion" : "Added after a discussion") : undefined}>
      <td className="nowrap"><code>{r.req_id}</code><br /><span className="muted small">{TYPE_TEXT[r.type]}, {r.confidence}</span></td>
      <td>
        {editing ? (
          <div className="decide__row">
            <label className="sr-only" htmlFor={`st-${r.id}`}>Wording</label>
            <textarea id={`st-${r.id}`} rows={2} value={text} onChange={(e) => setText(e.target.value)} />
            <button type="button" className="secondary" disabled={busy || text.trim().length < 5}
              onClick={() => { edit({ statement: text.trim() }); setEditing(false); }}>Save wording</button>
            <button type="button" className="link" onClick={() => { setEditing(false); setText(r.statement); }}>Cancel</button>
          </div>
        ) : <p className="req-text">{r.statement}</p>}
        {r.original && <p className="entry__note">Edited by {r.edited_by}. Original wording: “{r.original.statement}”</p>}
        {r.acceptance_criteria.length > 0 && (
          <ul className="small">{r.acceptance_criteria.map((a, i) => <li key={i}>{a.statement} {a.citations.map((c) => <code key={c}>{c}</code>)}</li>)}</ul>
        )}
        {r.review_note && <p className="entry__note">{r.review_note}</p>}
      </td>
      <td className="cites">
        {r.evidence.map((e, i) => (
          <button key={i} type="button" className="cite" title={`“${e.quote}”`} onClick={() => onPeek({ id: e.snippet, quote: e.quote })}>{e.snippet}</button>
        ))}
        {r.citations.filter((c) => !r.evidence.some((e) => e.snippet === c)).map((c) => (
          <button key={c} type="button" className="cite" onClick={() => onPeek({ id: c })}>{c}</button>
        ))}
      </td>
      {review && (
        <td className="nowrap">
          <div className="seg seg--small" role="radiogroup" aria-label={`Decision for ${r.req_id}`}>
            {(["accepted", "rejected"] as const).map((s) => (
              <button key={s} type="button" role="radio" aria-checked={r.status === s} className={r.status === s ? "is-on" : ""}
                disabled={busy} onClick={() => edit({ status: r.status === s ? "proposed" : s })}>{s === "accepted" ? "Accept" : "Reject"}</button>
            ))}
          </div>
          {!editing && <button type="button" className="link small" disabled={busy} onClick={() => setEditing(true)}>Edit wording</button>}
        </td>
      )}
    </tr>
  );
}

function ConflictBox({ c, index, review, busy, decide }: {
  c: Conflict; index: number; review?: boolean; busy: boolean;
  decide: (b: { resolution: string; prefer?: string; note?: string }) => void;
}) {
  const [note, setNote] = useState(c.note ?? "");
  const decided = !!c.resolution;
  return (
    <div className={`notice ${decided ? "" : "notice--warn"} conflict`}>
      <p><strong>Conflict {index + 1}:</strong> {c.statement} ({c.requirements.join(" and ")})</p>
      {decided ? (
        <p className="small">Decided by {c.decided_by}: {c.resolution === "prefer" ? `${c.prefer} is correct` :
          c.resolution === "keep_all" ? "keep all versions" : "kept as an open question"}{c.note ? `. ${c.note}` : ""}</p>
      ) : review ? (
        <div className="decide__row">
          {c.requirements.map((rid) => (
            <button key={rid} type="button" className="secondary" disabled={busy} onClick={() => decide({ resolution: "prefer", prefer: rid, note })}>{rid} is correct</button>
          ))}
          <label className="sr-only" htmlFor={`cn-${index}-${c.requirements[0]}`}>Note</label>
          <input id={`cn-${index}-${c.requirements[0]}`} placeholder="Note (needed for the two options on the right)" value={note} onChange={(e) => setNote(e.target.value)} />
          <button type="button" className="link" disabled={busy || !note.trim()} onClick={() => decide({ resolution: "keep_all", note })}>Keep both</button>
          <button type="button" className="link" disabled={busy || !note.trim()} onClick={() => decide({ resolution: "open_question", note })}>Make it an open question</button>
        </div>
      ) : <p className="small muted">The product reviewer decides this at Gate B.</p>}
    </div>
  );
}
