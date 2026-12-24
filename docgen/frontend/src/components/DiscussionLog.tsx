import { useEffect, useState } from "react";
import { api } from "../api";
import type { Clarifications, FeatureRequirements } from "../types";

/** Documents written from requirements (BRD, PRD, FRS, SRS): the codes that show the log below. */
export const FROM_REQUIREMENTS = ["BR", "PR", "FR", "C"];

interface Row { kind: "changed" | "added" | "answered" | "not_needed" | "decided"; id: string; before?: string; after: string; why: string }

/** What changed after a discussion, behind the yellow rows of a document: reworded and added requirements with their earlier wording,
 * who changed them and why; the questions answered (who, when, how) and the contradictions decided. Read from the run, so it also
 * explains documents written before. */
export function DiscussionLog({ runId, featureId }: { runId: string; featureId?: string | null }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  useEffect(() => {
    let live = true;
    Promise.all([api.requirements(runId), api.clarifications(runId).catch(() => null as Clarifications | null)]).then(([req, cl]) => {
      if (!live) return;
      const mine = (f: { feature: { id: string } }) => !featureId || f.feature.id === featureId;
      const out: Row[] = [];
      for (const f of req.features.filter(mine) as FeatureRequirements[]) {
        for (const r of f.requirements) {
          if (r.origin !== "human") continue;
          out.push(r.original
            ? { kind: "changed", id: r.req_id, before: r.original.statement, after: r.statement, why: [r.edited_by && `Changed by ${r.edited_by}`, r.review_note].filter(Boolean).join(". ") }
            : { kind: "added", id: r.req_id, after: r.statement, why: [r.review_note, r.edited_by && `Recorded by ${r.edited_by}`].filter(Boolean).join(" ") });
        }
        for (const c of f.set?.conflicts ?? []) {
          if (c.resolution) out.push({ kind: "decided", id: c.requirements.join(" / "), after: c.statement,
            why: `${c.resolution === "prefer" ? `${c.prefer} is correct` : c.resolution === "keep_all" ? "All versions kept" : "Kept as an open question"}${c.decided_by ? `, decided by ${c.decided_by}` : ""}${c.note ? `. ${c.note}` : ""}` });
        }
      }
      for (const f of (cl?.features ?? []).filter(mine)) {
        for (const q of f.questions) {
          if (!q.answer) continue;
          out.push(q.answer.outcome === "not_needed"
            ? { kind: "not_needed", id: "Question", before: q.question, after: q.answer.answer, why: `Marked as not needed by ${q.answer.recorded_by}` }
            : { kind: "answered", id: q.answer.req_id ?? "Question", before: q.question, after: q.answer.answer,
                why: `${q.answer.source[0].toUpperCase()}${q.answer.source.slice(1)}${q.answer.req_id ? `; adds ${q.answer.req_id}` : ""}` });
        }
      }
      setRows(out);
    }).catch(() => { if (live) setRows([]); });
    return () => { live = false; };
  }, [runId, featureId]);
  if (!rows?.length) return null;
  const KIND = { changed: "Reworded", added: "Added", answered: "Question answered", not_needed: "Question not needed", decided: "Contradiction decided" };
  return (
    <details className="discussion" open>
      <summary><strong>What changed after discussion</strong> <span className="muted small">({rows.length}) · the yellow rows in the document</span></summary>
      <ol className="discussion__list">
        {rows.map((r, i) => (
          <li key={i} className="discussion__item">
            <p className="discussion__head"><span className="chip-static">{KIND[r.kind]}</span> <code>{r.id}</code></p>
            {r.before && <p className="discussion__before"><span className="muted small">{r.kind === "changed" ? "Before" : "Asked"}:</span> {r.before}</p>}
            <p className="discussion__after"><span className="muted small">{r.kind === "changed" ? "Now" : r.kind === "added" ? "Requirement" : r.kind === "decided" ? "Contradiction" : "Answer"}:</span> {r.after}</p>
            {r.why && <p className="muted small">{r.why}</p>}
          </li>
        ))}
      </ol>
    </details>
  );
}
