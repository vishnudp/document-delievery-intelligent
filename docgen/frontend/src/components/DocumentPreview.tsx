import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { downloadHtml } from "../markdown";
import type { LibraryDoc } from "../types";
import { STATUS_TEXT } from "../status";
import { DocumentEditor } from "./DocumentEditor";
import { MarkdownView } from "./MarkdownView";
import { useLoad } from "./useLoad";

const diagramBase = (d: { run_id: string }) => `/api/runs/${d.run_id}/diagrams/`;

type Doc = Pick<LibraryDoc, "id" | "run_id" | "title" | "version" | "status" | "created_at"> & { workspace?: string };

export async function saveAsHtml(d: Doc) {
  const full = await api.document(d.run_id, d.id);
  const name = `${d.title} v${d.version}`.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  await downloadHtml(`${name}.html`, d.title, full.markdown, diagramBase(d));
}

/** One version of a document, full size. */
export function DocumentPreview({ doc, onClose, onEdited }: { doc: Doc; onClose: () => void; /** A new version was saved from here. */ onEdited?: () => Promise<void> }) {
  const [edit, setEdit] = useState<"open" | "saved" | null>(null);
  const ref = useRef<HTMLDialogElement>(null);
  const { data, error, setError } = useLoad(() => api.document(doc.run_id, doc.id), [doc.id]);
  useEffect(() => { ref.current?.showModal(); }, []);
  const wrong = !!data?.issues.some((i) => i.severity === "error");
  async function approve() {
    try { await api.reviewDocument(doc.run_id, doc.id, "approve", "", wrong); await onEdited!(); ref.current?.close(); } catch (e) { setError((e as Error).message); }
  }
  return (
    <dialog ref={ref} className="library" aria-label={doc.title} onClose={onClose}>
      <div className="library__head">
        <div>
          <h1>{doc.title}</h1>
          <p className="muted small">Version {doc.version}, {STATUS_TEXT[doc.status].toLowerCase()}, {new Date(doc.created_at).toLocaleString()}{doc.workspace ? `, ${doc.workspace}` : ""}</p>
        </div>
        <div className="library__tools">
          {onEdited && data?.can_edit && <button type="button" className="primary" onClick={() => setEdit("open")}>Edit</button>}
          {onEdited && data?.can_approve && (data.origin === "human" || data.code === "IP") && data.status === "draft" && <button type="button" className="secondary" onClick={approve}>{wrong ? "Approve with the known errors" : "Approve"}</button>}
          <button type="button" className="secondary" onClick={() => saveAsHtml(doc).catch((e) => setError((e as Error).message))}>Download HTML</button>
          <a className="secondary btn-link" href={api.documentUrl(doc.run_id, doc.id)} download>Download Markdown</a>
          <button type="button" className="secondary" autoFocus onClick={() => ref.current?.close()}>Close</button>
        </div>
      </div>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {wrong && onEdited && <ul className="issues">{data!.issues.filter((i) => i.severity === "error").map((i, k) => <li key={k} className="issue issue--error">{i.message}</li>)}</ul>}
      {data ? <MarkdownView markdown={data.markdown} diagramBase={diagramBase(doc)} /> : !error && <p className="muted">Loading…</p>}
      {edit && onEdited && <DocumentEditor doc={doc} onSaved={async () => { setEdit("saved"); await onEdited(); }} onClose={() => { setEdit(null); if (edit === "saved") ref.current?.close(); }} />}
    </dialog>
  );
}
