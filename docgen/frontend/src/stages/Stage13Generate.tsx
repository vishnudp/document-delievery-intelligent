import { api } from "../api";
import { Documents } from "../components/Documents";
import { RovoNote } from "../components/RovoNote";
import { StageShell, type StepProps } from "../components/StageShell";
import { useLoad } from "../components/useLoad";
import { doingOf } from "../components/writing";

export function Stage13Generate(props: StepProps) {
  const st = props.stage?.status;
  // reload each time a document is finished, so it can be read while the others are still being written
  const finished = props.events.filter((e) => e.stage_no === 13 && e.attempt === props.stage?.attempt
    && ["done", "warning"].includes((e.data.item as { state?: string } | undefined)?.state ?? "")).length;
  const { data, reload } = useLoad(() => api.documents(props.runId), [props.runId, props.stage?.attempt, st, finished], !!st && st !== "locked");
  const only = props.stage?.inputs?.only as { feature_id: string; code: string }[] | undefined;     // the others are kept as they are
  const out = props.stage?.output as { generated?: number; kept?: number; unknowns?: number } | null;
  const { data: models } = useLoad(() => api.models({ workspaceId: props.workspaceId }), [props.workspaceId]);
  const rovo = models?.models.find((m) => m.alias === "rovo");
  return (
    <StageShell {...props} nextTitle="Cross-document validation" modelRoute="long_document" showWhileRunning hasOutput askFirst={!!data?.documents.length} runExtras={rovo && <RovoNote blocked={rovo.blocked_reason} writer={models!.document_writer} projectId={props.workspaceId} />}>
      {out && st !== "running" && <p className="small">{out.generated} document(s) written, {out.kept} kept because nothing they depend on changed.
        Requirement tables, the API reference, key links and the diagrams of calls in the code are built from approved data, not written by the model.
        To correct a text yourself, use Edit in its row; no model is needed. Regenerate asks first and says what has changed. Only then a model is called; without a change, the saved text is used. Either way it gets the next version and the others stay as they are.</p>}
      {data && data.documents.length > 0 && <Documents runId={props.runId} docs={data.documents} onEdited={st === "running" ? undefined : async () => { await props.onChanged(); await reload(); }}
        doing={st === "running" ? (d) => { if (only?.length && !only.some((o) => o.feature_id === d.feature_id && o.code === d.code)) return null; const x = doingOf(props.stage, props.events, `${d.feature_id}:${d.code}`); return x && (x.state === "waiting" || x.state === "working") ? x : null; } : undefined}
        again={st === "running" ? undefined : { workspaceId: props.workspaceId, onStarted: props.onChanged }} />}
    </StageShell>
  );
}
