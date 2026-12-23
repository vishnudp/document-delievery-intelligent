import { useState } from "react";
import { api } from "../api";
import { GatePanel } from "../components/GatePanel";
import { StageShell, type StepProps } from "../components/StageShell";
import { useLoad } from "../components/useLoad";

export function Stage17Publish(props: StepProps) {
  const st = props.stage?.status;
  const { data: pub, reload } = useLoad(() => api.publication(props.runId), [props.runId, st], st !== "running");
  const [busy, setBusy] = useState(false);
  const changed = (pub?.files ?? []).filter((f) => f.action !== "unchanged");
  async function retry() {
    setBusy(true);
    try { await api.startStage(props.runId, 17, null, { publish: true }); await props.onChanged(); await reload(); } finally { setBusy(false); }
  }
  const skipped = props.stage?.output?.skipped ? String(props.stage.output.reason ?? "") : "";
  return (
    <StageShell {...props} nextTitle="Complete and maintain">
      {skipped ? <p className="notice small">{skipped}</p> : pub && pub.status === "published" ? (
        <div className="notice">
          <p><strong>Pull request opened:</strong> <a href={pub.pr_url ?? "#"} target="_blank" rel="noreferrer">{pub.pr_url}</a>{pub.mock ? " (mock)" : ""}</p>
          <p className="small">Branch <code>{pub.branch}</code>, one commit <code>{pub.commit_sha?.slice(0, 10)}</code> with {changed.length} file(s),
            based on {pub.base_branch} at <code>{pub.base_sha?.slice(0, 10)}</code>.</p>
          <p className="small">Rollback: {pub.rollback.how}</p>
        </div>
      ) : pub && (
        <>
          <dl className="facts">
            <div><dt>Repository</dt><dd>{pub.repo}{pub.mock ? " (mock)" : ""}</dd></div>
            <div><dt>New branch</dt><dd><code>{pub.branch}</code> from {pub.base_branch}</dd></div>
            <div><dt>Files</dt><dd>{changed.filter((f) => f.action === "add").length} new, {changed.filter((f) => f.action === "update").length} changed, in one commit</dd></div>
            <div><dt>After approval</dt><dd>A pull request is opened. Nothing reaches the site until a maintainer merges it.</dd></div>
          </dl>
          {pub.error && <div className="notice notice--error"><p>{pub.error}</p>
            {st === "failed" && <button type="button" className="primary" disabled={busy} onClick={retry}>Retry publishing</button>}</div>}
          <GatePanel def={props.def} runId={props.runId} stage={props.stage} workspaceId={props.workspaceId}
            onChanged={async () => { await props.onChanged(); await reload(); }} onApproved={() => undefined} />
        </>
      )}
    </StageShell>
  );
}
