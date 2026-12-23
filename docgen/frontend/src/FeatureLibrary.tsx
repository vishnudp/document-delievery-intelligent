import { DocsLink } from "./components/DocsLink";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { ConfirmDialog } from "./components/ConfirmDialog";
import { ConfluencePages } from "./components/ConfluencePages";
import { DocumentTable } from "./components/DocumentTable";
import { SiteVersions } from "./components/SiteVersions";
import { sortQuarters } from "./components/QuarterPicker";
import { usePaged } from "./components/Listing";
import { useLoad } from "./components/useLoad";
import { WriteDocuments } from "./components/WriteDocuments";
import { offers } from "./projectMenu";
import type { MasterFeature, Workspace } from "./types";

type Category = "" | MasterFeature["category"];
export const CATEGORIES: [Category, string][] = [["", "All"], ["product", "Product features"], ["other", "Others"]];

/** Features and documents of one project, or of all. Open at any time: it does not depend on a run's steps. */
export function FeatureLibrary({ projects, projectId, onProject, generating, selected, onSelect, onRun, onQuick }: {
  projects: Workspace[]; /** null: all projects. */ projectId: string | null; onProject: (id: string | null) => void;
  /** The open run is writing documents: keep the list current. */
  generating: boolean;
  selected: string | null; onSelect: (id: string | null) => void;
  onRun: (wsId: string, runId: string, step?: number) => Promise<void>;
  /** Create documents without Jira for a topic, or show the ones being created. */
  onQuick: (name: string, runId?: string, projectId?: string) => void;
}) {
  const project = projects.find((p) => p.id === projectId) ?? null;
  const quick = useLoad(() => api.quickRuns(projectId!), [projectId], !!projectId);
  const open = (projectId ? quick.data?.items ?? [] : []).filter((q, i, all) => q.status !== "ready" && all.findIndex((x) => x.request.name === q.request.name) === i);
  const { data, error, reload } = useLoad(() => api.masterFeatures(projectId), [projectId]);
  const docs = useLoad(() => api.libraryDocuments(projectId), [projectId]);
  const [category, setCategory] = useState<Category>("");
  const [quarter, setQuarter] = useState("");
  const [q, setQ] = useState("");
  const [withDocs, setWithDocs] = useState(false);
  const [adding, setAdding] = useState<"jira" | "list" | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const refresh = async () => { await Promise.all([reload(), docs.reload()]); };
  useEffect(() => {
    if (!generating) return;
    const t = window.setInterval(refresh, 5000);
    return () => window.clearInterval(t);
  }, [generating, projectId]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setQuarter(""); setProblem(null); if (!projectId) setAdding(null); }, [projectId]);

  const here = useMemo(() => new Set(projects.map((p) => p.id)), [projects]);      // without the projects whose menu does not offer this page
  const features = useMemo(() => (data?.features ?? []).filter((f) => here.has(f.workspace_id)), [data, here]);
  // every quarter of the project, also those without a feature in the list yet
  const quarters = useMemo(() => sortQuarters([...(project ? [project] : projects).flatMap((p) => p.releases), ...features.flatMap((f) => f.releases)]), [project, projects, features]);
  const inQuarter = (r: string) => features.filter((f) => f.releases.includes(r)).length;
  const shown = useMemo(() => features.filter((f) => (!category || f.category === category) && (!withDocs || f.versions > 0) && (!quarter || f.releases.includes(quarter))
    && `${f.name} ${f.jira_key ?? ""}`.toLowerCase().includes(q.trim().toLowerCase())), [features, category, withDocs, quarter, q]);
  const filtered = !!(category || quarter || q.trim());
  const feature = features.find((f) => f.id === selected) ?? null;
  const ids = useMemo(() => new Set(shown.map((f) => f.id)), [shown]);
  const listPage = usePaged(shown, "features-list", 25);
  const rows = (docs.data?.documents ?? []).filter((d) => here.has(d.workspace_id) && (feature ? d.master_id === feature.id : !filtered || (d.master_id && ids.has(d.master_id))));
  const projectName = (id: string) => projects.find((p) => p.id === id)?.name;

  async function createFor(features: string[]) {
    setBusy(true);
    setProblem(null);
    try { await onRun(projectId!, (await api.createDocuments(projectId!, features)).run_id); } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }

  return (
    <main className="main library-page">
      <header className="hero hero--library panel__head library-page__head">
        <div>
          <h1>Features and documents</h1>
          <p className="lede">{project ? `Every feature of ${project.name}, with every version of its documents.` : "Every feature of every project, with every version of its documents."}</p>
        </div>
        {project ? (
          <div className="row-actions">
            <button type="button" className="primary" onClick={() => setAdding(adding === "jira" ? null : "jira")}>Features from Jira</button>
            <button type="button" className="secondary" onClick={() => setAdding(adding === "list" ? null : "list")}>Add features</button>
            <button type="button" className="secondary" onClick={() => onQuick("")}>Create without Jira</button>
            {offers(project, "docs") && <DocsLink className="secondary btn-link" to={`#ws-${project.id}/docs`}>Open docs site</DocsLink>}
          </div>
        ) : projects.length > 0 && <p className="small muted">Choose a project to add features or create documents.</p>}
      </header>
      {open.map((q) => (
        <p key={q.run_id} className={`notice small ${q.status === "stopped" ? "notice--warn" : ""}`}>{q.request.name}: {q.status === "working" ? "the documents are being created." : "creating the documents stopped."}{" "}
          <button type="button" className="link" onClick={() => onQuick(q.request.name, q.run_id)}>{q.status === "working" ? "Show progress" : "See why"}</button></p>
      ))}
      {(error || docs.error || problem) && <div className="notice notice--error" role="alert">{error ?? docs.error ?? problem}</div>}
      {project && adding === "list" && <AddFeatures projectId={project.id} onClose={() => setAdding(null)} onAdded={reload} />}
      {project && adding === "jira" && <JiraFeatures key={quarter} project={project} quarter={quarter} onClose={() => setAdding(null)} onAdded={reload} onCreate={createFor} />}
      <div className="master">
        <section className="master__list" aria-label="Features">
          <div className="master__filters">
            <label>Project
              <select value={projectId ?? ""} onChange={(e) => { onSelect(null); onProject(e.target.value || null); }}>
                <option value="">All projects</option>
                {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </label>
            <label>Quarter
              <select value={quarter} disabled={!quarters.length} onChange={(e) => { onSelect(null); setQuarter(e.target.value); }}>
                <option value="">All quarters</option>
                {quarters.map((r) => <option key={r} value={r}>{r}{data ? ` (${inQuarter(r)})` : ""}</option>)}
              </select>
            </label>
          </div>
          <div className="seg seg--small" role="radiogroup" aria-label="Kind of feature">
            {CATEGORIES.map(([k, t]) => <button key={k} type="button" role="radio" aria-checked={category === k} className={category === k ? "is-on" : ""} onClick={() => setCategory(k)}>{t}</button>)}
          </div>
          <input type="search" aria-label="Search features" placeholder="Search by name or Jira key" value={q} onChange={(e) => setQ(e.target.value)} />
          <label className="check small"><input type="checkbox" checked={withDocs} onChange={(e) => setWithDocs(e.target.checked)} /><span>Only with documents</span></label>
          <ul>
            <li><button type="button" className={`master__item ${feature ? "" : "is-on"}`} aria-current={!feature} onClick={() => onSelect(null)}>
              <span>{filtered ? shown.length === 0 ? "No features" : shown.length === 1 ? "This feature" : `These ${shown.length} features` : "All features"}</span><span className="muted small">{docs.data && !feature ? rows.length || "" : ""}</span></button></li>
            {listPage.rows.map((f) => (
              <li key={f.id}><button type="button" className={`master__item ${feature?.id === f.id ? "is-on" : ""}`} aria-current={feature?.id === f.id} onClick={() => onSelect(f.id)}>
                <span>{f.name}{f.jira_key && <span className="muted small"> {f.jira_key}</span>}{!project && <span className="muted small master__project">{projectName(f.workspace_id)}</span>}</span>
                <span className="muted small" title={`${f.versions} document version(s)`}>{f.versions || ""}</span></button></li>
            ))}
          </ul>
          {listPage.pager}
          {data && shown.length === 0 && (quarter && !inQuarter(quarter)
            ? <p className="muted small">No feature of {quarter} is in the list yet.{project && project.releases.includes(quarter) && <>{" "}<button type="button" className="link" onClick={() => setAdding("jira")}>Choose from the features Jira has for {quarter}</button></>}</p>
            : <p className="muted small">No feature matches.</p>)}
        </section>
        <section className="master__detail" aria-label={feature?.name ?? "All documents"}>
          {feature
            ? <FeatureHead key={feature.id} menu={projects.find((p) => p.id === feature.workspace_id)} f={feature} shown={rows.filter((d) => d.on_site).map((d) => d.id).join()} others={features.filter((x) => x.workspace_id === feature.workspace_id)} project={projectName(feature.workspace_id)} onRun={onRun} onQuick={onQuick} reload={refresh} onDeleted={async () => { onSelect(null); await refresh(); }} />
            : (
              <div className="master__head">
                <h2>{quarter ? `Documents for ${quarter}` : "All documents"}</h2>
                {project && offers(project, "pipeline") && filtered && shown.length > 0 && shown.length <= 200 && (
                  <div className="row-actions"><button type="button" className="secondary" disabled={busy} onClick={() => createFor(shown.map((f) => f.id))}>
                    {busy ? "Starting…" : `Create documents for ${shown.length === 1 ? "this feature" : `these ${shown.length} features`}`}</button>
                    <span className="small muted">You choose the documents in the next step.</span></div>
                )}
              </div>
            )}
          {docs.data && (rows.length > 0
            ? <DocumentTable key={`docs-${projectId}-${feature?.id}`} docs={rows} showFeature={!feature} onChanged={refresh} onRun={onRun} />
            : <p className="muted">{feature ? "No documents yet for this feature." : filtered ? shown.length ? "These features have no documents yet." : "No documents to show." : "No documents have been generated yet."}</p>)}
        </section>
      </div>
    </main>
  );
}

