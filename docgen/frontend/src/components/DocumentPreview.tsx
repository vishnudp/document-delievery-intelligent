import { useState } from "react";
import { api } from "../api";
import { downloadHtml } from "../markdown";
import type { LibraryDoc } from "../types";
import { STATUS_TEXT } from "../status";
import { DocumentEditor } from "./DocumentEditor";
import { MarkdownView } from "./MarkdownView";
import { useLoad } from "./useLoad";
import { CtaLabel, SidePanel } from "./FullScreen";
import { DiscussionLog, FROM_REQUIREMENTS } from "./DiscussionLog";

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
  const { data, error, setError } = useLoad(() => api.document(doc.run_id, doc.id), [doc.id]);
  const wrong = !!data?.issues.some((i) => i.severity === "error");
  async function approve() {
    try { await api.reviewDocument(doc.run_id, doc.id, "approve", "", wrong); await onEdited!(); onClose(); } catch (e) { setError((e as Error).message); }
  }
  return (
    <SidePanel title={doc.title} onClose={onClose}
      subtitle={`Version ${doc.version}, ${STATUS_TEXT[doc.status].toLowerCase()}, ${new Date(doc.created_at).toLocaleString()}${doc.workspace ? `, ${doc.workspace}` : ""}`}
      tools={<>
        {onEdited && data?.can_edit && <button type="button" className="primary" onClick={() => setEdit("open")}>Edit</button>}
        {onEdited && data?.can_approve && (data.origin === "human" || data.code === "IP") && data.status === "draft" && <button type="button" className="secondary" onClick={approve}>{wrong ? "Approve with the known errors" : "Approve"}</button>}
        <button type="button" className="cta-pill" onClick={() => saveAsHtml(doc).catch((e) => setError((e as Error).message))}><CtaLabel icon="download" text="HTML" /></button>
        <a className="cta-pill" href={api.documentUrl(doc.run_id, doc.id)} download aria-label="Download Markdown"><CtaLabel icon="download" text="Markdown" /></a>
      </>}>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {wrong && onEdited && <ul className="issues">{data!.issues.filter((i) => i.severity === "error").map((i, k) => <li key={k} className="issue issue--error">{i.message}</li>)}</ul>}
      {data && FROM_REQUIREMENTS.includes(data.code) && <DiscussionLog runId={doc.run_id} featureId={data.feature_id} />}
      {data ? <MarkdownView markdown={data.markdown} diagramBase={diagramBase(doc)} /> : !error && <p className="muted">Loading…</p>}
      {edit && onEdited && <DocumentEditor doc={doc} onSaved={async () => { setEdit("saved"); await onEdited(); }} onClose={() => { setEdit(null); if (edit === "saved") onClose(); }} />}
    </SidePanel>
  );
}
