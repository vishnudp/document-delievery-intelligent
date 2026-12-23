import { useState } from "react";
import { api } from "../api";
import { Documents } from "../components/Documents";
import { GatePanel } from "../components/GatePanel";
import { StageShell, useSteps, type StepProps } from "../components/StageShell";
import { useLoad } from "../components/useLoad";
import type { DocFull, DocMeta } from "../types";

export function Stage15GateD(props: StepProps) {
  const { step } = useSteps();
  const st = props.stage?.status;
  const { data, reload } = useLoad(() => api.documents(props.runId), [props.runId, st], !!st && st !== "locked");
  const docs = data?.documents ?? [];
  const failed = (d: DocMeta) => d.issues.some((i) => i.severity === "error");
  const open = docs.filter((d) => d.status !== "approved");
  const errors = open.filter(failed);
  const changes = open.filter((d) => d.status === "changes_requested" && !failed(d));
  const ready = open.filter((d) => d.status === "draft" && !failed(d));
  const names = (list: DocMeta[]) => list.map((d) => `${d.code} ${d.doc_title} (${d.feature})`).join(", ");
  const blockers = [
    ...(errors.length ? [`The checks found errors in: ${names(errors)}. Edit them, request changes, or approve with the known errors.`] : []),
    ...(changes.length ? [`Changes were requested, so send the step back or approve these: ${names(changes)}.`] : []),
  ];
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const approveOne = async (d: DocMeta) => {
    setBusy(d.id); setError(null);
    try { await api.reviewDocument(props.runId, d.id, "approve", "", failed(d)); await reload(); } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  };
  const editable = st === "awaiting_review";
  return (
    <StageShell {...props} nextTitle="Publication preview">
      <p className="small">{docs.length - open.length} of {docs.length} documents approved. Approve them one by one in the table,
        or all together under Decision. Open a document to send it back with a comment (it is regenerated with your comment in {step(13)})
        or press Edit to change the text yourself; that needs no model, becomes a new version and is checked again. Regenerate writes a document again as its next version, also one that is approved. It asks first, and a model is called only when something has changed.</p>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      <Documents runId={props.runId} docs={docs} onEdited={async () => { await props.onChanged(); await reload(); }} again={{ workspaceId: props.workspaceId, onStarted: async () => { await props.onChanged(); props.onGoto?.(13); } }}
        extraColumns={editable ? (d) => (d.status === "approved" ? null
          : <button type="button" className="secondary" disabled={busy !== null} aria-label={`Approve ${d.title}`}
            onClick={() => approveOne(d)}>{failed(d) ? "Approve with errors" : "Approve"}</button>) : undefined}
        actions={editable ? (d, reloadDoc) => <ReviewBar d={d} runId={props.runId} after={async () => { await reload(); await reloadDoc(); }} /> : undefined} />
      <GatePanel def={props.def} runId={props.runId} stage={props.stage} workspaceId={props.workspaceId}
        onChanged={async () => { await props.onChanged(); await reload(); }} onApproved={props.onContinue}
        blockers={blockers} documents={[...ready, ...errors].map((d) => d.id)} acceptText={changes.length ? undefined : "Approve with the known errors"}
        approveText={ready.length ? `Approve ${ready.length === docs.length ? "all " : "the remaining "}${ready.length} document(s) and continue` : "Approve"} />
    </StageShell>
  );
}

function ReviewBar({ d, runId, after }: { d: DocFull; runId: string; after: () => Promise<void> }) {
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const hasErrors = d.issues.some((i) => i.severity === "error");
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await fn(); setComment(""); await after(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="review-bar">
      <div className="actions">
        <button type="button" className="primary" disabled={busy || d.status === "approved"} onClick={() => act(() => api.reviewDocument(runId, d.id, "approve", "", hasErrors))}>
          {d.status === "approved" ? "Approved" : hasErrors ? "Approve with the known errors" : "Approve"}</button>
        {d.status !== "draft" && <button type="button" className="link" disabled={busy} onClick={() => act(() => api.reviewDocument(runId, d.id, "reset"))}>Undo decision</button>}
      </div>
      <div className="decide__row">
        <label htmlFor="rv-comment" className="sr-only">What should change</label>
        <input id="rv-comment" placeholder="What should change (sent to the generator)" value={comment} onChange={(e) => setComment(e.target.value)} />
        <button type="button" className="secondary" disabled={busy || !comment.trim()} onClick={() => act(() => api.reviewDocument(runId, d.id, "request_changes", comment))}>Request changes</button>
      </div>
      {hasErrors && <p className="small bad">The checks found errors, listed above. Edit the document or request changes to fix them.</p>}
      {error && <div className="notice notice--error">{error}</div>}
    </div>
  );
}
