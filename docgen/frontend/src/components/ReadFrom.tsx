import { useState } from "react";
import { api } from "../api";

type Act = (fn: () => Promise<unknown>) => Promise<void>;

/** What the other choice is called in this project: it names only what is switched on. */
export const toolsOf = (on: string[]) => [on.includes("jira") && "Jira", on.includes("confluence") && "Confluence"].filter(Boolean).join(" and ");

/** Where the documents of one feature come from. */
export function ReadFrom({ label, filesOnly, tools, busy, onChange }: { label: string; filesOnly: boolean; tools: string; busy: boolean; onChange: (filesOnly: boolean) => void }) {
  return (
    <label className="inline-field">Read from
      <select value={filesOnly ? "files" : "tools"} disabled={busy} aria-label={`Where the documents of ${label} come from`} onChange={(e) => onChange(e.target.value === "files")}>
        <option value="tools">{tools || "Jira and Confluence"}</option>
        <option value="files">Uploaded files only</option>
      </select>
    </label>
  );
}

/** The same for every feature, with one press. Says how it is now. */
export function ReadFromAll({ total, files, tools, busy, onAll }: { total: number; files: number; tools: string; busy: boolean; onAll: (filesOnly: boolean) => void }) {
  const other = tools || "Jira and Confluence";
  return (
    <div className="read-all">
      <p className="small"><strong>Where documents come from.</strong>{" "}
        {files === 0 ? `All features use ${other}.` : files === total ? "All features use uploaded files only." : `${total - files} of ${total} features use ${other}, ${files} uploaded files only.`}{" "}
        <span className="muted">You can also choose for each feature below.</span></p>
      <div className="row-actions">
        {files < total && <button type="button" className="link" disabled={busy} onClick={() => onAll(true)}>Use uploaded files for all</button>}
        {files > 0 && <button type="button" className="link" disabled={busy} onClick={() => onAll(false)}>Use {other} for all</button>}
      </div>
    </div>
  );
}

const KINDS: [string, string][] = [["", "Detect from the title"], ["prd", "PRD"], ["brd", "BRD"], ["frs", "FRS"], ["srs", "SRS"], ["hld", "HLD"], ["lld", "LLD"], ["sdd", "SDD"],
  ["api_spec", "API spec"], ["design", "Design"], ["test", "Test"], ["other", "Other"]];

/** Uploaded files of a feature in step 3, with the button to add more. */
export function FeatureFiles({ runId, fid, label, files, needed, editable, busy, act }: {
  runId: string; fid: string; label: string; files: { id: string; title: string; doc_type: string }[]; needed: boolean; editable: boolean; busy: boolean; act: Act;
}) {
  const [type, setType] = useState("");
  const [problems, setProblems] = useState<string[]>([]);
  const upload = (list: File[]) => act(async () => {
    const failed: string[] = [];
    for (const f of list) try { await api.uploadSource(runId, fid, f, type); } catch (e) { failed.push((e as Error).message); }
    setProblems(failed);
  });
  if (!editable && !files.length) return null;
  return (
    <div className="feature-files">
      {files.length > 0 ? <ul className="plain-list">{files.map((s) => <li key={s.id}>{s.title} <span className="small muted">{s.doc_type === "other" ? "" : s.doc_type.toUpperCase()}</span>{" "}
        {editable && <button type="button" className="link" disabled={busy} aria-label={`Remove ${s.title}`} onClick={() => act(() => api.removeFile(runId, fid, s.id))}>Remove</button>}</li>)}</ul>
        : needed && <p className="small warn-text">No file yet. Upload one here or in step 6.</p>}
      {editable && <div className="add-docs__row">
        <label className="inline-field">Type<select value={type} disabled={busy} aria-label={`Type of the files for ${label}`} onChange={(e) => setType(e.target.value)}>{KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        <label className="file-btn"><input type="file" multiple disabled={busy} aria-label={`Upload files for ${label}`} accept=".pdf,.docx,.txt,.md,.html,.htm,.png,.jpg,.jpeg"
          onChange={(e) => { const fs = [...(e.target.files ?? [])]; e.target.value = ""; if (fs.length) upload(fs); }} />Upload files (PDF, Word, text, images, scans)</label></div>}
      {problems.map((p) => <p key={p} className="field__error" role="alert">{p}</p>)}
    </div>
  );
}
