import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import { STATUS_TEXT } from "../status";
import { FeatureDocPrompt, FeatureMaster } from "./FeaturePrompts";
import { Regenerate } from "./Regenerate";
import { RovoNote } from "./RovoNote";
import { useLoad } from "./useLoad";
import type { WritePlan } from "../types";

type Row = WritePlan["documents"][number];

/** Every document type of one feature: write only the ones that are ticked, change their prompts, or bring one from Rovo Chat. */
export function WriteDocuments({ featureId, projectId, changed, version, onOpenRun }: {
  featureId: string; projectId: string; changed: () => Promise<void>; /** Changes when documents were added or deleted. */ version: string;
  onOpenRun: (runId: string, step: number) => Promise<void>;
}) {
  const { data, error, reload } = useLoad(() => api.writePlan(featureId), [featureId, version]);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [asking, setAsking] = useState(false);
  const [prompt, setPrompt] = useState<Row | "master" | null>(null);
  const [chat, setChat] = useState<Row | null>(null);
  const working = !!data?.busy_step;
  useEffect(() => {
    if (!working) return;
    const t = window.setInterval(async () => { await reload(); await changed(); }, 5000);
    return () => window.clearInterval(t);
  }, [working]); // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <div className="notice notice--error" role="alert">{error}</div>;
  if (!data) return null;
  const missing = data.documents.filter((d) => !d.latest);
  const chosen = data.documents.filter((d) => picked.has(d.code));
  const toggle = (c: string) => setPicked((p) => { const n = new Set(p); if (!n.delete(c)) n.add(c); return n; });
  return (
    <section className="write-docs" aria-label="Write single documents">
      <h3>Write single documents</h3>
      <p className="small muted">Tick the documents to write. Only these are written, each as a new version. All others stay as they are.
        {missing.length > 0 && data.run_id && ` Not created: ${missing.map((d) => d.title).join(", ")}.`}{" "}
        <button type="button" className="link" onClick={() => setPrompt("master")}>Master prompt of this feature</button></p>
      {data.why_not && <p className="notice small">{data.why_not}</p>}
      {working && data.run_id && <p className="notice small" role="status">Step {data.busy_step} is working on this feature's documents.{" "}
        <button type="button" className="link" onClick={() => onOpenRun(data.run_id!, data.busy_step!)}>Show progress</button></p>}
      <ul className="quick__docs write-docs__list">
        {data.documents.map((d) => (
          <li key={d.code}>
            <label className="check"><input type="checkbox" checked={picked.has(d.code)} disabled={!data.run_id || working} onChange={() => toggle(d.code)} />
              <span>{d.title} <span className={`small ${d.latest ? "muted" : "warn-text"}`}>{d.latest
                ? `version ${d.latest.version}, ${STATUS_TEXT[d.latest.status].toLowerCase()}${d.latest.models.length ? `, written by ${d.latest.models.join(", ")}` : ""}` : "not created"}</span></span></label>
            <span className="row-actions">
              {d.by_model && <button type="button" className="link" aria-label={`Prompt for ${d.title}`} onClick={() => setPrompt(d)}>Prompt{d.changed_prompt ? " (changed)" : ""}</button>}
              {d.by_model && <button type="button" className="link" aria-label={`Write ${d.title} with Rovo Chat`} onClick={() => setChat(d)}>Rovo Chat</button>}
            </span>
          </li>
        ))}
      </ul>
      {data.run_id && (
        <div className="actions">
          <button type="button" className="primary" disabled={working || !chosen.length} onClick={() => setAsking(true)}>
            {chosen.length === 1 ? `Write ${chosen[0].title}` : chosen.length ? `Write ${chosen.length} documents` : "Write selected"}</button>
          {missing.length > 0 && !working && <button type="button" className="link" onClick={() => setPicked(new Set(missing.map((d) => d.code)))}>Tick the {missing.length} not created</button>}
        </div>
      )}
      <RovoNote blocked={data.models.find((m) => m.alias === "rovo")?.blocked} writer={data.default_model} keys={data.jira_keys} projectId={projectId} />
      {asking && data.run_id && data.feature_id && (
        <Regenerate workspaceId={projectId} route={chosen.length === 1 ? `document:${chosen[0].doc_key}` : "long_document"}
          documents={chosen.map((d) => ({ id: d.code, code: d.code, title: d.title, version: d.latest?.version, master_id: featureId }))}
          title={chosen.length === 1 ? `${chosen[0].latest ? "Regenerate" : "Write"} ${chosen[0].title}?` : `Write ${chosen.length} documents?`} confirm={chosen.some((d) => d.latest) ? undefined : "Write"}
          check={(m, repos) => api.previewRun(data.run_id!, chosen.map((d) => ({ feature_id: data.feature_id!, code: d.code })), m, false, repos)}
          onStart={async (m, feedback, repos) => { await api.writeDocuments(featureId, chosen.map((d) => d.code), m, feedback, repos); setPicked(new Set()); await reload(); }}
          onSaved={async () => { await reload(); await changed(); }} onClose={() => setAsking(false)} />
      )}
      {prompt && <PromptDialog featureId={featureId} doc={prompt === "master" ? null : prompt} onClose={() => setPrompt(null)} onSaved={reload} />}
      {chat && <RovoChat featureId={featureId} doc={chat} onClose={() => setChat(null)} onSaved={async () => { await reload(); await changed(); }} />}
    </section>
  );
}

