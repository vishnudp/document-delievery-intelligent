import { useState } from "react";
import { api } from "../api";
import { Regenerate } from "../components/Regenerate";
import { StageShell, useSteps, type StepProps } from "../components/StageShell";
import type { Issue } from "../types";

interface Out { features: Record<string, { label: string; documents: Record<string, Issue[]> }>;
  errors: { feature_id: string; code: string; label: string }[] }

export function Stage14Validate(props: StepProps) {
  const { step } = useSteps();
  const out = props.stage?.output as Out | null;
  const [asking, setAsking] = useState(false);
  const items = (out?.errors ?? []).map((e) => ({ id: `${e.feature_id}-${e.code}`, title: e.label, feature_id: e.feature_id, code: e.code }));
  // without saying what is wrong, the same request would give the same text again
  const wrong = [...new Set(items.flatMap((e) => (out!.features[e.feature_id]?.documents[e.code] ?? []).filter((i) => i.severity === "error").map((i) => `${e.code}: ${i.message}`)))];
  return (
    <StageShell {...props} nextTitle="Gate D">
      {out && (
        <>
          {out.errors.length > 0 && (
            <div className="actions">
              <button type="button" className="primary" onClick={() => setAsking(true)}>
                Write the {out.errors.length} document(s) with errors again</button>
              <span className="muted small">Only these go back to {step(13)}; everything else is kept.</span>
            </div>
          )}
          {asking && <Regenerate documents={items} workspaceId={props.workspaceId} route="long_document" title={`Write ${items.length === 1 ? items[0].title : `${items.length} documents`} again?`}
            about={`Correct these problems:\n${wrong.join("\n")}`.slice(0, 4000)} check={(model, repos) => api.previewRun(props.runId, items, model, false, repos)} onClose={() => setAsking(false)}
            onStart={async (model, feedback, repos) => { await api.regenerate(props.runId, items.map(({ feature_id, code }) => ({ feature_id, code })), feedback, model, repos); await props.onChanged(); props.onGoto?.(13); }} />}
          {Object.entries(out.features).map(([fid, f]) => {
            const rows = Object.entries(f.documents).filter(([, v]) => v.length);
            return (
              <section key={fid} className="block">
                <h2>{f.label}</h2>
                {rows.length === 0 ? <p className="ok small">Every check passed.</p> : (
                  <ul className="issues">{rows.flatMap(([code, list]) => list.map((i, k) => (
                    <li key={`${code}${k}`} className={`issue issue--${i.severity}`}><strong>{code}</strong> {i.message}</li>)))}</ul>
                )}
              </section>
            );
          })}
          <details className="small"><summary>What is checked</summary>
            <ul>
              <li>Every selected document exists, and every citation points to approved evidence.</li>
              <li>Requirement IDs in the text are in the approved baseline and were not rejected.</li>
              <li>API operations mentioned exist in the analysed code; the API reference and the LLD list the same endpoints.</li>
              <li>The SRS lists every approved requirement.</li>
              <li>Diagrams rendered; parts with no supporting evidence are counted.</li>
            </ul>
          </details>
        </>
      )}
    </StageShell>
  );
}
