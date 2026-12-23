import { useEffect, useRef, useState } from "react";
import type { AgainPreview } from "../types";
import { CodeChoice, reposOf } from "./CodeChoice";
import { ModelPicker, modelName, ROVO, useModels } from "./ModelPicker";
import { RovoChat } from "./WriteDocuments";

/** Asks before documents are written (again): what changed since they were written last, and so whether a model is called. Nothing starts before
 * the person agrees. Each document gets a new version; the earlier ones stay. */
export function Regenerate({ documents, workspaceId, route, title, confirm, check, whole, about, onStart, onSaved, onClose }: {
  documents: { id: string; title: string; version?: number; master_id?: string | null; code?: string }[]; workspaceId: string | null;
  /** The task whose model is used when nobody chooses. */ route: string;
  title?: string; confirm?: string; /** Asks the server what would happen. */ check: (model: string | null, repositories: string[] | null) => Promise<AgainPreview>;
  /** Step 13 as a whole: what is unchanged is kept, and nothing can be asked for. */ whole?: boolean; /** Filled in under "What should change". */ about?: string;
  onStart: (model: string | null, feedback: string, /** Chosen here; null: as last time. */ repositories: string[] | null) => Promise<unknown>; /** After an answer from Rovo Chat was saved. */ onSaved?: () => Promise<unknown>; onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [model, setModel] = useState("");
  const [feedback, setFeedback] = useState(about ?? "");
  const [ready, setReady] = useState(true);
  const [chat, setChat] = useState(false);
  const [plan, setPlan] = useState<AgainPreview | null>(null);
  const [code, setCode] = useState<AgainPreview["documents"]>([]);      // stays while another check is running
  const [repos, setRepos] = useState<Set<string> | null>(null);         // null: nobody changed the ticks
  const { byModel } = useModels(workspaceId, route);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  useEffect(() => { ref.current?.showModal(); cancel.current?.focus(); }, []);
  useEffect(() => {
    let old = false;
    setPlan(null);
    setError(null);
    if (!ready || repos?.size === 0) return;
    check(model || null, repos && [...repos]).then((p) => { if (!old) { setPlan(p); if (!code.length) setCode(p.documents); } }).catch((e) => { if (!old) setError((e as Error).message); });
    return () => { old = true; };
  }, [model, ready, repos]); // eslint-disable-line react-hooks/exhaustive-deps
  const one = documents.length === 1 ? documents[0] : null;
  async function go() {
    setBusy(true);
    setError(null);
    try { await onStart(model || null, feedback.trim(), repos && [...repos]); ref.current?.close(); } catch (e) { setError((e as Error).message); setBusy(false); }
  }
  const heading = title ?? (one ? `Regenerate ${one.title}?` : `Regenerate ${documents.length} documents?`);
  const asked = feedback.trim().length > 0;
  const choices = whole ? [] : reposOf(code);
  const using = code.filter((d) => d.repositories.length > 0);
  const differ = !repos && new Set(using.map((d) => d.repositories.filter((r) => r.used).map((r) => r.repo).join())).size > 1;
  const noCode = !whole && code.length > 0 && !choices.length && code.every((d) => !d.topic && d.by_model && !d.repositories.length && !d.unread.length);
  const called = (plan?.documents ?? []).filter((d) => d.by_model && !d.kept && (d.changes.length > 0 || asked));
  const saved = (plan?.documents ?? []).filter((d) => d.by_model && !d.kept && !d.changes.length && !asked);
  const writes = !!plan && plan.documents.some((d) => !d.kept);
  if (chat && one?.master_id && one.code) return <RovoChat featureId={one.master_id} doc={{ code: one.code, title: one.title }} onClose={onClose} onSaved={async () => onSaved?.()} />;
  return (
    <dialog ref={ref} className="confirm regenerate" aria-label={heading} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); void go(); }}>
        <h2>{heading}</h2>
        {plan ? <What plan={plan} called={called} saved={saved} asked={asked} /> : !error && ready && repos?.size !== 0 && <p className="small muted" role="status"><span className="spinner" aria-hidden="true" /> Checking what has changed since the last version…</p>}
        {!whole && <p className="small">{one?.version ? `It becomes version ${one.version + 1}, as a draft.` : "Each one gets a new version, as a draft."} Earlier versions stay, and an approved one stays readable until you approve the new one in step 15.</p>}
        {!byModel ? null
          : workspaceId ? !whole && <ModelPicker workspaceId={workspaceId} route={route} value={model} onChange={setModel} onReady={setReady} />
          : <p className="small muted">They belong to several projects, so each is written by the model that its project uses.</p>}
        {!ready && model === ROVO && onSaved && one?.master_id && one.code && <p className="small">Without installing anything: <button type="button" className="link" onClick={() => setChat(true)}>write it with Rovo Chat</button>. You copy the request into Rovo in Jira and paste the answer back.</p>}
        {choices.length > 0 && <CodeChoice repos={choices} unread={using[0]?.unread ?? []} differ={differ} value={repos ?? new Set(choices.filter((r) => r.used).map((r) => r.repo))} onChange={setRepos} />}
        {noCode && <p className="small muted">{code.length === 1 ? "This document is" : "These documents are"} written from requirements and source documents, not from code, so there are no repositories to choose.</p>}
        {byModel && !whole && <>
          <label htmlFor="again-what" className="gate__label">What should change (optional)</label>
          <textarea id="again-what" rows={3} maxLength={4000} value={feedback} onChange={(e) => setFeedback(e.target.value)} placeholder="For example: shorter sentences, and describe the approval steps in a table." />
        </>}
        {error && <p className="field__error" role="alert">{error}</p>}
        <div className="actions">
          <button type="submit" className="primary" disabled={busy || !ready || !plan || (!writes && !whole)}>{busy ? "Starting…" : confirm ?? (called.length ? "Regenerate with the model" : saved.length ? "Regenerate from the cache" : "Regenerate")}</button>
          <button type="button" ref={cancel} className="secondary" disabled={busy} onClick={() => ref.current?.close()}>Cancel</button>
        </div>
      </form>
    </dialog>
  );
}

