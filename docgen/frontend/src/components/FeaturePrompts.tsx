import { useEffect, useState } from "react";
import { api } from "../api";
import { PromptFields } from "./PromptFields";
import type { FeaturePrompts } from "../types";

type Doc = FeaturePrompts["documents"][number];
const message = (e: unknown) => (e as Error).message;

/** The master prompt of one feature, with its name and its Jira issues filled in. Changes here are for this feature only. */
export function FeatureMaster({ featureId, data, onSaved, onDirty }: {
  featureId: string; data: FeaturePrompts; onSaved: (d: FeaturePrompts) => void; onDirty?: (dirty: boolean) => void;
}) {
  const { master } = data;
  const [text, setText] = useState(master.own ?? master.default);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const dirty = text.trim() !== (master.own ?? master.default).trim();
  useEffect(() => { onDirty?.(dirty); }, [dirty]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => onDirty?.(false), []); // eslint-disable-line react-hooks/exhaustive-deps
  async function save(value: string) {
    setBusy(true);
    setProblem(null);
    try {
      const d = await api.saveFeatureMaster(featureId, value);
      onSaved(d);
      setText(d.master.own ?? d.master.default);
      setNote(d.master.own ? `Saved for ${d.feature}. Its documents use it when they are written next.` : `${d.feature} uses the master prompt of the project.`);
    } catch (e) { setProblem(message(e)); } finally { setBusy(false); }
  }
  return (
    <form className="prompt" onSubmit={(e) => { e.preventDefault(); void save(text); }}>
      <div className="own__head">
        <label htmlFor={`master-${featureId}`}>Master prompt for {data.feature}{master.own && <span className="pill">own text</span>}</label>
        <span className="small muted">{text.length} of {master.limit} characters</span>
      </div>
      <textarea id={`master-${featureId}`} rows={24} maxLength={master.limit} value={text} onChange={(e) => { setNote(""); setText(e.target.value); }} />
      <p className="field__hint">The name, the platform and the Jira issues of this feature are filled in. <code>&lt;DocumentName&gt;</code> and <code>&lt;Audience&gt;</code> stay
        open, because they differ from document to document. {master.own
          ? "This feature has its own text, so later changes to the project's master prompt or to its Jira issues do not reach it."
          : "Without a change here it follows the master prompt of the project and the Jira issues of the feature."}</p>
      <div className="settings__save">
        <button type="submit" className="primary" disabled={busy || !dirty || text.trim().length < 10}>{busy ? "Saving…" : `Save for ${data.feature}`}</button>
        {master.own && <button type="button" className="link" disabled={busy} onClick={() => save("")}>Use the project's master prompt again</button>}
        <span className="small muted" role="status">{note || (dirty ? "Not saved yet." : "")}</span>
        {problem && <p className="field__error" role="alert">{problem}</p>}
      </div>
    </form>
  );
}

/** What each section of one document should say, for one feature. */
export function FeatureDocPrompt({ featureId, doc, onSaved }: { featureId: string; doc: Doc; onSaved: (d: FeaturePrompts) => void }) {
  const saved = () => Object.fromEntries(doc.sections.filter((s) => s.own).map((s) => [s.key, s.own!]));
  const [own, setOwn] = useState<Record<string, string>>(saved);
  const [extra, setExtra] = useState(doc.extra);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const changed = !!doc.extra || doc.sections.some((s) => s.own);
  async function save(reset = false) {
    setBusy(true);
    setProblem(null);
    try {
      const d = await api.saveFeaturePrompt(featureId, doc.doc_key, reset ? { extra: "", sections: {} } : { extra, sections: own });
      if (reset) { setOwn({}); setExtra(""); }
      setNote(reset ? "The defaults are used again." : "Saved. Used when the document is written next.");
      onSaved(d);
    } catch (e) { setProblem(message(e)); } finally { setBusy(false); }
  }
  return (
    <form onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <PromptFields id={`fp-${doc.code}`} title={doc.title} sections={doc.sections.map((s) => ({ ...s, guidance: s.default }))}
        own={own} onOwn={(k, v) => { setNote(""); setOwn((o) => ({ ...o, [k]: v })); }} extra={extra} onExtra={(v) => { setNote(""); setExtra(v); }} />
      {doc.project_extra && <p className="small muted">Also sent, from the project: {doc.project_extra}</p>}
      <div className="actions">
        <button type="submit" className="primary" disabled={busy}>{busy ? "Saving…" : "Save prompt"}</button>
        {changed && <button type="button" className="link" disabled={busy} onClick={() => save(true)}>Use the defaults for everything</button>}
        <span className="small muted" role="status">{note}</span>
      </div>
      {problem && <p className="field__error" role="alert">{problem}</p>}
    </form>
  );
}
