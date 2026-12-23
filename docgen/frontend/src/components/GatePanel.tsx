import { useEffect, useState } from "react";
import { api } from "../api";
import { may, rolesIn, useMe } from "../me";
import type { Approval, StageDef, StageRun } from "../types";

/** Who decides at each gate (backend/app/roles.py, GATE). */
const GATE: Record<number, string> = { 7: "approve_sources", 10: "approve_requirements", 12: "approve_architecture", 15: "approve_documents", 17: "publish" };

/** Approve, request changes, or reject a gate, with the reason recorded. Shows who may decide. */
export function GatePanel({ def, runId, stage, workspaceId, onChanged, onApproved, blockers = [], documents = [], approveText = "Approve", acceptText }: {
  def: StageDef; runId: string; stage: StageRun | undefined; workspaceId: string;
  onChanged: () => Promise<void>; onApproved: () => void; blockers?: string[];
  /** Documents that are approved together with the gate (step 15). */
  documents?: string[]; approveText?: string;
  /** A second way to approve while `blockers` are open: they are accepted and recorded. */
  acceptText?: string;
}) {
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { me } = useMe();
  const mine = rolesIn(me, workspaceId);
  const [deciders, setDeciders] = useState<string[]>([]);
  const [history, setHistory] = useState<Approval[]>([]);
  useEffect(() => { api.roles(workspaceId).load().then((r) => setDeciders(r.roles.filter((x) => x.can.includes(GATE[def.no])).map((x) => x.title))).catch(() => setDeciders([])); }, [workspaceId, def.no]);

  useEffect(() => {
    api.approvals(runId).then((a) => setHistory(a.filter((x) => x.stage_no === def.no))).catch(() => setHistory([]));
  }, [runId, def.no, stage?.status]);

  const allowed = may(me, workspaceId, GATE[def.no]);
  const waiting = stage?.status === "awaiting_review";

  async function decide(decision: "approve" | "request_changes" | "reject", accept = false) {
    setBusy(true);
    setError(null);
    try {
      await api.decide(runId, def.no, { decision, comment, ...(decision === "approve" && documents.length ? { documents } : {}), ...(accept ? { accept_problems: true } : {}) });
      setComment("");
      await onChanged();
      if (decision === "approve") onApproved();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="gate">
      <h2>Decision</h2>
      <p className="muted small">
        {deciders.length > 0 && `Roles that decide: ${deciders.join(", ")}. `}
        You are {me.mode === "local" ? "acting as" : "signed in as"} <strong>{me.display_name}</strong>
        {mine.length ? ` (${mine.join(", ")})` : ", who has no role in this project"}.
      </p>
      {waiting && (
        <>
          {blockers.length > 0 && (
            <div className="notice notice--warn"><ul>{blockers.map((b, i) => <li key={i}>{b}</li>)}</ul></div>
          )}
          <label htmlFor="gate-comment" className="gate__label">Comment</label>
          <textarea id="gate-comment" rows={3} value={comment} onChange={(e) => setComment(e.target.value)}
            placeholder="Required when you request changes or reject: say what has to change." />
          {error && <div className="notice notice--error" role="alert">{error}</div>}
          <div className="actions">
            <button type="button" className="primary" disabled={busy || !allowed || blockers.length > 0} onClick={() => decide("approve")}>{approveText}</button>
            {acceptText && blockers.length > 0 && <button type="button" className="secondary" disabled={busy || !allowed} onClick={() => decide("approve", true)}>{acceptText}</button>}
            {def.request_changes_to && (
              <button type="button" className="secondary" disabled={busy || !allowed} onClick={() => decide("request_changes")}>
                Request changes (back to step {def.request_changes_to})</button>
            )}
            {def.reject_to && (
              <button type="button" className="secondary danger" disabled={busy || !allowed} onClick={() => decide("reject")}>
                Reject (back to step {def.reject_to})</button>
            )}
          </div>
          {!allowed && <p className="muted small">{me.mode === "local" ? "Switch to a person with the right role in the top bar to decide." : "Ask a person with the right role to decide. The people of the project are in its settings."}</p>}
        </>
      )}
      {history.length > 0 && (
        <ol className="history">
          {history.map((a, i) => (
            <li key={i}>
              <strong>{a.decision.replace("_", " ")}</strong> by {a.actor}, {new Date(a.at).toLocaleString()}
              {a.return_to ? `, back to step ${a.return_to}` : ""}{a.comment ? `: “${a.comment}”` : ""}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
