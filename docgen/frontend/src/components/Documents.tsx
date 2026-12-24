import { Fragment, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "../api";
import { downloadHtml } from "../markdown";
import type { DocFull, DocMeta } from "../types";
import { STATUS_TEXT } from "../status";
import { DocumentEditor } from "./DocumentEditor";
import { MarkdownView } from "./MarkdownView";
import { Regenerate } from "./Regenerate";
import type { Doing } from "./writing";
import { WritingLine } from "./WritingLine";
import { CtaLabel, FullViewButton, PreviewLabel } from "./FullScreen";
import { DiscussionLog, FROM_REQUIREMENTS } from "./DiscussionLog";


/** Documents grouped by feature, with a reader. `actions` renders extra controls for the open document. `again`: they can be written again from here. */
export function Documents({ runId, docs, actions, extraColumns, again, doing, onEdited }: {
  runId: string;
  docs: DocMeta[];
  actions?: (d: DocFull, reload: () => Promise<void>) => ReactNode;
  extraColumns?: (d: DocMeta) => ReactNode;
  /** Documents can be edited from here; called when a new version was saved. */
  onEdited?: () => Promise<void>;
  /** What happens with a document now, while the step writes. */
  doing?: (d: DocMeta) => Doing | null;
  again?: { workspaceId: string; onStarted: () => Promise<void> };
}) {
  const [editing, setEditing] = useState<DocMeta | null>(null);
  const [redo, setRedo] = useState<DocMeta[] | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [doc, setDoc] = useState<DocFull | null>(null);
  const [tab, setTab] = useState<"read" | "source" | "history">("read");
  const groups = useMemo(() => {
    const m = new Map<string, DocMeta[]>();
    docs.forEach((d) => m.set(d.feature, [...(m.get(d.feature) ?? []), d]));
    return [...m.entries()];
  }, [docs]);

  const [fileError, setFileError] = useState<string | null>(null);
  const diagramBase = `/api/runs/${runId}/diagrams/`;
  async function saveHtml(d: DocMeta) {
    setFileError(null);
    try {
      const full = await api.document(runId, d.id);
      const name = d.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
      await downloadHtml(`${name}.html`, d.title, full.markdown, diagramBase);
    } catch (e) {
      setFileError((e as Error).message);
    }
  }
  const files = (d: DocMeta) => (
    <span className="file-links">
      <button type="button" className="cta-pill" onClick={() => saveHtml(d)} aria-label={`Download ${d.title} as HTML`}><CtaLabel icon="download" text="HTML" /></button>
      <a className="cta-pill" href={api.documentUrl(runId, d.id)} download aria-label={`Download ${d.title} as Markdown`}><CtaLabel icon="download" text="Markdown" /></a>
    </span>
  );

  const load = async (id: string) => setDoc(await api.document(runId, id));
  useEffect(() => { if (openId) load(openId).catch(() => setDoc(null)); }, [openId]); // eslint-disable-line react-hooks/exhaustive-deps
  // keep the reader on the latest version when a review creates a new one
  useEffect(() => {
    const listed = doc && docs.find((d) => d.id === doc.id);
    if (listed && listed.status !== doc.status) load(doc.id).catch(() => undefined);
    if (doc && !listed) {
      const same = docs.find((d) => d.feature_id === doc.feature_id && d.code === doc.code);
      if (same) setOpenId(same.id);
    }
  }, [docs]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="docs">
      <div className="docs__list">
        {fileError && <div className="notice notice--error" role="alert">{fileError}</div>}
        {groups.map(([feature, list]) => (
          <section key={feature} className="block">
            <div className="list-head"><h2>{feature}</h2>
              {again && list.length > 1 && <button type="button" className="link" onClick={() => setRedo(list)} aria-label={`Regenerate all documents of ${feature}`}>Regenerate all {list.length}</button>}</div>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Document</th><th>Version</th><th>Status</th><th>Sources cited</th><th>Checks</th><th>Preview</th><th>Download</th>{onEdited && <th />}{again && <th />}{extraColumns && <th />}</tr></thead>
                <tbody>
                  {list.map((d) => {
                    const errs = d.issues.filter((i) => i.severity === "error").length;
                    const warns = d.issues.filter((i) => i.severity === "warning").length;
                    const now = doing?.(d);
                    return (
                      <Fragment key={d.id}>
                      <tr className={openId === d.id ? "row-open" : ""}>
                        <td><button type="button" className="link" onClick={() => { setOpenId(d.id); setTab("read"); }}>
                          <strong>{d.code}</strong> {d.doc_title}</button>
                          {d.origin === "human" && <span className="pill">edited by {d.created_by}</span>}
                          {d.stale && <span className="pill pill--warn">out of date</span>}</td>
                        <td>v{d.version}</td>
                        <td><span className={`status status--doc-${d.status}`}>{STATUS_TEXT[d.status]}</span>
                          {d.reviewed_by && <span className="muted small"> by {d.reviewed_by}</span>}</td>
                        <td>{d.citations}{d.unknowns ? <span className="warn-text small">, {d.unknowns} unknown</span> : null}</td>
                        <td className={errs ? "bad" : warns ? "warn-text" : "ok"}>{errs ? `${errs} error(s)` : warns ? `${warns} warning(s)` : "OK"}</td>
                        <td><button type="button" className="preview-cta" aria-label={`Preview ${d.title}`}
                          onClick={() => { setOpenId(d.id); setTab("read"); }}><PreviewLabel text="Preview" /></button></td>
                        <td>{files(d)}</td>
                        {onEdited && <td>{d.code !== "J" && <button type="button" className="link" aria-label={`Edit ${d.title}`} disabled={!!now} onClick={() => setEditing(d)}>Edit</button>}</td>}
                        {again && <td><button type="button" className="link" aria-label={`Regenerate ${d.title}`} onClick={() => setRedo([d])}>Regenerate</button></td>}
                        {extraColumns && <td>{extraColumns(d)}</td>}
                      </tr>
                      {now && <tr className="writing-row"><td colSpan={7 + (onEdited ? 1 : 0) + (again ? 1 : 0) + (extraColumns ? 1 : 0)}><WritingLine title={d.title} next={d.version + 1} d={now} /></td></tr>}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        ))}
      </div>
      {editing && onEdited && <DocumentEditor doc={{ ...editing, run_id: runId }} onClose={() => setEditing(null)} onSaved={onEdited} />}
      {again && redo && (
        <Regenerate documents={redo} workspaceId={again.workspaceId} route={redo.length === 1 ? `document:${redo[0].doc_key}` : "long_document"} onClose={() => setRedo(null)}
          check={(model, repos) => api.previewRun(runId, redo.map((d) => ({ feature_id: d.feature_id, code: d.code })), model, false, repos)}
          onStart={async (model, feedback, repos) => {
            await api.regenerate(runId, redo.map((d) => ({ feature_id: d.feature_id, code: d.code })), feedback, model, repos);
            await again.onStarted();
          }} />
      )}
      {doc && (
        <article className="reader" aria-label={doc.title}>
          <div className="reader__head">
            <div>
              <p className="muted small">{doc.feature}, version {doc.version}, {doc.path}</p>
              <h2>{doc.title}</h2>
            </div>
            <div className="reader__tools">{onEdited && doc.can_edit && <button type="button" className="secondary" onClick={() => setEditing(doc)}>Edit</button>}<span className="small reader__dl">Download: {files(doc)}</span>
              <button type="button" className="cta-pill cta-pill--quiet" onClick={() => { setOpenId(null); setDoc(null); }}><CtaLabel icon="close" text="Close" /></button></div>
          </div>
          {doc.issues.length > 0 && (
            <ul className="issues">{doc.issues.map((i, k) => <li key={k} className={`issue issue--${i.severity}`}>{i.message}</li>)}</ul>
          )}
          {doc.stale && <div className="notice notice--warn small">Out of date: {doc.stale_reasons.map((r) => r.detail).join(" ")}</div>}
          {doc.review_comment && <p className="small">Reviewer comment: “{doc.review_comment}”</p>}
          {actions?.(doc, async () => { await load(doc.id); })}
          <div className="seg" role="tablist">
            {(["read", "source", "history"] as const).map((t) => (
              <button key={t} type="button" role="tab" aria-selected={tab === t} className={tab === t ? "is-on" : ""}
                onClick={() => setTab(t)}>{{ read: "Read", source: "Markdown", history: `History (${doc.history.length})` }[t]}</button>
            ))}
          </div>
          {tab === "read" && <><p className="reader__full"><FullViewButton label="Open in side panel" title={doc.title} subtitle={`${doc.feature}, version ${doc.version}`}>{() => <MarkdownView markdown={doc.markdown} diagramBase={diagramBase} />}</FullViewButton></p>
            {FROM_REQUIREMENTS.includes(doc.code) && <DiscussionLog runId={runId} featureId={doc.feature_id} />}
            <MarkdownView markdown={doc.markdown} diagramBase={diagramBase} /></>}
          {tab === "source" && <pre className="md-source">{doc.markdown}</pre>}
          {tab === "history" && (
            <ol className="history">{doc.history.map((h) => (
              <li key={h.id}>v{h.version}: {STATUS_TEXT[h.status as DocMeta["status"]] ?? h.status}, {h.origin === "human" ? `edited by ${h.created_by}` : `generated`},
                {" "}{new Date(h.created_at).toLocaleString()}{h.review_comment ? `. “${h.review_comment}”` : ""}</li>
            ))}</ol>
          )}
        </article>
      )}
    </div>
  );
}
