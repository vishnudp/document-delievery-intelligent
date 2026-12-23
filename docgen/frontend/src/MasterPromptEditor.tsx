import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { FeatureDocPrompt, FeatureMaster } from "./components/FeaturePrompts";
import { PromptFields } from "./components/PromptFields";
import { useLoad } from "./components/useLoad";

type Sections = Record<string, Record<string, string>>;

/** The prompts of the project, or of one of its features with the name and Jira issues filled in. */
export function MasterPromptEditor({ projectId }: { projectId: string }) {
  const { data } = useLoad(async () => (await api.masterFeatures(projectId)).features, [projectId]);
  const [picked, setPicked] = useState<string | null>(null);
  const dirty = useRef(false);
  const onDirty = useCallback((d: boolean) => { dirty.current = d; }, []);
  if (!data) return <p className="muted">Loading…</p>;
  const features = [...data].sort((a, b) => a.name.localeCompare(b.name));
  // the feature worked on last comes first, so the prompt shows a real name straight away
  const id = picked ?? [...data].sort((a, b) => (b.latest_at ?? "").localeCompare(a.latest_at ?? "")).find((f) => f.latest_at)?.id ?? "";
  const choose = (next: string) => { if (!dirty.current || window.confirm("The changes are not saved. Leave them?")) setPicked(next); };
  return (
    <>
      <p className="muted">These instructions are sent with every document, to Rovo and to your own models. The master prompt is one text for all features. The name of
        the feature, its Jira issues and the platform are filled in for each one.</p>
      <div className="prompt__for">
        <label htmlFor="prompt-for">Show and change it for</label>
        <select id="prompt-for" value={id} onChange={(e) => choose(e.target.value)}>
          <option value="">Every feature (with placeholders)</option>
          {features.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
        </select>
      </div>
      {id ? <OneFeature key={id} id={id} onDirty={onDirty} /> : <EveryFeature projectId={projectId} onDirty={onDirty} />}
    </>
  );
}

function OneFeature({ id, onDirty }: { id: string; onDirty: (d: boolean) => void }) {
  const { data, error, reload } = useLoad(() => api.featurePrompts(id), [id]);
  if (error) return <div className="notice notice--error" role="alert">{error}</div>;
  if (!data) return <p className="muted">Loading…</p>;
  return (
    <div className="settings__form">
      <FeatureMaster featureId={id} data={data} onSaved={() => void reload()} onDirty={onDirty} />
      <h2 className="settings__h">Prompt of each document for {data.feature}</h2>
      <p className="small muted">What every section should say. Changes are for this feature only, and each document is saved on its own.</p>
      <ul className="prompt__docs">
        {data.documents.map((d) => (
          <li key={d.doc_key}><details>
            <summary>{d.title}{(d.extra || d.sections.some((s) => s.own)) && <span className="pill">changed</span>}</summary>
            <FeatureDocPrompt featureId={id} doc={d} onSaved={() => void reload()} />
          </details></li>
        ))}
      </ul>
    </div>
  );
}

/** The writing instructions behind every document of the project, with one optional addition per document. */
function EveryFeature({ projectId, onDirty }: { projectId: string; onDirty: (d: boolean) => void }) {
  const { data, error, reload } = useLoad(() => api.masterPrompt(projectId), [projectId]);
  const [text, setText] = useState("");
  const [docs, setDocs] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [secs, setSecs] = useState<Sections>({});
  const open = useRef(false);
  useEffect(() => { onDirty(open.current); });
  useEffect(() => () => onDirty(false), [onDirty]);
  const load = (t: string, d: Record<string, string>, s: Sections) => { setText(t); setDocs(d); setSecs(s); };
  useEffect(() => { if (data) load(data.text, data.documents, data.sections); }, [data]);
  if (error) return <div className="notice notice--error" role="alert">{error}</div>;
  if (!data) return <p className="muted">Loading…</p>;

  const clean = (d: Record<string, string>) => JSON.stringify(Object.entries(d).filter(([, v]) => v.trim()).sort());
  /** Only what differs from the default texts, so an unchanged text follows later versions of the app. */
  const changed = (all: Sections): Sections => Object.fromEntries(data.document_types.flatMap((t) => {
    const mine = t.sections.filter((s) => all[t.key]?.[s.key]?.trim() && all[t.key][s.key].trim() !== s.guidance).map((s) => [s.key, all[t.key][s.key].trim()]);
    return mine.length ? [[t.key, Object.fromEntries(mine)]] : [];
  }));
  const dirty = text.trim() !== data.text || JSON.stringify(changed(secs)) !== JSON.stringify(changed(data.sections)) || clean(docs) !== clean(data.documents);
  open.current = dirty;
  async function save() {
    setBusy(true);
    setProblem(null);
    setNote(null);
    try {
      const saved = await api.saveMasterPrompt(projectId, text, docs, changed(secs));
      await reload();
      setNote(`Saved as version ${saved.version}. Documents written from now on use it.`);
    } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <form className="settings__form prompt" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <p className="small muted">Tables marked as data, API lists and the list of Jira issues are built from data and do not use the prompts. A feature that has its own text keeps it.</p>
      <div className="own__head">
        <label htmlFor="prompt-text">Master prompt</label>
        <span className="small muted">{data.version ? `Version ${data.version}` : "Default text"}, {text.length} of {data.limit} characters</span>
      </div>
      <textarea id="prompt-text" rows={26} maxLength={data.limit} value={text} onChange={(e) => { setNote(null); setText(e.target.value); }} />
      <p className="field__hint">Filled in for each feature and document: <code>&lt;FeatureName&gt;</code>, <code>&lt;JiraIssues&gt;</code> (its Epics and other issues, one
        line each with title, type and status), <code>&lt;JiraKeys&gt;</code> (only the keys), <code>&lt;Platform&gt;</code>, <code>&lt;DocumentName&gt;</code> and <code>&lt;Audience&gt;</code> (the
        readers of the document). Choose a feature above to see the result.</p>
      <div className="row-actions">
        {text.trim() !== data.default && <button type="button" className="link" onClick={() => setText(data.default)}>Back to the default text</button>}
      </div>

      <h2 className="settings__h">Prompt of each document</h2>
      <p className="small muted">What every section should say. The default texts are filled in; change the ones you want to be different.</p>
      <ul className="prompt__docs">
        {data.document_types.map((t) => (
          <li key={t.key}>
            <details>
              <summary>{t.title}{(docs[t.key]?.trim() || changed(secs)[t.key]) && <span className="pill">changed</span>}</summary>
              <PromptFields id={`prompt-${t.key}`} title={t.title} sections={t.sections} own={secs[t.key] ?? {}}
                onOwn={(k, v) => { setNote(null); setSecs((s) => ({ ...s, [t.key]: { ...s[t.key], [k]: v } })); }}
                extra={docs[t.key] ?? ""} onExtra={(v) => { setNote(null); setDocs((d) => ({ ...d, [t.key]: v })); }} />
            </details>
          </li>
        ))}
      </ul>

      <details className="prompt__fixed">
        <summary>Rules that always stay around your text</summary>
        <p className="small muted">They keep the model from inventing facts, and the app checks every answer against them. They cannot be changed here.</p>
        <pre className="md-source">{data.fixed.before}</pre>
        <p className="small"><strong>Your master prompt goes here.</strong></p>
        <pre className="md-source">{data.fixed.after}</pre>
      </details>

      <div className="settings__save">
        <button type="submit" className="primary" disabled={busy || !dirty || text.trim().length < 10}>{busy ? "Saving…" : "Save master prompt"}</button>
        <span className="small muted" role="status">{note ?? (dirty ? "Not saved yet." : "")}</span>
        {problem && <p className="field__error" role="alert">{problem}</p>}
      </div>
      <p className="small muted">Existing documents are kept. To rewrite one, open the feature, tick the document and press Write.</p>

      {data.history.length > 0 && (
        <>
          <h2 className="settings__h">Versions</h2>
          <ul className="prompt__history">
            {data.history.map((h) => (
              <li key={h.version}>
                <span><strong>Version {h.version}</strong>{h.version === data.version && <span className="pill">in use</span>} <span className="small muted">{h.created_by}, {new Date(h.created_at).toLocaleString()}</span></span>
                <span className="small muted prompt__peek">{h.text}</span>
                {h.version !== data.version && <button type="button" className="link" onClick={() => { load(h.text, h.documents, h.sections); setNote(`Version ${h.version} is in the editor. Save to use it again.`); window.scrollTo({ top: 0 }); }}>Load</button>}
              </li>
            ))}
          </ul>
        </>
      )}
    </form>
  );
}
