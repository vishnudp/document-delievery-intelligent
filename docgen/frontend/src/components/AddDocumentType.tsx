import { useId, useState } from "react";
import { api } from "../api";

const EMPTY = { title: "", guidance: "" };

/** Add a document type while choosing documents, for every feature or (with `feature`) for one.
 * The sections tell the generator what to write. */
export function AddDocumentType({ runId, feature, onAdded }: { runId: string; feature?: { id: string; label: string }; onAdded: () => Promise<void> }) {
  const uid = useId();
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [audience, setAudience] = useState("");
  const [needsCode, setNeedsCode] = useState(false);
  const [select, setSelect] = useState(true);
  const [sections, setSections] = useState([EMPTY]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const edit = (i: number, part: Partial<typeof EMPTY>) => setSections((s) => s.map((x, k) => (k === i ? { ...x, ...part } : x)));
  const ready = title.trim().length >= 3 && sections.every((s) => s.title.trim().length >= 2 && s.guidance.trim().length >= 5);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await api.addDocumentType(runId, {
        title: title.trim(), needs_code: needsCode, select, ...(feature ? { feature_id: feature.id } : {}), ...(audience.trim() ? { audience: audience.trim() } : {}),
        sections: sections.map((s) => ({ title: s.title.trim(), guidance: s.guidance.trim() })),
      });
      setTitle(""); setAudience(""); setNeedsCode(false); setSections([EMPTY]); setOpen(false);
      await onAdded();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!open) return <button type="button" className={feature ? "link" : "secondary add-type"} onClick={() => setOpen(true)}>{feature ? "Add a document type for this feature" : "Add a document type for every feature"}</button>;
  return (
    <form className="card add-type" onSubmit={(e) => { e.preventDefault(); save(); }}>
      <h2>{feature ? `Add a document type for ${feature.label}` : "Add a document type"}</h2>
      <p className="small muted">It is written like the other documents: only from approved evidence, with citations. {feature ? "It is selected for this feature only; other features can use it too, when you add it there." : "It stays available in this workspace."}</p>
      <div className="field">
        <label htmlFor={`${uid}-title`}>Title</label>
        <input id={`${uid}-title`} autoFocus maxLength={80} placeholder="Release notes" value={title} onChange={(e) => setTitle(e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor={`${uid}-audience`}>Who reads it</label>
        <input id={`${uid}-audience`} maxLength={200} placeholder="product and engineering teams" value={audience} onChange={(e) => setAudience(e.target.value)} />
      </div>
      <h3>Sections</h3>
      {sections.map((s, i) => (
        <div key={i} className="add-type__section">
          <input aria-label={`Section ${i + 1} title`} maxLength={120} placeholder="Section title, for example What changed" value={s.title} onChange={(e) => edit(i, { title: e.target.value })} />
          <textarea aria-label={`What section ${i + 1} should contain`} rows={2} maxLength={2000} placeholder="What it should contain, for example: the new capabilities, one bullet each" value={s.guidance} onChange={(e) => edit(i, { guidance: e.target.value })} />
          {sections.length > 1 && <button type="button" className="link" onClick={() => setSections((x) => x.filter((_, k) => k !== i))}>Remove section</button>}
        </div>
      ))}
      {sections.length < 12 && <button type="button" className="link" onClick={() => setSections((s) => [...s, EMPTY])}>Add a section</button>}
      <div>
        <label className="check"><input type="checkbox" checked={needsCode} onChange={(e) => setNeedsCode(e.target.checked)} /><span>It also needs evidence from the code repositories</span></label>
      </div>
      {!feature && <div>
        <label className="check"><input type="checkbox" checked={select} onChange={(e) => setSelect(e.target.checked)} /><span>Select it for every feature in this run</span></label>
      </div>}
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      <div className="actions">
        <button type="submit" className="primary" disabled={busy || !ready}>{busy ? "Adding…" : "Add document type"}</button>
        <button type="button" className="link" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </form>
  );
}
