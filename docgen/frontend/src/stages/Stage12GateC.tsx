import { api } from "../api";
import { GatePanel } from "../components/GatePanel";
import { StageShell, type StepProps } from "../components/StageShell";
import { useLoad } from "../components/useLoad";
import { AnalysisView } from "./AnalysisView";

export function Stage12GateC(props: StepProps) {
  const st = props.stage?.status;
  const { data } = useLoad(() => api.analysis(props.runId), [props.runId], st === "awaiting_review" || st === "completed");
  const skipped = (props.stage?.output as { skipped?: boolean } | null)?.skipped;
  return (
    <StageShell {...props} nextTitle="Generation engine">
      {skipped ? <p className="notice small">Architecture review is not required on this server, so this gate was recorded as skipped.</p> : (
        <>
          <p className="small">Check that the right code was read: endpoints, the Postman comparison, data models and change
            impact. Request changes to go back to source discovery (for example to add a repository or choose another branch).</p>
          {data && <AnalysisView rows={data.features} compact onGoto={props.onGoto} />}
          <GatePanel def={props.def} runId={props.runId} stage={props.stage} workspaceId={props.workspaceId}
            onChanged={props.onChanged} onApproved={props.onContinue} />
        </>
      )}
    </StageShell>
  );
}
