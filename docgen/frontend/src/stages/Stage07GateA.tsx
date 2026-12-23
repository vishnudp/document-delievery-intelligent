import { useEffect, useState } from "react";
import { api } from "../api";
import { GatePanel } from "../components/GatePanel";
import { StageShell, type StepProps } from "../components/StageShell";

interface SnapFeature {
  label: string; action: string; documents: string[];
  sources: { title: string; doc_type: string; verification: string; version: string | null; category: string; mock: boolean }[];
  excluded_sources: number;
  repositories: { repo: string; included: boolean; branch: string | null; sha: string | null; method: string | null; mock: boolean }[];
  postman: { name: string; requests: number; format?: string }[];
  acknowledged_gaps: Record<string, string>;
}

export function Stage07GateA(props: StepProps) {
  const out = props.stage?.output as { baseline_id?: string; fingerprint?: string; version?: number } | null;
  const [snap, setSnap] = useState<{ features: SnapFeature[] } | null>(null);
  useEffect(() => {
    if (out?.baseline_id && props.stage?.status !== "running")
      api.baseline(props.runId, out.baseline_id).then((b) => setSnap(b.snapshot)).catch(() => setSnap(null));
  }, [props.runId, out?.baseline_id, props.stage?.status]);

  return (
    <StageShell {...props} nextTitle="Extract and normalize">
      {snap && (
        <>
          <p className="muted small">Baseline version {out?.version}, fingerprint <code>{out?.fingerprint?.slice(0, 16)}</code>.
            Approving freezes these exact versions as the only input for the next steps.</p>
          <ul className="cards">
            {snap.features.map((f) => (
              <li key={f.label} className="card">
                <div className="card__head">
                  <p className="card__title">{f.label}</p>
                  <span className="muted small">{f.action === "update" ? "Update" : "Create"}: {f.documents.join(", ")}</span>
                </div>
                <dl className="facts">
                  <div><dt>Sources</dt><dd>{f.sources.length} included
                    ({f.sources.filter((s) => s.verification === "suggested").length} suggested), {f.excluded_sources} excluded</dd></div>
                  <div><dt>Requirements documents</dt><dd>{f.sources.filter((s) => ["prd", "brd", "frs", "srs"].includes(s.doc_type)).map((s) => s.title).join(", ") || "None"}</dd></div>
                  <div><dt>Code</dt><dd>{f.repositories.filter((r) => r.included).map((r) => (
                    <span key={r.repo} className="pin">{r.repo} @ {r.branch} <code>{r.sha?.slice(0, 10)}</code>{r.mock ? " (mock)" : ""}</span>
                  ))}{f.repositories.filter((r) => r.included).length === 0 && "None"}</dd></div>
                  <div><dt>Swagger and Postman</dt><dd>{f.postman.map((p) => `${p.name} (${p.requests} ${p.format === "swagger" ? "operations" : "requests"})`).join(", ") || "None"}</dd></div>
                  {Object.keys(f.acknowledged_gaps).length > 0 && (
                    <div><dt>Continuing without</dt><dd>{Object.entries(f.acknowledged_gaps).map(([k, v]) => `${k.replace("_", " ")}: ${v}`).join("; ")}</dd></div>
                  )}
                </dl>
              </li>
            ))}
          </ul>
        </>
      )}
      <GatePanel def={props.def} runId={props.runId} stage={props.stage} workspaceId={props.workspaceId}
        onChanged={props.onChanged} onApproved={props.onContinue} />
    </StageShell>
  );
}
