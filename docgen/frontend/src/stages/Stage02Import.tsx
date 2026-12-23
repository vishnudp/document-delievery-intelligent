import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { EntriesTable } from "../components/EntriesTable";
import { FeatureChecklist } from "../components/FeatureChecklist";
import { ReadFromAll, toolsOf } from "../components/ReadFrom";
import { ProgressPanel } from "../components/ProgressPanel";
import { StepLine, Waiting } from "../components/StageShell";
import { clearDraft, hasDraft, useDraft } from "../draft";
import type {
  BrowseItem, BrowseResult, ImportBatch, ImportBatchSummary, ImportPreview, ImportStats, StageDef, StageEvent,
  StageRun, Workspace,
} from "../types";

const EXAMPLE = `Event Hub
AI Tutor
KB-9854
https://karmayogibharat.atlassian.net/browse/KB-12640
Samuhik Charcha (KB-14834)`;

interface Props {
  def: StageDef;
  runId: string;
  workspace: Workspace;
  /** Every quarter known to the app, to point out the ones this workspace leaves out. */
  allReleases: string[];
  onWorkspaceChanged: () => Promise<void>;
  stage: StageRun | undefined;
  events: StageEvent[];
  onChanged: () => Promise<void>;
  onContinue: () => void;
  onWithoutJira: () => void;
  waitsFor?: StageDef;
  onGoto: (n: number) => void;
}

export function Stage02Import(props: Props) {
  const { stage } = props;
  const status = stage?.status ?? "locked";
  return (
    <section className="panel panel--full">
      <header className="panel__head">
        <StepLine no={2} />
        <h1>Import features</h1>
        <p className="lede">
          Tick features from your quarters, paste a list, or do both: duplicates are merged. Nothing you paste is
          dropped: lines that are not features stay listed with the reason.
        </p>
        {status !== "completed" && <p className="small">No Jira ticket, for example for a system diagram?{" "}
          <button type="button" className="link" onClick={props.onWithoutJira}>Create documents without Jira</button></p>}
      </header>
      {status === "locked" && (
        <>
          <Waiting title="You can look at the form. It can be used after the readiness check in step 1 has passed." no={1} onOpen={() => props.onGoto(1)} />
          <fieldset className="bare" disabled><ImportForm {...props} /></fieldset>
        </>
      )}
      {status === "running" && <ProgressPanel stage={stage} events={props.events} openLog />}
      {status === "completed" && <Results {...props} />}
      {(status === "ready" || status === "failed" || status === "stale") && <ImportForm {...props} />}
    </section>
  );
}

/* ================================================================ summary */

