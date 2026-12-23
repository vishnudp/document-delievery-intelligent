import { api } from "../api";
import { StageShell, type StepProps } from "../components/StageShell";
import { useLoad } from "../components/useLoad";
import { AnalysisView } from "./AnalysisView";

export function Stage11Analysis(props: StepProps) {
  const done = props.stage?.status === "completed";
  const { data } = useLoad(() => api.analysis(props.runId), [props.runId, props.stage?.attempt, done], done);
  return (
    <StageShell {...props} nextTitle="Gate C">
      <p className="muted small">Read straight from the code at the pinned commits, without a language model: every endpoint,
        model and call below has a file and line.</p>
      {data && <AnalysisView rows={data.features} onGoto={props.onGoto} />}
    </StageShell>
  );
}
