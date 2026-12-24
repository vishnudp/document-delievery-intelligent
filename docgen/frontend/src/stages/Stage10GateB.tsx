import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { GatePanel } from "../components/GatePanel";
import { CLARIFY_VIEW } from "../components/Stepper";
import { StageShell, type StepProps } from "../components/StageShell";
import type { FeatureRequirements } from "../types";
import { RequirementsView } from "./RequirementsView";

export function Stage10GateB(props: StepProps) {
  const [data, setData] = useState<FeatureRequirements[]>([]);
  const status = props.stage?.status;
  const reload = useCallback(async () => { setData((await api.requirements(props.runId)).features); }, [props.runId]);
  useEffect(() => { if (status && status !== "running") reload().catch(() => setData([])); }, [reload, status]);
  // requirement runs: open questions nobody answered in Clarify open questions
  const [unanswered, setUnanswered] = useState(0);
  const req = props.runKind === "requirements";
  useEffect(() => {
    if (req && status && status !== "running") api.clarifications(props.runId).then((c) => setUnanswered(c.open)).catch(() => setUnanswered(0));
  }, [req, props.runId, status]);
  const open = data.reduce((n, f) => n + (f.set?.conflicts.filter((c) => !c.resolution).length ?? 0), 0);
  const counts = data.flatMap((f) => f.requirements).reduce((a, r) => ({ ...a, [r.status]: (a[r.status] ?? 0) + 1 }), {} as Record<string, number>);

  return (
    <StageShell {...props} nextTitle="Code and API analysis" hideWarnings>
      {open > 0 && <p className="notice notice--warn small">{open} conflict(s) still need a decision before approval.</p>}
      {req && unanswered > 0 && (
        <p className="notice small">{unanswered} open question(s) have no answer yet. They do not stop the approval and appear in the documents as open
          questions. {props.onGoto && <button type="button" className="link" onClick={() => props.onGoto!(CLARIFY_VIEW)}>Clarify open questions</button>}</p>
      )}
      <p className="small">
        {counts.accepted ?? 0} accepted, {counts.rejected ?? 0} rejected, {counts.proposed ?? 0} not yet reviewed.
        Approving accepts every requirement that is not rejected. Edits keep the original wording on record.
      </p>
      <RequirementsView runId={props.runId} data={data} review={status === "awaiting_review"} reload={reload} />
      <GatePanel def={props.def} runId={props.runId} stage={props.stage} workspaceId={props.workspaceId}
        onChanged={async () => { await props.onChanged(); await reload(); }} onApproved={props.onContinue}
        blockers={open ? [`${open} conflict(s) above are open. Decide them, or approve and keep them as open questions.`] : []}
        acceptText="Approve and keep them as open questions" />
    </StageShell>
  );
}