function plural(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

function Summary({ s }: { s: ImportStats }) {
  return (
    <div className="summary">
      <p>
        Read {plural(s.lines_read, "line")}{s.from_browse ? ` and ${plural(s.from_browse, "Jira pick")}` : ""}
        {s.layout && s.layout !== "list" ? ` as a ${s.layout}` : ""}. Found{" "}
        <strong>{plural(s.features, "feature")}</strong>
        {s.features > 0 && <>: {s.with_jira_key} with a Jira key, {s.name_only} by name only</>}.
        {s.duplicates_merged > 0 && <> Merged {plural(s.duplicates_merged, "duplicate")}.</>}
      </p>
      <ul className="summary__flags">
        {s.needs_review > 0 && <li className="flag flag--review">{plural(s.needs_review, "entry", "entries")} to review in step 3</li>}
        {s.not_a_feature > 0 && <li className="flag flag--skip">{plural(s.not_a_feature, "line")} not a feature</li>}
        {s.similarity_checked === false && <li className="flag">Similar-name check runs when you save (list too long to preview)</li>}
      </ul>
    </div>
  );
}

/* ================================================================ form */

/** Quarters left out of the workspace, each with a button that adds it. */
function MissingQuarters({ workspace, missing, onAdded }: { workspace: Workspace; missing: string[]; onAdded: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!missing.length) return null;
  async function add(q: string) {
    setBusy(true);
    setError(null);
    try { await api.setReleases(workspace.id, [...workspace.releases, q]); await onAdded(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <div className="row-actions">
      <span className="muted">Not in this project, so not listed:</span>
      {missing.map((q) => <button key={q} type="button" className="link" disabled={busy} onClick={() => add(q)}>Add {q}</button>)}
      {error && <span className="bad small">{error}</span>}
    </div>
  );
}

function ImportForm({ runId, workspace, allReleases, onWorkspaceChanged, stage, events, onChanged }: Props) {
  const draft = `import-${runId}`;
  const [name, setName] = useDraft(draft, "name", () => `Import ${new Date().toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}`);
  const [text, setText] = useDraft(draft, "text", "");
  const [splitCommas, setSplitCommas] = useDraft(draft, "splitCommas", true);
  const [picks, setPicks] = useDraft<BrowseItem[]>(draft, "picks", []);
  const [filesOnly, setFilesOnly] = useDraft(draft, "filesOnly", false);
  const tools = toolsOf(workspace.enabled_integrations);
  const jiraOn = workspace.enabled_integrations.includes("jira");
  const [saved, setSaved] = useState<ImportBatchSummary[]>([]);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [fileNote, setFileNote] = useState<string | null>(null);
  const lastBatchId = (stage?.inputs?.batch_id ?? stage?.output?.batch_id) as string | undefined;
  const failed = stage?.status === "failed";

  useEffect(() => {
    api.listImports(workspace.id).then((l) => setSaved(l.filter((b) => b.status !== "processing"))).catch(() => setSaved([]));
  }, [workspace.id]);

  // Coming back to this step (retry or edit): start from the last list, unless it was already being edited here.
  useEffect(() => {
    if (lastBatchId && !hasDraft(draft, "text") && !hasDraft(draft, "picks")) api.getImport(lastBatchId).then(loadBatch).catch(() => undefined);
  }, [lastBatchId]);

  function loadBatch(b: ImportBatch) {
    setName(b.name);
    setText(b.raw_text);
    setPicks(b.browse_items);
    setSplitCommas(b.options.split_commas ?? true);
    setFilesOnly(b.options.files_only ?? false);
  }

  // Live preview, debounced; stale requests are cancelled.
  useEffect(() => {
    if (!text.trim() && picks.length === 0) {
      setPreview(null);
      setPreviewError(null);
      return;
    }
    const ctl = new AbortController();
    const t = window.setTimeout(async () => {
      setPreviewing(true);
      try {
        setPreview(await api.previewImport(runId, { text, browse_items: picks, split_commas: splitCommas }, ctl.signal));
        setPreviewError(null);
      } catch (e) {
        if ((e as Error).name !== "AbortError") setPreviewError((e as Error).message);
      } finally {
        if (!ctl.signal.aborted) setPreviewing(false);
      }
    }, 400);
    return () => { ctl.abort(); window.clearTimeout(t); };
  }, [runId, text, picks, splitCommas]);

  async function onFile(f: File | undefined) {
    if (!f) return;
    const content = await f.text();
    setText((t) => (t.trim() ? `${t.replace(/\s+$/, "")}\n${content}` : content));
    setFileNote(`Added ${plural(content.split(/\r?\n/).filter((l) => l.trim()).length, "line")} from ${f.name}.`);
  }

  async function save() {
    setSaveError(null);
    if (!name.trim()) return setSaveError("Give this import a name so you can find it again.");
    if (!preview || preview.stats.features === 0) return setSaveError("Add at least one feature name, Jira key or Jira link.");
    setSaving(true);
    try {
      await api.createImport(runId, { name: name.trim(), text, browse_items: picks, split_commas: splitCommas, files_only: filesOnly });
      clearDraft(draft);
      await onChanged();
    } catch (e) {
      setSaveError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function retrySame() {
    if (!lastBatchId) return;
    setSaving(true);
    try {
      await api.startStage(runId, 2, null, { batch_id: lastBatchId });
      await onChanged();
    } catch (e) {
      setSaveError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      {failed && (
        <>
          <ProgressPanel stage={stage} events={events} openLog />
          <div className="notice notice--error" role="alert">
            <p>{stage?.error}</p>
            {lastBatchId && <p className="small">Your list is saved. Fix it below, or retry it unchanged.</p>}
          </div>
        </>
      )}

      <div className="field">
        <label htmlFor="imp-name">Import name</label>
        <input id="imp-name" value={name} onChange={(e) => setName(e.target.value)} />
      </div>

      <section className="import-block">
        <h2>Features in {workspace.releases.length === 1 ? workspace.releases[0] : `your ${workspace.releases.length} quarters`}</h2>
        {jiraOn ? (
          <>
            <MissingQuarters workspace={workspace} missing={allReleases.filter((r) => !workspace.releases.includes(r))} onAdded={onWorkspaceChanged} />
            <FeatureChecklist key={workspace.releases.join()} runId={runId} picks={picks} setPicks={setPicks} />
            <details className="advanced">
              <summary>Search all of Jira (features without a quarter)</summary>
              <JiraPicker runId={runId} releases={workspace.releases} picks={picks} setPicks={setPicks} />
            </details>
          </>
        ) : <p className="muted small">Jira is switched off for this project, so features cannot be listed. Paste them below.</p>}
      </section>

      <div className="import-grid">
        <div className="import-input">
          <section className="import-block">
            <h2>Bulk import</h2>
              <label htmlFor="imp-text" className="sr-only">Features</label>
              <textarea id="imp-text" className="paste" rows={8} value={text} spellCheck={false}
                placeholder={`One per line, for example:\n\n${EXAMPLE}`}
                onChange={(e) => { setText(e.target.value); setFileNote(null); }} />
              <div className="paste__tools">
                <label className="check">
                  <input type="checkbox" checked={splitCommas} onChange={(e) => setSplitCommas(e.target.checked)} />
                  <span>Commas and semicolons separate features</span>
                </label>
                <label className="file-btn">
                  <input type="file" accept=".txt,.csv,.tsv,text/plain,text/csv" onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = ""; }} />
                  Add from a file
                </label>
                {saved.length > 0 && (
                  <label className="reuse">
                    <span className="sr-only">Reuse a saved import</span>
                    <select value="" onChange={(e) => e.target.value && api.getImport(e.target.value).then(loadBatch)}>
                      <option value="">Reuse a saved import…</option>
                      {saved.map((b) => (
                        <option key={b.id} value={b.id}>
                          {b.name} ({"features" in b.stats ? `${b.stats.features} features` : b.status})
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </div>
              {fileNote && <p className="muted small">{fileNote}</p>}
              <p className="muted small">Tables pasted from a spreadsheet work too. A header row such as “Feature, Jira” tells which column is which.</p>
          </section>
        </div>

        <div className="import-preview" aria-live="polite">
          <div className="preview__head">
            <h2>Preview</h2>
            {previewing && <span className="muted small"><span className="spinner" aria-hidden="true" /> Updating</span>}
          </div>
          {previewError && <div className="notice notice--error">{previewError}</div>}
          {!preview && !previewError && (
            <p className="muted">As you tick or paste, each entry is checked here: duplicates merged, Jira links read, anything that is not a feature explained.</p>
          )}
          {preview && <Summary s={preview.stats} />}
        </div>
      </div>

      {preview && preview.entries.length > 0 && <EntriesTable entries={preview.entries} limit={200} />}

      <fieldset className="read-choice">
        <legend>Where do the documents of these features come from?</legend>
        <label className="check"><input type="radio" name="read-from" checked={!filesOnly} onChange={() => setFilesOnly(false)} /><span>{tools || "Jira and Confluence"}{!tools && <span className="muted small"> (switched off in the project settings)</span>}</span></label>
        <label className="check"><input type="radio" name="read-from" checked={filesOnly} onChange={() => setFilesOnly(true)} /><span>Files that you upload, for all features <span className="muted small">Jira and Confluence are not read</span></span></label>
        <p className="small muted">Different for some features? Save first, then choose for each one in the list. A feature that used files only before starts that way again. You upload the files in step 3.</p>
      </fieldset>

      {saveError && <div className="notice notice--error" role="alert">{saveError}</div>}
      <div className="actions">
        <button type="button" className="primary" onClick={save} disabled={saving || !preview || preview.stats.features === 0}>
          {saving ? "Saving…" : preview ? `Save import of ${plural(preview.stats.features, "feature")}` : "Save import"}
        </button>
        {failed && lastBatchId && (
          <button type="button" className="secondary" onClick={retrySame} disabled={saving}>Retry with the saved list</button>
        )}
      </div>
    </>
  );
}

/* ================================================================ jira picker */

function JiraPicker({ runId, releases, picks, setPicks }: {
  runId: string; releases: string[]; picks: BrowseItem[]; setPicks: (fn: (p: BrowseItem[]) => BrowseItem[]) => void;
}) {
  const [q, setQ] = useState("");
  const [release, setRelease] = useState("");
  const [result, setResult] = useState<BrowseResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const picked = useMemo(() => new Set(picks.map((p) => p.key)), [picks]);
  const first = useRef(true);

  async function search() {
    setLoading(true);
    setError(null);
    try {
      setResult(await api.browseJira(runId, q, release));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (first.current) { first.current = false; search(); }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const toggle = (item: BrowseItem) =>
    setPicks((p) => (p.some((x) => x.key === item.key) ? p.filter((x) => x.key !== item.key) : [...p, { key: item.key, summary: item.summary }]));
  const items = result?.items ?? [];
  const allPicked = items.length > 0 && items.every((i) => picked.has(i.key));

  return (
    <div role="tabpanel" className="picker">
      <form className="picker__search" onSubmit={(e) => { e.preventDefault(); search(); }}>
        <label className="sr-only" htmlFor="jq">Search Jira</label>
        <input id="jq" placeholder="Search feature titles" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="sr-only" htmlFor="jr">Release</label>
        <select id="jr" value={release} onChange={(e) => setRelease(e.target.value)}>
          <option value="">All releases</option>
          {releases.map((r) => <option key={r} value={r}>{r}</option>)}
        </select>
        <button type="submit" className="secondary" disabled={loading}>{loading ? "Searching…" : "Search"}</button>
      </form>
      {result?.mock && (
        <p className="notice notice--mock small">
          Jira is using a mock adapter, so these are sample features with MOCK keys. Add Jira credentials on the server to see real issues.
        </p>
      )}
      {error && <div className="notice notice--error">{error}</div>}
      {items.length > 0 && (
        <>
          <div className="row-actions">
            <button type="button" className="link" onClick={() =>
              setPicks((p) => allPicked ? p.filter((x) => !items.some((i) => i.key === x.key))
                : [...p, ...items.filter((i) => !picked.has(i.key)).map((i) => ({ key: i.key, summary: i.summary }))])}>
              {allPicked ? "Unselect these results" : "Select all results"}
            </button>
            <span className="muted">{picks.length} picked in total</span>
          </div>
          <ul className="picker__list">
            {items.map((i) => (
              <li key={i.key}>
                <label className="check">
                  <input type="checkbox" checked={picked.has(i.key)} onChange={() => toggle(i)} />
                  <span><strong>{i.key}</strong> {i.summary}</span>
                </label>
                <span className="muted small">{[i.type, i.status, i.fix_versions.join(", ")].filter(Boolean).join(", ")}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {result && items.length === 0 && <p className="muted">No issues match. Try a shorter search or another release.</p>}
      {result && <p className="muted small">Query: <code>{result.jql}</code></p>}
    </div>
  );
}

/* ================================================================ results */

function Results({ runId, workspace, stage, events, onChanged, onContinue }: Props) {
  const batchId = stage?.output?.batch_id as string | undefined;
  const [batch, setBatch] = useState<ImportBatch | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (batchId) api.getImport(batchId).then(setBatch).catch((e) => setError((e as Error).message));
  }, [batchId]);

  async function toggle(ids: string[], included: boolean) {
    if (!batch) return;
    setBusy(true);
    setError(null);
    try {
      await api.toggleEntries(batch.id, ids, included);
      const set = new Set(ids);
      setBatch({ ...batch, entries: batch.entries.map((e) => (set.has(e.id) ? { ...e, included } : e)) });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function readFrom(ids: string[], filesOnly: boolean) {
    if (!batch || !ids.length) return;
    setBusy(true);
    setError(null);
    try {
      await api.setEntriesFilesOnly(batch.id, ids, filesOnly);
      const set = new Set(ids);
      setBatch({ ...batch, entries: batch.entries.map((e) => (e.id && set.has(e.id) ? { ...e, files_only: filesOnly } : e)) });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function edit() {
    setBusy(true);
    try {
      await api.reopenStage(runId, 2);
      await onChanged();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  const tools = toolsOf(workspace.enabled_integrations);
  const real = batch?.entries.filter((e) => e.id && e.status !== "not_a_feature") ?? [];
  const included = batch?.entries.filter((e) => e.included).length ?? 0;

  return (
    <>
      <ProgressPanel stage={stage} events={events} openLog={false} />
      {batch && (
        <div className="results-head">
          <h2>{batch.name}</h2>
          <Summary s={batch.stats as ImportStats} />
        </div>
      )}
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {batch && (
        <>
          <p className="muted small">Untick anything you do not want in this run. Excluded features stay in the saved import.</p>
          <ReadFromAll total={real.length} files={real.filter((e) => e.files_only).length} tools={tools} busy={busy} onAll={(v) => readFrom(real.map((e) => e.id!), v)} />
          <EntriesTable entries={batch.entries} onToggle={toggle} readFrom={{ tools, onChange: readFrom }} busy={busy} />
        </>
      )}
      <div className="actions">
        <button type="button" className="primary" onClick={onContinue} disabled={busy || included === 0}>
          Continue to step 3 with {plural(included, "feature")}
        </button>
        <button type="button" className="secondary" onClick={edit} disabled={busy}>Edit this import</button>
      </div>
    </>
  );
}