/** Features Jira has for one quarter, to put in the project's list or to document straight away. */
function JiraFeatures({ project, quarter, onClose, onAdded, onCreate }: {
  project: Workspace; /** The one chosen in the list; "": the newest. */ quarter: string; onClose: () => void; onAdded: () => Promise<void>; onCreate: (ids: string[]) => Promise<void>;
}) {
  const [release, setRelease] = useState(project.releases.includes(quarter) ? quarter : project.releases[project.releases.length - 1]);
  const force = useRef(false);   // "Read Jira again" skips the stored answer once
  const [reading, setReading] = useState(false);
  const { data, error, reload } = useLoad(async () => {
    const refresh = force.current;
    force.current = false;
    return { release, ...(await api.jiraFeatures(project.id, release, refresh)) };
  }, [project.id, release]);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [q, setQ] = useState("");
  const [adhoc, setAdhoc] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const loading = reading || (data?.release !== release && !error);
  const all = loading ? [] : data?.items ?? [];
  const nAdhoc = all.filter((i) => i.adhoc).length;
  const shown = all.filter((i) => (adhoc || !i.adhoc) && `${i.key} ${i.name ?? ""}`.toLowerCase().includes(q.trim().toLowerCase()));
  const pickPage = usePaged(shown, "jira-pick", 25);
  const chosen = shown.filter((i) => picked.has(i.key));
  const every = shown.length > 0 && chosen.length === shown.length;
  const toggle = (k: string) => setPicked((p) => { const n = new Set(p); if (!n.delete(k)) n.add(k); return n; });
  async function add(create: boolean) {
    setBusy(true);
    setNote(null);
    setProblem(null);
    try {
      const r = await api.addJiraFeatures(project.id, release, chosen.map((i) => i.key));
      await onAdded();
      if (create) await onCreate(r.ids);
      else {
        setNote(r.added ? `Added ${r.added} feature${r.added === 1 ? "" : "s"}.` : "They were in the list already.");
        setPicked(new Set());
        await reload();
      }
    } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <section className="card master__add" aria-label="Features from Jira">
      <div className="list-head"><h2>Features from Jira</h2><button type="button" className="link" onClick={onClose}>Close</button></div>
      <div className="picker__tools">
        <label className="inline-field">Quarter
          <select value={release} onChange={(e) => { setPicked(new Set()); setNote(null); setRelease(e.target.value); }}>{project.releases.map((r) => <option key={r}>{r}</option>)}</select>
        </label>
        <input type="search" aria-label="Search these features" placeholder="Search by name or key" value={q} onChange={(e) => setQ(e.target.value)} />
        {nAdhoc > 0 && <label className="check small"><input type="checkbox" checked={adhoc} onChange={(e) => setAdhoc(e.target.checked)} /><span>Show {nAdhoc} ad-hoc request{nAdhoc === 1 ? "" : "s"}</span></label>}
        <button type="button" className="link" disabled={loading} onClick={async () => { force.current = true; setReading(true); await reload(); setReading(false); }}>Read Jira again</button>
      </div>
      {data?.mock && <p className="small muted">Jira is not connected. These are example issues.</p>}
      {(error || problem) && <p className="field__error" role="alert">{error ?? problem}</p>}
      {loading ? <p className="muted">Reading {release} from Jira…</p> : shown.length === 0 ? !error && <p className="muted">Jira has no features for {release}. The queries can be changed in the project settings.</p> : (
        <>
          <label className="check small"><input type="checkbox" checked={every} onChange={() => setPicked(every ? new Set() : new Set(shown.map((i) => i.key)))} /><span>Select all {shown.length}</span></label>
          <ul className="jira-pick">
            {pickPage.rows.map((i) => (
              <li key={i.key}>
                <label className="check"><input type="checkbox" checked={picked.has(i.key)} onChange={() => toggle(i.key)} /><span>{i.name} <span className="muted small">{i.key}</span></span></label>
                <span className="small muted">{i.status}{i.documented ? ", has documents" : i.in_list ? ", in the list" : ""}</span>
              </li>
            ))}
          </ul>
          {pickPage.pager}
          <div className="actions">
            <button type="button" className="primary" disabled={busy || !chosen.length} onClick={() => add(true)}>{busy ? "Working…" : `Create documents${chosen.length ? ` for ${chosen.length}` : ""}`}</button>
            <button type="button" className="secondary" disabled={busy || !chosen.length} onClick={() => add(false)}>Add to the list only</button>
            <span className="small muted" role="status">{note}</span>
          </div>
        </>
      )}
    </section>
  );
}