function What({ plan, called, saved, asked }: { plan: AgainPreview; called: AgainPreview["documents"]; saved: AgainPreview["documents"]; asked: boolean }) {
  const all = plan.documents, only = all.length === 1 ? all[0] : null;
  const kept = all.filter((d) => d.kept), data = all.filter((d) => !d.by_model && !d.kept);
  const features = new Set(all.map((d) => d.feature)).size;
  const name = (d: AgainPreview["documents"][number]) => (features > 1 ? `${d.feature}: ${d.title}` : d.title);
  const names = (list: AgainPreview["documents"]) => list.map(name).join(", ");
  const n = (list: unknown[]) => `${list.length} document${list.length === 1 ? "" : "s"}`;
  const models = [...new Set(called.map((d) => modelName(d.model)))].filter(Boolean).join(", ");
  const first = called.length > 0 && called.every((d) => !d.written);
  const edited = saved.filter((d) => d.edited);
  return (
    <div className="again-what">
      {called.length > 0 && (
        <div className="notice notice--warn small">
          <p><strong>{only ? "A model will be called" : `A model will be called for ${n(called)}`}{models && ` (${models})`}.</strong> {asked ? "You wrote what should change." : only ? (first ? "" : "This has changed:") : ""}</p>
          {only ? only.changes.length > 0 && <ul>{only.changes.map((c) => <li key={c}>{c}</li>)}</ul>
            : <ul className="confirm__list">{called.map((d) => <li key={d.feature_id + d.code}>{name(d)}{d.changes.length > 0 && `: ${d.changes.join(" ")}`}</li>)}</ul>}
          {!first && !asked && <p>Sections whose request is still the same come from the cache.</p>}
        </div>
      )}
      {saved.length > 0 && (
        <div className="notice notice--ok small">
          <p><strong>{only ? "Nothing has changed, so no model is called." : `Nothing has changed for ${n(saved)}, so no model is called for ${saved.length === 1 ? "it" : "them"}.`}</strong>{" "}
            {only ? `The text of version ${only.written} is used again from the cache.` : `The saved text is used again: ${names(saved)}.`}</p>
          {edited.length > 0 && <p>{only ? `Version ${only.version} was edited by a person. The new version does not have these edits.` : `Edited by a person, and without these edits afterwards: ${names(edited)}.`}</p>}
          <p>For another text, choose another model or write what should change.</p>
        </div>
      )}
      {data.length > 0 && <p className="small muted">{only ? "This document is built from approved data. No model writes it." : `Built from approved data, without a model: ${names(data)}.`}</p>}
      {kept.length > 0 && <p className="small">{`${n(kept)} ${kept.length === 1 ? "stays" : "stay"} as ${kept.length === 1 ? "it is" : "they are"}: ${names(kept)}.`}</p>}
      {plan.skipped.length > 0 && <div className="notice notice--error small"><p>Cannot be written now:</p><ul>{plan.skipped.map((s, i) => <li key={i}>{s.title}: {s.why}</li>)}</ul></div>}
    </div>
  );
}
