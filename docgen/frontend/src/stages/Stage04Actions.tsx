import { useState } from "react";
import { api } from "../api";
import { StageShell, type StepProps } from "../components/StageShell";
import type { Feature } from "../types";
import { useAction, useFeatures } from "./useFeatures";

const ACTIONS = [["create", "Create"], ["update", "Update"], ["skip", "Skip"]] as const;

function warning(f: Feature): string | null {
  const st = f.existing_docs?.status;
  if (f.action === "update" && !(st === "found" && f.existing_docs.confirmed))
    return st === "found" ? "The match to existing documentation is a guess. Confirm it below, or acknowledge."
      : "No verified existing documentation. Update needs a document to update.";
  if (f.action === "create" && st === "found") return "Documentation already exists. Creating a new set would duplicate it.";
  return null;
}

export function Stage04Actions(props: StepProps) {
  const { features, docTypes, reload, version, error, setError } = useFeatures(props.runId, props.stage);
  const { busy, run } = useAction(reload, setError);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const live = features.filter((f) => f.resolution === "resolved" || f.resolution === "manual");
  const editable = props.stage?.status === "awaiting_review";
  const title = (code: string) => docTypes.find((d) => d.code === code)?.title ?? code;
  const set = (ids: string[], action: string, ack = false) => run(() => api.setActions(props.runId, ids, action, ack));

  return (
    <StageShell {...props} changeKey={version} confirmLabel="Confirm actions" nextTitle="Document selection">
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {editable && (
        <div className="bulk">
          <label className="check"><input type="checkbox" checked={sel.size === live.length && live.length > 0}
            onChange={() => setSel(sel.size === live.length ? new Set() : new Set(live.map((f) => f.id)))} /> Select all</label>
          <span className="muted small">{sel.size} selected</span>
          {ACTIONS.map(([a, l]) => <button key={a} type="button" className="secondary" disabled={busy || sel.size === 0}
            onClick={() => set([...sel], a)}>Set to {l}</button>)}
        </div>
      )}
      <ul className="cards">
        {live.map((f) => {
          const ex = f.existing_docs ?? { status: "not_checked" };
          const warn = warning(f);
          return (
            <li key={f.id} className="card">
              <div className="card__head">
                <label className="check card__title">
                  {editable && <input type="checkbox" checked={sel.has(f.id)} onChange={() => {
                    const n = new Set(sel); if (n.has(f.id)) n.delete(f.id); else n.add(f.id); setSel(n);
                  }} />}
                  <span>{f.label}</span>
                </label>
                <div className="seg" role="radiogroup" aria-label={`Action for ${f.label}`}>
                  {ACTIONS.map(([a, l]) => (
                    <button key={a} type="button" role="radio" aria-checked={f.action === a} className={f.action === a ? "is-on" : ""}
                      disabled={!editable || busy} onClick={() => set([f.id], a)}>{l}</button>
                  ))}
                </div>
              </div>
              <div className="existing">
                {ex.status === "found" && ex.match ? (
                  <>
                    <p className="small">Existing documentation: {ex.match.html_url
                      ? <a href={ex.match.html_url} target="_blank" rel="noreferrer">{ex.match.path}</a> : ex.match.path}
                      <span className="muted"> ({ex.confirmed ? "confirmed" : `matched by ${ex.match.method}`}{ex.mock ? ", mock" : ""})</span></p>
                    <ul className="doc-chips">
                      {Object.entries(ex.documents ?? {}).map(([code, d]) => (
                        <li key={code} className="chip-static">{code === "page" ? "Single page" : `${code} ${title(code)}`}
                          {d.last_updated && <span className="muted"> {d.last_updated.slice(0, 10)}</span>}</li>
                      ))}
                    </ul>
                  </>
                ) : <p className="small muted">{ex.detail ?? "Not checked."}</p>}
                {editable && <ExistingControls f={f} busy={busy}
                  confirm={(path) => run(() => api.setExisting(props.runId, f.id, path))} />}
              </div>
              {warn && f.action !== "skip" && (
                <div className={`notice ${f.action_ack ? "" : "notice--warn"} small`}>
                  <p>{warn}</p>
                  {editable && (
                    <label className="check"><input type="checkbox" checked={f.action_ack} disabled={busy}
                      onChange={() => set([f.id], f.action!, !f.action_ack)} />
                      <span>I understand; keep {f.action === "update" ? "Update" : "Create"}</span></label>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </StageShell>
  );
}

function ExistingControls({ f, busy, confirm }: { f: Feature; busy: boolean; confirm: (p: string | null) => void }) {
  const [path, setPath] = useState(f.existing_docs?.match?.path ?? "");
  const cands = f.existing_docs?.candidates ?? [];
  return (
    <details className="small existing__fix">
      <summary>{f.existing_docs?.confirmed ? "Change the documentation location" : "Confirm or correct the documentation location"}</summary>
      <div className="decide__row">
        <label className="sr-only" htmlFor={`path-${f.id}`}>Path in the docs repository</label>
        <input id={`path-${f.id}`} list={`cands-${f.id}`} value={path} placeholder="features/event-hub" onChange={(e) => setPath(e.target.value)} />
        <datalist id={`cands-${f.id}`}>{cands.map((c) => <option key={c.path} value={c.path}>{c.method}</option>)}</datalist>
        <button type="button" className="secondary" disabled={busy || !path.trim()} onClick={() => confirm(path.trim())}>Use this location</button>
        <button type="button" className="link" disabled={busy} onClick={() => confirm(null)}>There is no existing documentation</button>
      </div>
    </details>
  );
}
