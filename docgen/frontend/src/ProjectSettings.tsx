import { useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import { ConfluenceSettings } from "./components/ConfluenceSettings";
import { DeleteProject } from "./components/DeleteProject";
import { cleanPolicy, ModelPolicy } from "./components/ModelPolicy";
import { cleanPortals, PortalSettings } from "./components/PortalSettings";
import { PeopleSettings } from "./components/PeopleSettings";
import { DocsSiteSettings } from "./components/PublicSiteSettings";
import { QuarterPicker, sortQuarters } from "./components/QuarterPicker";
import { RepoCatalog } from "./components/RepoCatalog";
import { TicketSettings } from "./components/TicketSettings";
import { useLoad } from "./components/useLoad";
import { MasterPromptEditor } from "./MasterPromptEditor";
import { inApp } from "./projectMenu";
import { INTEGRATION_LABELS } from "./stages/Stage01Workspace";
import type { JiraCheck, OwnSettings, ProjectSettings as Settings, SettingKey, Workspace } from "./types";

export const TABS: [string, string][] = [["general", "General"], ["jira", "Jira"], ["code", "Sources and code"], ["portals", "Portals"], ["documents", "Documents"], ["models", "Models"], ["prompt", "Master prompt"], ["people", "People and roles"], ["public", "Docs site"], ["confluence", "Confluence"], ["tickets", "Tickets"]];

type Base = Omit<Workspace, "id" | "created_at" | "latest_run_id" | "archived" | "menu_off">;
const baseOf = ({ name, platform, description, releases, docs_site_url, enabled_integrations, llm_policy }: Workspace): Base =>
  ({ name, platform, description, releases, docs_site_url, enabled_integrations, llm_policy });
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** Everything that can differ between projects. Values not set here come from the server's defaults. */
export function ProjectSettings({ project, quarters, tab, onTab, onChanged, onGone }: {
  project: Workspace; quarters: string[]; tab: string; onTab: (t: string) => void; onChanged: () => Promise<unknown>; onGone: () => Promise<unknown>;
}) {
  const { data, error, reload } = useLoad(() => api.projectSettings(project.id), [project.id]);
  const [base, setBase] = useState<Base>(baseOf(project));
  const [own, setOwn] = useState<OwnSettings | null>(null);
  const [keys, setKeys] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => { if (data) { setOwn(data.own); setKeys(data.own.jira_project_keys.join(", ")); } }, [data]);

  const now: OwnSettings | null = own && { ...own, portals: cleanPortals(own.portals), jira_project_keys: keys.split(/[\s,;]+/).filter(Boolean).map((k) => k.toUpperCase()) };
  const baseDirty = !same(base, baseOf(project));
  const ownDirty = !!now && !!data && !same(now, data.own);
  const set = (p: Partial<Base>) => { setNote(null); setBase((b) => ({ ...b, ...p })); };

  async function save(): Promise<boolean> {
    if (!baseDirty && !ownDirty) { setNote("Everything is saved already."); return true; }
    setBusy(true);
    setProblem(null);
    setNote(null);
    try {
      if (baseDirty) {
        const saved = await api.updateWorkspace(project.id, { ...base, llm_policy: cleanPolicy(base.llm_policy) });
        setBase(baseOf(saved));
        await onChanged();
      }
      if (ownDirty) { await api.saveProjectSettings(project.id, now!); await reload(); }
      setNote("Saved. Steps that start from now on use these settings.");
      return true;
    } catch (e) {
      setProblem((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }
  const field = data && now ? { own: { ...now, portals: own!.portals }, data, onOwn: (p: Partial<OwnSettings>) => { setNote(null); setOwn((o) => ({ ...o!, ...p })); } } : null;

  return (
    <main className="main settings">
      <header className="hero hero--settings panel__head">
        <h1>Project settings</h1>
        <p className="lede">{project.name}</p>
      </header>
      <nav className="tabs" aria-label="Settings">
        {TABS.map(([k, t]) => <a key={k} href={`#ws-${project.id}/settings/${k}`} aria-current={tab === k ? "page" : undefined} onClick={inApp(() => onTab(k))}>{t}</a>)}
      </nav>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {tab === "prompt" ? <MasterPromptEditor projectId={project.id} /> : tab === "people" ? <PeopleSettings project={project} /> : tab === "public" ? <DocsSiteSettings project={project} /> : tab === "confluence" ? <ConfluenceSettings project={project} /> : tab === "tickets" ? <TicketSettings project={project} /> : field && (
        <form className="settings__form" onSubmit={(e) => { e.preventDefault(); void save(); }}>
          {tab === "general" && <General project={project} quarters={quarters} base={base} set={set} onGone={onGone} />}
          {tab === "jira" && <Jira project={project} {...field} keys={keys} setKeys={(k) => { setNote(null); setKeys(k); }} releases={base.releases} />}
          {tab === "code" && <Code {...field} project={project} base={base} set={set} />}
          {tab === "portals" && <PortalSettings projectId={project.id} portals={field.own.portals} onChange={(portals) => field.onOwn({ portals })} saveFirst={save} reload={reload} />}
          {tab === "documents" && <DocumentsTab {...field} />}
          {tab === "models" && <ModelPolicy projectId={project.id} value={base.llm_policy} onChange={(llm_policy) => set({ llm_policy })} />}
          <div className="settings__save">
            <button type="submit" className="primary" disabled={busy}>{busy ? "Saving…" : "Save settings"}</button>
            <span className="small muted" role="status">{note ?? (baseDirty || ownDirty ? "Not saved yet." : "Everything is saved.")}</span>
            {problem && <p className="field__error" role="alert">{problem}</p>}
          </div>
        </form>
      )}
      {tab === "code" && <Repositories project={project} />}
    </main>
  );
}

interface TabProps { own: OwnSettings; data: Settings; onOwn: (p: Partial<OwnSettings>) => void }

function General({ project, quarters, base, set, onGone }: {
  project: Workspace; quarters: string[]; base: Base; set: (p: Partial<Base>) => void; onGone: () => Promise<unknown>;
}) {
  const [options, setOptions] = useState(sortQuarters([...quarters, ...base.releases]));
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  return (
    <>
      <Text label="Project name" value={base.name} onChange={(name) => set({ name })} />
      <Text label="Product or platform" hint="Named in every prompt, so the model knows what it writes about." value={base.platform} onChange={(platform) => set({ platform })} />
      <div className="field">
        <label htmlFor="ps-desc">Description</label>
        <textarea id="ps-desc" rows={3} value={base.description} onChange={(e) => set({ description: e.target.value })} />
        <p className="field__hint">Shown on the docs site home page.</p>
      </div>
      <Text label="Published documentation site" hint="The public address. This app publishes to it only through step 17." value={base.docs_site_url} onChange={(docs_site_url) => set({ docs_site_url })} />
      <h2 className="settings__h">Quarters</h2>
      <QuarterPicker options={options} picked={base.releases} onOptions={setOptions} onPicked={(releases) => set({ releases })} />
      <h2 className="settings__h">Archive</h2>
      <p className="small muted">An archived project disappears from the lists. Its documents and settings are kept, and you can restore it on the Projects page.</p>
      <button type="button" className="secondary" onClick={async () => {
        try { await api.archiveProject(project.id, true); await onGone(); } catch (e) { setError((e as Error).message); }
      }}>Archive project</button>
      <h2 className="settings__h">Delete</h2>
      <p className="small muted">Deletes the project with all of its features, runs and documents. This cannot be undone.</p>
      <button type="button" className="secondary danger" onClick={() => setDeleting(true)}>Delete project…</button>
      {deleting && <DeleteProject project={project} onDeleted={onGone} onClose={() => setDeleting(false)} />}
      {error && <p className="field__error">{error}</p>}
    </>
  );
}

function Jira({ project, own, data, onOwn, keys, setKeys, releases }: TabProps & { project: Workspace; keys: string; setKeys: (k: string) => void; releases: string[] }) {
  const jira = data.connections.find((c) => c.name === "jira");
  const [release, setRelease] = useState(releases[releases.length - 1]);
  const [check, setCheck] = useState<JiraCheck | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run() {
    setBusy(true);
    setError(null);
    setCheck(null);
    try { setCheck(await api.checkJira(project.id, own, release)); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  const p = { own, data, onOwn };
  return (
    <>
      <p className="small muted">{jira?.live ? `Connected to ${jira.address}.` : "Jira is not connected, so example issues are used."} The address and the token are set under <a href="#organisation/connections">Organisation, Connections</a>, for all projects.</p>
      <Text label="Jira project keys" hint="For example KB, or several separated by commas. Empty: the projects named in the queries below." value={keys} onChange={setKeys} />
      <h2 className="settings__h">Queries</h2>
      <Own {...p} k="jira_feature_jql" label="Features" hint="The issues that are listed as features." long />
      <Own {...p} k="jira_release_jql" label="Features of a quarter" hint="{release} is replaced by the quarter, for example Q7." long />
      <Own {...p} k="jira_child_jql" label="Tickets listed under a feature" hint="Subtasks are always left out." long />
      <Own {...p} k="jira_extra_jql" label="Tickets listed without a feature" hint="For example hotfixes. Leave empty to list none." long />
      <div className="settings__check">
        <label className="inline-field">Quarter <select value={release} onChange={(e) => setRelease(e.target.value)}>{releases.map((r) => <option key={r}>{r}</option>)}</select></label>
        <button type="button" className="secondary" disabled={busy || !release} onClick={run}>{busy ? "Asking Jira…" : "Try these queries"}</button>
      </div>
      <div aria-live="polite">
        {error && <p className="field__error">{error}</p>}
        {check && (
          <div className={`notice small ${check.error || !check.count ? "notice--warn" : ""}`}>
            <p>{check.error ? `Jira did not accept the query: ${check.error}` : `${check.count}${check.more ? " or more" : ""} feature${check.count === 1 ? "" : "s"} in ${release}${check.mock ? " (example data)" : ""}.`}</p>
            {check.examples.length > 0 && <ul>{check.examples.map((e) => <li key={e.key}>{e.key} {e.name}</li>)}</ul>}
            <p><code>{check.jql}</code></p>
          </div>
        )}
      </div>
    </>
  );
}

function Code({ project, own, data, onOwn, base, set }: TabProps & { project: Workspace; base: Base; set: (p: Partial<Base>) => void }) {
  const p = { own, data, onOwn };
  return (
    <>
      <h2 className="settings__h">Sources</h2>
      <div className="checks">
        {data.connections.map((c) => (
          <label key={c.name} className="check">
            <input type="checkbox" checked={base.enabled_integrations.includes(c.name)} onChange={(e) => set({ enabled_integrations: data.connections.map((x) => x.name)
              .filter((n) => (n === c.name ? e.target.checked : base.enabled_integrations.includes(n))) })} />
            <span>{INTEGRATION_LABELS[c.name] ?? c.name}</span>
            <span className={`tag tag--${c.live ? "live" : "mock"}`}>{c.live ? "Live" : "Mock data"}</span>
          </label>
        ))}
      </div>
      <SwaggerLinks projectId={project.id} urls={own.swagger_urls} onChange={(swagger_urls) => onOwn({ swagger_urls })} />
      <Own {...p} k="analysis_branch_policy" label="Branch to read in every repository" hint="Empty: the latest relevant branch is chosen for each feature. A repository or a feature can still have its own." />
      <Own {...p} k="monitor_interval_minutes" label="Check the sources for changes every … minutes" hint="0: only when someone asks for it in step 19." />
    </>
  );
}

/** Swagger links that step 6 reads again in every run. */
function SwaggerLinks({ projectId, urls, onChange }: { projectId: string; urls: string[]; onChange: (urls: string[]) => void }) {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  async function add() {
    setBusy(true);
    setNote(null);
    try {
      const r = await api.checkSwagger(projectId, url.trim());
      onChange([...new Set([...urls, url.trim()])]);
      setNote({ ok: true, text: `${r.name}: ${r.operations} operations found. Save the settings to keep the link.` });
      setUrl("");
    } catch (e) { setNote({ ok: false, text: (e as Error).message }); } finally { setBusy(false); }
  }
  return (
    <div className="field">
      <label htmlFor="ps-swagger">Swagger links</label>
      {urls.length > 0 && <ul className="plain-list">{urls.map((u) => <li key={u}><code>{u}</code> <button type="button" className="link" aria-label={`Remove ${u}`} onClick={() => { setNote(null); onChange(urls.filter((x) => x !== u)); }}>Remove</button></li>)}</ul>}
      <div className="decide__row">
        <input id="ps-swagger" type="text" inputMode="url" maxLength={1000} placeholder="https://…/swagger-ui/index.html or …/openapi.json" value={url} onChange={(e) => setUrl(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (url.trim() && !busy) void add(); } }} />
        <button type="button" className="secondary" disabled={busy || !url.trim() || urls.length >= 10} onClick={add}>{busy ? "Reading…" : "Check and add"}</button>
      </div>
      <p className="field__hint">The Swagger page or its JSON or YAML file. Every run reads it again for the API documentation and compares it with the code. Files and Postman collections are added in step 6.</p>
      {note && <p className={note.ok ? "small ok" : "field__error"} role={note.ok ? "status" : "alert"}>{note.text}</p>}
    </div>
  );
}

/** Saved straight away, so outside the settings form. */
function Repositories({ project }: { project: Workspace }) {
  const repos = useLoad(() => api.repositories(project.id), [project.id]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try { await fn(); await repos.reload(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="settings__repos">
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {repos.data && <RepoCatalog repos={repos.data} busy={busy} runId={project.latest_run_id ?? ""} workspaceId={project.id} act={act} branches={false}
        hint="Used by every feature of this project. A repository is saved as soon as you add or remove it." />}
    </div>
  );
}

function DocumentsTab(p: TabProps) {
  return (
    <>
      <h2 className="settings__h">Where documents are published</h2>
      <Own {...p} k="docs_repo" label="Documentation repository" hint="owner/name on GitHub. Without one, documents can be read and downloaded but not published." />
      <Own {...p} k="docs_features_path" label="Folder for features" />
      <Own {...p} k="docs_base_branch" label="Branch to publish to" hint="Empty: the default branch of the repository." />
      <h2 className="settings__h">Review</h2>
      <div className="field">
        <label htmlFor="ps-gatec">Architecture review (Gate C)</label>
        <select id="ps-gatec" value={p.own.architecture_review_required === null ? "" : String(p.own.architecture_review_required)}
          onChange={(e) => p.onOwn({ architecture_review_required: e.target.value === "" ? null : e.target.value === "true" })}>
          <option value="">Default ({p.data.defaults.architecture_review_required ? "required" : "not required"})</option>
          <option value="true">Required</option>
          <option value="false">Not required</option>
        </select>
      </div>
      <h2 className="settings__h">Requirements (step 9)</h2>
      <div className="field">
        <label htmlFor="ps-reqmode">How requirements are found</label>
        <select id="ps-reqmode" value={p.own.requirement_mode ?? ""} onChange={(e) => p.onOwn({ requirement_mode: (e.target.value || null) as OwnSettings["requirement_mode"] })}>
          <option value="">Default ({p.data.defaults.requirement_mode === "thorough" ? "thorough" : "quick"})</option>
          <option value="quick">Quick: by rules, seconds for each feature</option>
          <option value="thorough">Thorough: the model reads every source, can take hours</option>
        </select>
      </div>
      <Own {...p} k="requirement_limit" label="Most requirements for one feature (quick)" hint="The strongest are kept: rules in requirement documents and user stories first." />
      <h2 className="settings__h">Limits</h2>
      <p className="small muted">Higher values give the model more to read and take longer, above all with a local model.</p>
      <Own {...p} k="analysis_max_files" label="Files read in each repository for a feature" />
      <Own {...p} k="system_max_files" label="Files read in each repository for a platform topic" />
      <Own {...p} k="document_source_chars" label="Characters of evidence for each document section" />
      <Own {...p} k="requirement_chunk_chars" label="Characters sent at once when the model reads requirements" />
    </>
  );
}

/* ---------------------------------------------------------------- fields */

function Text({ label, hint, value, onChange }: { label: string; hint?: string; value: string; onChange: (v: string) => void }) {
  const id = `ps-${label.replace(/\W+/g, "-").toLowerCase()}`;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input id={id} type="text" value={value} onChange={(e) => onChange(e.target.value)} />
      {hint && <p className="field__hint">{hint}</p>}
    </div>
  );
}

/** A value with a server default: either the default, shown but not editable, or the project's own. */
function Own({ own, data, onOwn, k, label, hint, long }: TabProps & { k: Exclude<SettingKey, "architecture_review_required" | "requirement_mode">; label: string; hint?: ReactNode; long?: boolean }) {
  const value = own[k];
  const fallback = data.defaults[k];
  const number = typeof fallback === "number";
  const id = `ps-${k}`;
  const shown = String(value ?? fallback ?? "");
  const change = (v: string) => onOwn({ [k]: number ? Number(v) : v });
  return (
    <div className={`field own ${long ? "own--long" : ""}`}>
      <div className="own__head">
        <label htmlFor={id}>{label}</label>
        <label className="check small"><input type="checkbox" checked={value === null} aria-label={`Use the default for: ${label}`}
          onChange={(e) => onOwn({ [k]: e.target.checked ? null : fallback ?? "" })} /><span>Use the default</span></label>
      </div>
      {long ? <textarea id={id} rows={shown.length > 110 ? 3 : 2} spellCheck={false} disabled={value === null} value={shown} onChange={(e) => change(e.target.value)} />
        : <input id={id} type={number ? "number" : "text"} min={0} disabled={value === null} placeholder={value === null ? "None" : ""} value={shown} onChange={(e) => change(e.target.value)} />}
      {hint && <p className="field__hint">{hint}</p>}
    </div>
  );
}
