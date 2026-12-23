import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { useTask } from "../components/useTask";
import { StageShell, type StepProps } from "../components/StageShell";
import type { FeatureRequirements } from "../types";
import { RequirementsView } from "./RequirementsView";

type Mode = "quick" | "thorough";

export function Stage09Requirements(props: StepProps) {
  const [data, setData] = useState<FeatureRequirements[]>([]);
  const { models, automatic } = useTask(props.workspaceId, "requirements");
  const [override, setOverride] = useState("");
  const [mode, setMode] = useState<Mode>("quick");
  const [busy, setBusy] = useState(false);
  const status = props.stage?.status;
  const reload = useCallback(async () => {
    setData((await api.requirements(props.runId)).features);
  }, [props.runId]);
  useEffect(() => { if (status && status !== "running") reload().catch(() => setData([])); }, [reload, status, props.stage?.attempt]);
  useEffect(() => {
    api.projectSettings(props.workspaceId).then((s) => setMode(s.effective.requirement_mode as Mode)).catch(() => undefined);
  }, [props.workspaceId]);

  const picker = (
    <>
      <label className="inline-field">
        <span>How</span>
        <select value={mode} onChange={(e) => setMode(e.target.value as Mode)}>
          <option value="quick">Quick: by rules, seconds for each feature</option>
          <option value="thorough">Thorough: the model reads every source</option>
        </select>
      </label>
      {mode === "thorough" && (
        <label className="inline-field">
          <span>Model</span>
          <select value={override} onChange={(e) => setOverride(e.target.value)}>
            <option value="">Automatic ({automatic ?? "none available"})</option>
            {models.map((m) => <option key={m.alias} value={m.alias}>{m.alias} ({m.model})</option>)}
          </select>
        </label>
      )}
      {mode === "thorough" && <p className="small muted run-hint">With a local model and no graphics card this can take hours for a feature with many sources.</p>}
    </>
  );

  async function rerun(force: boolean) {
    setBusy(true);
    try {
      await api.reopenStage(props.runId, 9);
      await api.startStage(props.runId, 9, (mode === "thorough" && override) || null, { force, mode });
      await props.onChanged();
    } finally {
      setBusy(false);
    }
  }

  return (
    <StageShell {...props} nextTitle="Gate B" runExtras={picker} startInputs={{ mode }} startModel={mode === "thorough" ? override : ""}>
      <p className="muted small">Every requirement quotes the source text it comes from; click a source code to see it.
        Quick mode copies the sentences that state a requirement and changes no word. Thorough mode lets the model write them,
        and drops what it cannot support with an exact quote.</p>
      <RequirementsView runId={props.runId} data={data} reload={reload} />
      {status === "completed" && (
        <div className="actions actions--wrap">
          {picker}
          <button type="button" className="secondary" disabled={busy} onClick={() => rerun(false)}>Retry features that failed</button>
          <button type="button" className="secondary" disabled={busy} onClick={() => rerun(true)}>Redo every feature</button>
        </div>
      )}
    </StageShell>
  );
}
