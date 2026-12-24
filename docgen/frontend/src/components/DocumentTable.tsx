import { Fragment, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { saveBlob } from "../markdown";
import type { LibraryDoc } from "../types";
import { ConfirmDialog } from "./ConfirmDialog";
import { DocumentEditor } from "./DocumentEditor";
import { DocumentPreview, saveAsHtml } from "./DocumentPreview";
import { Regenerate } from "./Regenerate";
import { useWriting } from "./writing";
import { WritingLine } from "./WritingLine";
import { STATUS_TEXT } from "../status";
import { PreviewLabel } from "./FullScreen";

const uniq = <T, >(xs: T[]) => [...new Set(xs)];
const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

/** Generated documents with all their versions: filter, preview, download, write again, delete. */
export function DocumentTable({ docs, showFeature, onChanged, onRun }: {
  docs: LibraryDoc[]; showFeature?: boolean; onChanged: () => Promise<void>; /** Open a step of a run. */ onRun?: (wsId: string, runId: string, step?: number) => Promise<void>;
}) {
  const [type, setType] = useState("");
  const [version, setVersion] = useState("latest");
  const [status, setStatus] = useState("");
  const [workspace, setWorkspace] = useState("");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [preview, setPreview] = useState<LibraryDoc | null>(null);
  const [editing, setEditing] = useState<LibraryDoc | null>(null);
  const [deleting, setDeleting] = useState<LibraryDoc[] | null>(null);
  const [again, setAgain] = useState<LibraryDoc[] | null>(null);
  const [showing, setShowing] = useState<LibraryDoc[] | null>(null);
  const [note, setNote] = useState<{ title: string; why: string }[]>([]);
  const [error, setError] = useState<string | null>(null);
  // new versions appear by themselves while documents are being written
  const progress = useWriting(docs);
  const now = docs.filter((d) => d.writing);
  const writing = now.length > 0;
  const columns = 7 + (showFeature ? 1 : 0) + (new Set(docs.map((d) => d.workspace_id)).size > 1 ? 1 : 0);
  useEffect(() => {
    if (!writing) return;
    const t = window.setInterval(() => void onChanged(), 4000);
    return () => window.clearInterval(t);
  }, [writing]); // eslint-disable-line react-hooks/exhaustive-deps

  const types = useMemo(() => [...new Map(docs.map((d) => [d.doc_key, d.doc_title])).entries()], [docs]);
  const versions = useMemo(() => uniq(docs.map((d) => d.version)).sort((a, b) => b - a), [docs]);
  const statuses = useMemo(() => uniq(docs.map((d) => d.status)), [docs]);
  const workspaces = useMemo(() => [...new Map(docs.map((d) => [d.workspace_id, d.workspace])).entries()], [docs]);
  const shown = docs.filter((d) => (!type || d.doc_key === type) && (!status || d.status === status) && (!workspace || d.workspace_id === workspace)
    && (version === "all" || (version === "latest" ? d.latest : d.version === Number(version))));
  // only what is visible can be acted on
  const chosen = shown.filter((d) => picked.has(d.id));
  // a new version follows the newest one, so each document counts once whatever version is ticked
  const ident = (d: LibraryDoc) => `${d.workspace_id}-${d.master_id ?? d.feature}-${d.doc_key}`;
  const ids = new Set(chosen.map(ident));
  const newest = docs.filter((d) => d.latest && !d.writing && ids.has(ident(d)));
  const all = shown.length > 0 && chosen.length === shown.length;
  const toggle = (id: string) => setPicked((p) => { const n = new Set(p); if (!n.delete(id)) n.add(id); return n; });
  const attempt = async (fn: () => Promise<unknown>) => { setError(null); try { await fn(); } catch (e) { setError((e as Error).message); } };

  return (
    <div className="doc-table">
      <div className="doc-filters">
        <label>Version
          <select value={version} onChange={(e) => setVersion(e.target.value)}>
            <option value="latest">Latest of each</option>
            <option value="all">All versions</option>
            {versions.map((v) => <option key={v} value={v}>v{v}</option>)}
          </select>
        </label>
        <label>Document
          <select value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">All documents</option>
            {types.map(([k, t]) => <option key={k} value={k}>{t}</option>)}
          </select>
        </label>
        <label>Status
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">Any status</option>
            {statuses.map((s) => <option key={s} value={s}>{STATUS_TEXT[s]}</option>)}
          </select>
        </label>
        {workspaces.length > 1 && (
          <label>Project
            <select value={workspace} onChange={(e) => setWorkspace(e.target.value)}>
              <option value="">All projects</option>
              {workspaces.map(([k, t]) => <option key={k} value={k}>{t}</option>)}
            </select>
          </label>
        )}
      </div>
      <div className="doc-actions">
        <span className="small muted" role="status">{chosen.length ? `${chosen.length} selected of ${shown.length}` : `${shown.length} of ${plural(docs.length, "version")} shown`}</span>
        <button type="button" className="secondary" disabled={!newest.length} onClick={() => setAgain(newest)}>Regenerate selected</button>
        <button type="button" className="secondary" disabled={!chosen.some((d) => d.master_id && !d.on_site)} onClick={() => setShowing(chosen.filter((d) => d.master_id && !d.on_site))}>Show selected in the docs site</button>
        <button type="button" className="secondary" disabled={!chosen.length}
          onClick={() => attempt(async () => saveBlob("documents.zip", await api.zipDocuments(chosen.map((d) => d.id))))}>Download selected (.zip)</button>
        <button type="button" className="secondary danger" disabled={!chosen.length} onClick={() => setDeleting(chosen)}>Delete selected</button>
      </div>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {writing && (
        <div className="notice small" role="status">
          <p><span className="spinner" aria-hidden="true" /> {now.length === 1 ? `${now[0].title} is being written.` : `${now.length} documents are being written: ${now.slice(0, 4).map((d) => d.title).join(", ")}${now.length > 4 ? ` and ${now.length - 4} more` : ""}.`} You can leave this page; new versions appear here as drafts.
            {onRun && progress.runOf(now[0]) && <>{" "}<button type="button" className="link" onClick={() => onRun(now[0].workspace_id, progress.runOf(now[0])!, 13)}>Show every detail in step 13</button></>}</p>
        </div>
      )}
      {!writing && progress.finished.length > 0 && <div className="notice small" role="status"><p>{progress.finished.length === 1 ? `The new version of ${progress.finished[0].title} is here.` : `${progress.finished.length} new versions are here.`} Approve {progress.finished.length === 1 ? "it" : "them"} in step 15 of the pipeline. The docs site keeps the version that was chosen for it.</p></div>}
      {progress.failed.length > 0 && <div className="notice notice--error small" role="alert"><ul>{progress.failed.map(({ doc, why }) => <li key={doc.id}>{doc.title} was not written: {why}</li>)}</ul></div>}
      {note.length > 0 && <div className="notice notice--warn small" role="status"><ul>{note.map((s, i) => <li key={i}>{s.title} was not started: {s.why}</li>)}</ul></div>}
      {shown.length === 0 ? <p className="muted">No document matches these filters.</p> : (
        <div className="table-wrap">
          <table>
            <thead><tr>
              <th className="col-check"><input type="checkbox" checked={all} aria-label="Select every document shown"
                onChange={() => setPicked(all ? new Set() : new Set(shown.map((d) => d.id)))} /></th>
              {showFeature && <th>Feature</th>}<th>Document</th><th>Version</th><th>Status</th><th>Created</th>{workspaces.length > 1 && <th>Project</th>}<th>Open or download</th><th /></tr></thead>
            <tbody>
              {shown.map((d) => {
                const name = `${d.title}, version ${d.version}`;
                const doing = progress.doing(d);
                return (
                  <Fragment key={d.id}>
                  <tr>
                    <td className="col-check"><input type="checkbox" checked={picked.has(d.id)} aria-label={`Select ${name}`} onChange={() => toggle(d.id)} /></td>
                    {showFeature && <td>{d.feature}</td>}
                    <td>{d.doc_title}{d.origin === "human" && <span className="pill">edited by {d.created_by}</span>}{d.stale && <span className="pill pill--warn">out of date</span>}</td>
                    <td className="nowrap">v{d.version}{d.latest && <span className="pill">latest</span>}{d.on_site && <span className="pill pill--ok">in the docs site</span>}</td>
                    <td><span className={`status status--doc-${d.status}`}>{STATUS_TEXT[d.status]}</span></td>
                    <td className="small nowrap">{new Date(d.created_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}</td>
                    {workspaces.length > 1 && <td className="small">{d.workspace}</td>}
                    <td><span className="file-links">
                      <button type="button" className="preview-cta" aria-label={`Preview ${name}`} onClick={() => setPreview(d)}><PreviewLabel text="Preview" /></button>
                      {d.on_site && d.master_id && <a href={`#ws-${d.workspace_id}/docs/${d.master_id}/${d.doc_key}`} target="_blank" rel="noreferrer" aria-label={`Open ${name} in the docs site`}>Docs site</a>}
                      {!d.on_site && d.master_id && <button type="button" className="link" aria-label={`Show ${name} in the docs site`} onClick={() => setShowing([d])}>Show in docs site</button>}
                      <button type="button" className="link" aria-label={`Download ${name} as HTML`} onClick={() => attempt(() => saveAsHtml(d))}>HTML</button>
                      <a href={api.documentUrl(d.run_id, d.id)} download aria-label={`Download ${name} as Markdown`}>Markdown</a>
                    </span></td>
                    <td><span className="file-links">
                      {d.latest && d.code !== "J" && <button type="button" className="link" disabled={d.writing} aria-label={`Edit ${name}`} onClick={() => setEditing(d)}>Edit</button>}
                      {d.latest && <button type="button" className="link" disabled={d.writing} aria-label={`Regenerate ${name}`} onClick={() => setAgain([d])}>Regenerate</button>}
                      <button type="button" className="link bad" aria-label={`Delete ${name}`} onClick={() => setDeleting([d])}>Delete</button>
                    </span></td>
                  </tr>
                  {doing && <tr className="writing-row"><td /><td colSpan={columns - 1}><WritingLine title={d.title} next={d.version + 1} d={doing} /></td></tr>}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {preview && <DocumentPreview doc={preview} onClose={() => setPreview(null)} onEdited={onChanged} />}
      {editing && <DocumentEditor doc={editing} onClose={() => setEditing(null)} onSaved={onChanged} />}
      {again && (
        <Regenerate documents={again} workspaceId={uniq(again.map((d) => d.workspace_id)).length === 1 ? again[0].workspace_id : null}
          route={again.length === 1 ? `document:${again[0].doc_key}` : "long_document"} onClose={() => setAgain(null)} onSaved={onChanged}
          check={(model, repos) => api.previewDocuments(again.map((d) => d.id), model, repos)}
          onStart={async (model, feedback, repos) => {
            const r = await api.regenerateDocuments(again.map((d) => d.id), model, feedback, repos);
            setNote(r.skipped);
            setPicked(new Set());
            await onChanged();
            window.setTimeout(() => void onChanged(), 1500);     // in case the server had not begun yet
          }} />
      )}
      {showing && <ShowDialog docs={showing} all={docs} onClose={() => setShowing(null)} onDone={onChanged} />}
      {deleting && (
        <ConfirmDialog title={`Delete ${plural(deleting.length, "document version")}?`} confirm={deleting.length === 1 ? "Delete document" : `Delete ${deleting.length} documents`}
          onClose={() => setDeleting(null)}
          onConfirm={async () => { await api.deleteDocuments(deleting.map((d) => d.id)); setPicked(new Set()); await onChanged(); }}>
          <ul className="confirm__list">{deleting.map((d) => <li key={d.id}>{d.title}, v{d.version} ({STATUS_TEXT[d.status].toLowerCase()})</li>)}</ul>
          <p className="small">This cannot be undone. Other versions are kept.
            {deleting.some((d) => d.status === "published") ? " Pages already published to the docs site stay there." : ""}</p>
        </ConfirmDialog>
      )}
    </div>
  );
}

/** Asks before readers see another version. Of several versions of one document the newest one counts, as on the server. */
function ShowDialog({ docs, all, onClose, onDone }: { docs: LibraryDoc[]; all: LibraryDoc[]; onClose: () => void; onDone: () => Promise<void> }) {
  const same = (a: LibraryDoc, b: LibraryDoc) => a.master_id === b.master_id && a.doc_key === b.doc_key;
  const take = docs.filter((d) => !docs.some((x) => same(x, d) && x.version > d.version));
  const drafts = take.filter((d) => d.status !== "approved" && d.status !== "published").length;
  async function go() {
    for (const ws of uniq(take.map((d) => d.workspace_id))) await api.showVersions(ws, take.filter((d) => d.workspace_id === ws).map((d) => d.id));
    await onDone();
  }
  return (
    <ConfirmDialog title={take.length === 1 ? "Show this version in the docs site?" : `Show these ${take.length} versions in the docs site?`} confirm="Show" working="Saving…" safe onConfirm={go} onClose={onClose}>
      <ul className="small">{take.slice(0, 12).map((d) => {
        const old = all.find((x) => x.on_site && same(x, d));
        return <li key={d.id}>{d.title}: version {d.version} ({STATUS_TEXT[d.status].toLowerCase()}){old ? ` instead of version ${old.version}` : ", not shown until now"}</li>;
      })}{take.length > 12 && <li>and {take.length - 12} more</li>}</ul>
      <p className="small">It stays until you choose another version. The public site changes only when you update it.</p>
      {drafts > 0 && <p className="small warn-text">{drafts === take.length ? (take.length === 1 ? "This is a draft" : "These are drafts") : `${drafts} of them are drafts`}, which readers do not see. They keep what they have until it is approved.</p>}
    </ConfirmDialog>
  );
}
