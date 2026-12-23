import { useState } from "react";
import { api } from "../api";
import { AddDocumentType } from "../components/AddDocumentType";
import { DocumentTable } from "../components/DocumentTable";
import { ExpandAll } from "../components/ExpandAll";
import { FeaturePicker } from "../components/FeaturePicker";
import { Regenerate } from "../components/Regenerate";
import { StageShell, useSteps, type StepProps } from "../components/StageShell";
import { useLoad } from "../components/useLoad";
import type { DocType, Feature, LibraryDoc } from "../types";
import { useAction, useFeatures } from "./useFeatures";

const MODES = [["all", "All"], ["recommended", "Recommended"], ["custom", "Choose"]] as const;

export function Stage05Documents(props: StepProps) {
  const { step } = useSteps();
  const { features, docTypes, reload, version, error, setError } = useFeatures(props.runId, props.stage);
  const { busy, run } = useAction(reload, setError);
  const live = features.filter((f) => (f.resolution === "resolved" || f.resolution === "manual") && (f.action === "create" || f.action === "update"));
  const st = props.stage?.status;
  const open = st === "awaiting_review";
  // no source and no requirement depends on the choice of documents, so it can be changed at any time
  const editable = open || st === "completed" || st === "stale";
  const [closed, setClosed] = useState<Set<string>>(new Set());
  const masters = useLoad(() => api.masterFeatures(props.workspaceId), [props.stage?.attempt]);
  const library = useLoad(() => api.libraryDocuments(props.workspaceId), [props.stage?.attempt]);
  const reloadDocs = async () => { await Promise.all([library.reload(), masters.reload()]); };
  const here = new Set(live.map((f) => f.master_id));
  const put = (ids: string[], mode: string, documents?: string[], add = false) =>
    run(async () => { await api.setDocuments(props.runId, { feature_ids: ids, mode, documents, add_dependencies: add }); if (!open) await props.onChanged(); });

  return (
    <StageShell {...props} changeKey={version} confirmLabel="Confirm documents" nextTitle="Source discovery">
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {st === "completed" && <p className="small">You can change the documents at any time. Your sources and approvals up to {step(12)} stay as they are. To add or take out features, press Change this step.</p>}
      {st === "completed" && <NewDocuments {...props} live={live} titles={new Map(docTypes.map((t) => [t.code, t.title]))} version={version} />}
      {open && <FeaturePicker features={(masters.data?.features ?? []).filter((m) => !here.has(m.id))} busy={busy}
        onAdd={(ids) => run(() => api.selectFeatures(props.runId, ids, []))} />}
      {editable && live.length > 1 && (
        <div className="bulk">
          <span className="small">For every feature:</span>
          {MODES.slice(0, 2).map(([m, l]) => <button key={m} type="button" className="secondary" disabled={busy}
            onClick={() => put(live.map((f) => f.id), m)}>Select {l.toLowerCase()}</button>)}
        </div>
      )}
      {editable && <AddDocumentType runId={props.runId} onAdded={reload} />}
      {docTypes.some((t) => t.custom) && (
        <ul className="doc-chips">
          {docTypes.filter((t) => t.custom).map((t) => (
            <li key={t.code} className="chip-static">{t.code} {t.title}{t.optional && <span className="muted"> single features</span>}
              {editable && <> <button type="button" className="link" disabled={busy} aria-label={`Remove the document type ${t.title}`}
                onClick={() => run(() => api.removeDocumentType(props.runId, t.code))}>Remove</button></>}</li>
          ))}
        </ul>
      )}
      {live.length > 0 && (
        <div className="list-head">
          <h2>Features <span className="muted small">{live.length}</span></h2>
          <ExpandAll ids={live.map((f) => f.id)} isOpen={(id) => !closed.has(id)} setAll={(v) => setClosed(new Set(v ? [] : live.map((f) => f.id)))} />
        </div>
      )}
      <ul className="cards">
        {live.map((f) => <FeatureDocs key={f.id} f={f} types={docTypes} editable={editable} busy={busy} put={put}
          generated={(library.data?.documents ?? []).filter((d) => f.master_id && d.master_id === f.master_id)} reloadDocs={reloadDocs}
          remove={open && live.length > 1 ? () => run(() => api.selectFeatures(props.runId, [], [f.id])) : undefined} runId={props.runId} reload={reload}
          open={!closed.has(f.id)} toggleOpen={() => setClosed((c) => { const n = new Set(c); if (!n.delete(f.id)) n.add(f.id); return n; })} />)}
      </ul>
    </StageShell>
  );
}