function Dialog({ title, children, onClose }: { title: string; children: (close: () => void) => ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  const close = () => ref.current?.close();
  return (
    <dialog ref={ref} className="library library--form" aria-label={title} onClose={onClose}>
      <div className="library__head"><h1>{title}</h1><div className="library__tools"><button type="button" className="secondary" onClick={close}>Close</button></div></div>
      {children(close)}
    </dialog>
  );
}

/** The prompts of this feature: its master prompt, or those of one document. */
function PromptDialog({ featureId, doc, onClose, onSaved }: { featureId: string; doc: Row | null; onClose: () => void; onSaved: () => Promise<unknown> }) {
  const { data, error, reload } = useLoad(() => api.featurePrompts(featureId), [featureId]);
  const d = doc && data?.documents.find((x) => x.code === doc.code);
  const saved = () => { void reload(); void onSaved(); };
  return (
    <Dialog title={doc ? `Prompt: ${doc.title}${data ? `, ${data.feature}` : ""}` : "Master prompt"} onClose={onClose}>
      {() => (
        <>
          {error && <div className="notice notice--error" role="alert">{error}</div>}
          {data && !doc && <FeatureMaster featureId={featureId} data={data} onSaved={saved} />}
          {d && <>
            <p className="small muted">What each section should say, for this feature only. Changes are used when the document is written next.</p>
            <FeatureDocPrompt featureId={featureId} doc={d} onSaved={saved} />
          </>}
        </>
      )}
    </Dialog>
  );
}

/** Rovo has no public address that this app could send a request to, so the person carries it over: copy, ask, paste. */
export function RovoChat({ featureId, doc, onClose, onSaved }: { featureId: string; doc: Pick<Row, "code" | "title">; onClose: () => void; onSaved: () => Promise<unknown> }) {
  const { data, error } = useLoad(() => api.rovoRequest(featureId, doc.code), [featureId, doc.code]);
  const [text, setText] = useState("");
  const [answer, setAnswer] = useState("");
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { if (data) setText(data.text); }, [data]);
  async function copy() {
    try { await navigator.clipboard.writeText(text); } catch { box.current?.select(); document.execCommand("copy"); }
    setCopied(true);
  }
  async function save(close: () => void) {
    setBusy(true);
    setProblem(null);
    try { await api.pasteDocument(featureId, doc.code, answer); await onSaved(); close(); } catch (e) { setProblem((e as Error).message); setBusy(false); }
  }
  return (
    <Dialog title={`${doc.title} with Rovo Chat`} onClose={onClose}>
      {(close) => (
        <>
          {error && <div className="notice notice--error" role="alert">{error}</div>}
          {data && (
            <ol className="rovo-steps">
              <li>
                <div className="own__head"><label htmlFor="rovo-text">Copy this request{data.jira_keys.length > 0 && ` (it names ${data.jira_keys.slice(0, 4).join(", ")}${data.jira_keys.length > 4 ? ` and ${data.jira_keys.length - 4} more` : ""})`}</label>
                  <button type="button" className="secondary" onClick={copy}>{copied ? "Copied" : "Copy"}</button></div>
                <textarea id="rovo-text" ref={box} rows={10} value={text} spellCheck={false} onChange={(e) => { setCopied(false); setText(e.target.value); }} />
              </li>
              <li><p>Open Jira or Confluence, start Rovo Chat there and paste it. {data.jira_url && <a href={data.jira_url} target="_blank" rel="noreferrer">Open Jira</a>}</p></li>
              <li>
                <label htmlFor="rovo-answer">Copy the answer of Rovo and paste it here</label>
                <textarea id="rovo-answer" rows={10} value={answer} spellCheck={false} placeholder="# …" onChange={(e) => setAnswer(e.target.value)} />
                <p className="small muted">It is saved as the next version of this document, as a draft. This app cannot check Rovo's statements against the approved sources, so read it in step 15.</p>
              </li>
            </ol>
          )}
          {problem && <div className="notice notice--error" role="alert">{problem}</div>}
          <div className="actions">
            <button type="button" className="primary" disabled={busy || !data?.can_save || answer.trim().length < 40} onClick={() => save(close)}>{busy ? "Saving…" : "Save as a new version"}</button>
            {data && !data.can_save && <span className="small muted">Finish steps 5 to 12 for this feature first, so the document has a run to belong to.</span>}
          </div>
        </>
      )}
    </Dialog>
  );
}