/** Is `id` the feature `top`, or somewhere under it? */
function isBelow(all: MasterFeature[], id: string | null, top: string): boolean {
  return !!id && (id === top || isBelow(all, all.find((x) => x.id === id)?.parent_id ?? null, top));
}

function FeatureHead({ f, menu, shown, others, project, onRun, onQuick, reload, onDeleted }: {
  f: MasterFeature; /** Its project. */ menu?: Workspace; /** Its versions in the docs site; changes when another one is chosen. */ shown: string; /** Every feature of its project. */ others: MasterFeature[]; project?: string; onRun: (wsId: string, runId: string, step?: number) => Promise<void>;
  onQuick: (name: string, runId?: string, projectId?: string) => void; reload: () => Promise<void>; onDeleted: () => Promise<void>;
}) {
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState<string | null>(null);
  const [removing, setRemoving] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try { await fn(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="master__head">
      {name === null ? <h2>{f.name}</h2> : (
        <form className="decide__row" onSubmit={(e) => { e.preventDefault(); act(async () => { await api.renameMaster(f.id, name); setName(null); await reload(); }); }}>
          <input aria-label="Name" autoFocus maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
          <button type="submit" className="secondary" disabled={busy || name.trim().length < 2}>Save name</button>
          <button type="button" className="link" onClick={() => setName(null)}>Cancel</button>
        </form>
      )}
      <p className="muted small">{f.category === "other" ? "Others" : "Product feature"}{f.jira_key ? `, ${f.jira_key}` : f.jira_issues.length ? `, ${f.jira_issues.length} Jira issues` : ""}{f.releases.length ? `, ${f.releases.join(", ")}` : ""}{project ? `, in ${project}` : ""}. {f.documents ? `${f.documents} document${f.documents === 1 ? "" : "s"}, ${f.versions} version${f.versions === 1 ? "" : "s"}.` : ""}</p>
      <div className="row-actions">
        {f.category === "other" && <button type="button" className="primary" onClick={() => onQuick(f.name, undefined, f.workspace_id)}>Create new documents</button>}
        {!creating && offers(menu, "pipeline") && <button type="button" className={f.category === "other" ? "link" : "primary"} onClick={() => setCreating(true)}>
          {f.category === "other" ? "Use the full pipeline instead" : "Create a new set of documents"}</button>}
        {name === null && !f.jira_key && <button type="button" className="link" onClick={() => setName(f.name)}>Rename</button>}
        {f.versions === 0 && f.runs === 0 && <button type="button" className="link bad" onClick={() => setRemoving(true)}>Remove from the list</button>}
        {shown && offers(menu, "docs") && <DocsLink to={`#ws-${f.workspace_id}/docs/${f.id}`}>Open in the docs site</DocsLink>}
      </div>
      <label className="inline-field feature-parent">Shown in the docs site under
        <select value={f.parent_id ?? ""} disabled={busy} onChange={(e) => { const p = e.target.value || null; void act(async () => { await api.setParent(f.id, p); await reload(); }); }}>
          <option value="">Top level</option>
          {others.filter((x) => x.id === f.parent_id || !isBelow(others, x.id, f.id)).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </select></label>
      {f.versions > 0 && <SiteVersions projectId={f.workspace_id} featureId={f.id} version={`${f.versions}-${f.latest_at}-${shown}`} onChanged={() => void reload()} />}
      {f.versions > 0 && <ConfluencePages projectId={f.workspace_id} featureId={f.id} version={`${f.versions}-${f.latest_at}`} />}
      {creating && (
        <form className="card" onSubmit={(e) => { e.preventDefault(); act(async () => { const r = await api.createDocuments(f.workspace_id, [f.id]); await onRun(f.workspace_id, r.run_id); }); }}>
          <p>A new run opens at step 5, where you choose the documents and can add more features. {f.versions > 0 && "New documents get the next version number; the existing ones are kept."}</p>
          <div className="decide__row">
            <button type="submit" className="primary" disabled={busy}>{busy ? "Starting…" : "Choose documents"}</button>
            <button type="button" className="link" disabled={busy} onClick={() => setCreating(false)}>Cancel</button>
          </div>
        </form>
      )}
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {(f.runs > 0 || f.versions > 0) && <WriteDocuments featureId={f.id} projectId={f.workspace_id} changed={reload} version={`${f.documents}-${f.versions}-${f.latest_at}`}
        onOpenRun={(runId, step) => onRun(f.workspace_id, runId, step)} />}
      {removing && (
        <ConfirmDialog title={`Remove ${f.name}?`} confirm="Remove feature" onClose={() => setRemoving(false)}
          onConfirm={async () => { await api.deleteMaster(f.id); await onDeleted(); }}>
          <p className="small">It has no documents and is not used in any run. You can add it again later.</p>
        </ConfirmDialog>
      )}
    </div>
  );
}

function AddFeatures({ projectId, onClose, onAdded }: { projectId: string; onClose: () => void; onAdded: () => Promise<void> }) {
  const [category, setCategory] = useState<MasterFeature["category"]>("other");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const lines = text.split("\n").map((l) => l.trim()).filter(Boolean);
  async function save() {
    setBusy(true);
    setProblems([]);
    setNote(null);
    try {
      const r = await api.addMasters(projectId, category, lines);
      setNote(r.added.length ? `Added ${r.added.map((a) => a.name).join(", ")}.` : null);
      setProblems(r.skipped.map((s) => `${s.input}: ${s.reason}`));
      setText(r.skipped.map((s) => s.input).join("\n"));
      await onAdded();
    } catch (e) {
      setProblems([(e as Error).message]);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="card master__add" onSubmit={(e) => { e.preventDefault(); save(); }}>
      <h2>Add features</h2>
      <div className="seg seg--small" role="radiogroup" aria-label="Kind of feature">
        {CATEGORIES.slice(1).map(([k, t]) => <button key={k} type="button" role="radio" aria-checked={category === k} className={category === k ? "is-on" : ""}
          onClick={() => setCategory(k as MasterFeature["category"])}>{t}</button>)}
      </div>
      <p className="small muted">{category === "other" ? "Platform topics that have no Jira issue." : "Jira keys, Jira links or names. With a key, the name is read from Jira."}</p>
      <label className="sr-only" htmlFor="master-lines">Features, one per line</label>
      <textarea id="master-lines" rows={4} autoFocus value={text} onChange={(e) => setText(e.target.value)}
        placeholder={category === "other" ? "Deployment and Infrastructure\nSecurity and Access Control" : "KB-12640\nEvent Hub"} />
      <div className="actions">
        <button type="submit" className="primary" disabled={busy || !lines.length}>{busy ? "Adding…" : lines.length > 1 ? `Add ${lines.length} features` : "Add feature"}</button>
        <button type="button" className="link" onClick={onClose}>Close</button>
      </div>
      <div aria-live="polite">{note && <p className="small">{note}</p>}{problems.map((p) => <p key={p} className="field__error">{p}</p>)}</div>
    </form>
  );
}