/** The choice was changed after documents had been written: write the new ones, or only bring the later steps up to date. */
function NewDocuments({ live, titles, version, ...p }: StepProps & { live: Feature[]; titles: Map<string, string>; version: number }) {
  const at = (n: number) => p.stages?.find((s) => s.stage_no === n);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const written = useLoad(() => api.documents(p.runId), [p.runId, version, at(13)?.status]);
  if (at(12)?.status !== "completed" || !written.data || !["ready", "stale"].includes(at(13)?.status ?? "")) return null;
  const missing = live.flatMap((f) => f.documents.filter((code) => !written.data!.documents.some((d) => d.feature_id === f.id && d.code === code))
    .map((code) => ({ id: `${f.id}-${code}`, feature_id: f.id, code, title: `${f.label}: ${titles.get(code) ?? code}` })));
  const start = async (model: string | null, feedback: string, repos: string[] | null = null) => {
    await api.regenerate(p.runId, missing.map((m) => ({ feature_id: m.feature_id, code: m.code })), feedback, model, repos);
    await p.onChanged();
    p.onGoto?.(13);
  };
  return (
    <div className="run-box">
      <p className="run-box__text">{missing.length ? `${missing.length === 1 ? "1 document is" : `${missing.length} documents are`} chosen but not written yet: ${missing.slice(0, 4).map((m) => m.title).join(", ")}${missing.length > 4 ? ` and ${missing.length - 4} more` : ""}.`
        : "The steps after 12 are not up to date with the documents chosen here."}</p>
      <button type="button" className="primary" disabled={busy} onClick={async () => {
        if (missing.length) return setAsking(true);
        setBusy(true);
        setError(null);
        try { await start(null, ""); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
      }}>{missing.length ? `Write ${missing.length === 1 ? "it" : "them"} now` : busy ? "Starting…" : "Update the later steps"}</button>
      {error && <p className="field__error" role="alert">{error}</p>}
      {asking && <Regenerate documents={missing} workspaceId={p.workspaceId} route="long_document" title={missing.length === 1 ? `Write ${missing[0].title}?` : `Write ${missing.length} documents?`} confirm="Write"
        check={(model, repos) => api.previewRun(p.runId, missing, model, false, repos)} onStart={start} onClose={() => setAsking(false)} />}
    </div>
  );
}

function FeatureDocs({ f, types: all, editable, busy, put, runId, reload, open, toggleOpen, generated, reloadDocs, remove }: {
  generated: LibraryDoc[]; reloadDocs: () => Promise<void>; remove?: () => void;
  f: Feature; types: DocType[]; runId: string; reload: () => Promise<void>; open: boolean; toggleOpen: () => void; editable: boolean; busy: boolean;
  put: (ids: string[], mode: string, docs?: string[], add?: boolean) => void;
}) {
  // types added for other single features are offered below the list instead of in it
  const types = all.filter((t) => !t.optional || f.documents.includes(t.code));
  const others = all.filter((t) => !types.includes(t));
  const rec = new Map(f.recommendations.map((r) => [r.code, r]));
  const existing = new Set(Object.keys(f.existing_docs?.documents ?? {}));
  const problems = Object.entries(f.dependency_problems ?? {});
  const toggle = (code: string) => {
    const next = f.documents.includes(code) ? f.documents.filter((c) => c !== code) : [...f.documents, code];
    put([f.id], "custom", next);
  };
  return (
    <li className="card">
      <div className="card__head">
        <p className="card__title"><button type="button" className="disclose" aria-expanded={open} onClick={toggleOpen}>{f.label}</button> <span className="muted small">{f.action === "update" ? "Update" : "Create"}, {f.documents.length} of {types.length}</span></p>
        <div className="seg" role="radiogroup" aria-label={`Documents for ${f.label}`}>
          {MODES.map(([m, l]) => (
            <button key={m} type="button" role="radio" aria-checked={f.doc_mode === m} className={f.doc_mode === m ? "is-on" : ""}
              disabled={!editable || busy || (m === "custom" && f.doc_mode === "custom")}
              onClick={() => put([f.id], m, m === "custom" ? f.documents : undefined)}>{l}</button>
          ))}
        </div>
      </div>
      {open && <ul className="doc-grid">
        {types.map((t) => {
          const on = f.documents.includes(t.code);
          const r = rec.get(t.code);
          return (
            <li key={t.code} className={`doc ${on ? "doc--on" : ""}`}>
              <label className="check">
                <input type="checkbox" checked={on} disabled={!editable || busy} onChange={() => toggle(t.code)} />
                <span><strong>{t.code}</strong> {t.title}</span>
              </label>
              <span className="doc__meta">
                {f.action === "update" && (existing.has(t.code) ? "Exists. " : "New. ")}
                {r?.recommended && f.action === "update" ? <span className="rec">Recommended. </span> : null}
                {f.action === "update" && r ? r.reason : t.requires.length ? `Needs ${t.requires.join(", ")}.` : t.optional ? "Added for this feature." : t.custom ? "Added in this workspace." : ""}
              </span>
            </li>
          );
        })}
      </ul>}
      {open && generated.length > 0 && (
        <details className="generated">
          <summary>Already generated: {new Set(generated.map((d) => d.doc_key)).size} documents, {generated.length} versions <span className="muted small">New documents get the next version number.</span></summary>
          <DocumentTable docs={generated} onChanged={reloadDocs} />
        </details>
      )}
      {open && editable && (
        <div className="doc-more">
          <AddDocumentType runId={runId} feature={{ id: f.id, label: f.label }} onAdded={reload} />
          {others.length > 0 && <span className="small muted">Added for other features:</span>}
          {others.map((t) => <button key={t.code} type="button" className="link" disabled={busy} aria-label={`Use ${t.title} for ${f.label}`}
            onClick={() => toggle(t.code)}>+ {t.title}</button>)}
          {remove && <button type="button" className="link" disabled={busy} aria-label={`Take ${f.label} out of this run`} onClick={remove}>Take out of this run</button>}
        </div>
      )}
      {problems.length > 0 && (
        <div className="notice notice--warn small">
          {problems.map(([code, miss]) => <p key={code}>{code} needs {miss.join(", ")}, which is neither selected nor existing.</p>)}
          {editable && <button type="button" className="secondary" disabled={busy} onClick={() => put([f.id], "custom", f.documents, true)}>Add the required documents</button>}
        </div>
      )}
    </li>
  );
}
