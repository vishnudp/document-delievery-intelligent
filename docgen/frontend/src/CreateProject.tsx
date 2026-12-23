import { useEffect, useState, type FormEvent } from "react";
import { api } from "./api";
import { di } from "./delivery/client";
import type { Workspace } from "./types";
import "./delivery/delivery.css";

const METHODS = [["scrum", "Scrum"], ["kanban", "Kanban"], ["waterfall", "Waterfall"], ["hybrid", "Hybrid"], ["custom", "Custom"]] as const;
const MODELS = [["native", "Planned here"], ["external", "From Jira or another tool"], ["spreadsheet", "From spreadsheets"], ["hybrid", "Mixed"]] as const;
const EMPTY = { name: "", platform: "", client: "", vendor: "", description: "", methodology: "scrum", operating_model: "native", starts_on: "", ends_on: "", release: "", docs_site_url: "" };

/**
 * One project for the whole agile life cycle: it is planned and delivered in Delivery Intelligence, then documented and published
 * by the Documentation Pipeline. Both parts open on the same project, so it is created once, here, from every listing and from Home.
 */
export function CreateProject({ onOpen, onCancel }: {
  /** After creating: the part to continue in. */
  onOpen: (id: string, part: "delivery" | "docs") => Promise<void>;
  onCancel: () => void;
}) {
  const [form, setForm] = useState({ ...EMPTY });
  const [releases, setReleases] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [made, setMade] = useState<Workspace | null>(null);
  useEffect(() => {
    api.stages().then((s) => { setReleases(s.releases); setForm((f) => (f.release ? f : { ...f, release: s.releases[0] ?? "" })); }).catch(() => undefined);
  }, []);
  const set = (k: keyof typeof EMPTY) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const badUrl = !!form.docs_site_url.trim() && !/^https?:\/\/\S+$/.test(form.docs_site_url.trim());

  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setProblem(null);
    try {
      const ws = await api.createWorkspace({ name: form.name.trim(), platform: form.platform.trim() || form.name.trim(), description: form.description.trim(),
        releases: form.release ? [form.release] : releases.slice(0, 1), docs_site_url: form.docs_site_url.trim(), enabled_integrations: [],
        llm_policy: { allow_online: false, data_classification: "internal" } as Workspace["llm_policy"] });
      // delivery first in the life cycle: switched on, with its profile
      await di.setConfig(ws.id, "module.delivery.enabled", true);
      await di.saveProfile(ws.id, { business_unit_id: null, operating_model: form.operating_model, methodology: form.methodology, client: form.client.trim(), vendor: form.vendor.trim(),
        starts_on: form.starts_on || null, ends_on: form.ends_on || null, people: {} });
      setMade(ws);
    } catch (err) { setProblem((err as Error).message); } finally { setBusy(false); }
  }

  return (
    <main className="main">
      <header className="hero hero--projects panel__head">
        <h1>{made ? `${made.name} is ready` : "Create a project"}</h1>
        <p className="lede">One project for the whole life cycle: plan and deliver it in Delivery Intelligence, then document and publish it with the Documentation Pipeline.</p>
      </header>
      <ol className="lifecycle" aria-label="The life cycle of a project">
        <li className="lifecycle__step lifecycle__step--delivery"><b>1 · Plan</b><span>Quarters, sprints, estimates</span></li>
        <li className="lifecycle__step lifecycle__step--delivery"><b>2 · Deliver</b><span>Work, quality, releases, decisions</span></li>
        <li className="lifecycle__step lifecycle__step--docs"><b>3 · Document</b><span>From Jira, Confluence and code</span></li>
        <li className="lifecycle__step lifecycle__step--docs"><b>4 · Publish</b><span>Approved documents on the docs site</span></li>
      </ol>
      {problem && <div className="notice notice--error" role="alert">{problem}</div>}

      {made ? (
        <section className="panel create-next">
          <h2>What next</h2>
          <div className="create-next__grid">
            <div className="create-next__card create-next__card--delivery">
              <h3>1. Plan and deliver</h3>
              <p className="muted">Describe the team, add quarters and sprints, and estimate the work.</p>
              <button type="button" className="primary" onClick={() => void onOpen(made.id, "delivery")}>Open in Delivery Intelligence</button>
            </div>
            <div className="create-next__card">
              <h3>2. Document and publish</h3>
              <p className="muted">Connect Jira, Confluence and the repositories in Settings, then run the pipeline for the features that are done.</p>
              <button type="button" className="secondary" onClick={() => void onOpen(made.id, "docs")}>Open in the Documentation Pipeline</button>
            </div>
          </div>
        </section>
      ) : (
        <form className="di-create panel" onSubmit={create}>
          <h2>The project</h2>
          <div className="di-create__grid">
            <label>Project name<input required minLength={3} maxLength={120} autoFocus value={form.name} onChange={set("name")} placeholder="e.g. Citizen portal, phase 2" /></label>
            <label>Product or platform<input maxLength={120} value={form.platform} onChange={set("platform")} placeholder="e.g. iGOT Karmayogi" /></label>
            <label>Client<input maxLength={120} value={form.client} onChange={set("client")} placeholder="Who the work is for" /></label>
            <label>Vendor<input maxLength={120} value={form.vendor} onChange={set("vendor")} placeholder="Who delivers it (optional)" /></label>
            <label className="di-create__wide">Description<textarea rows={2} maxLength={2000} value={form.description} onChange={set("description")} placeholder="Optional. Shown on both parts." /></label>
          </div>
          <h2>Plan and deliver <span className="muted small">Delivery Intelligence</span></h2>
          <div className="di-create__grid">
            <label>Way of working<select value={form.methodology} onChange={set("methodology")}>{METHODS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
            <label>Where the plan comes from<select value={form.operating_model} onChange={set("operating_model")}>{MODELS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
            <label>Starts on<input type="date" value={form.starts_on} onChange={set("starts_on")} /></label>
            <label>Ends on<input type="date" value={form.ends_on} min={form.starts_on || undefined} onChange={set("ends_on")} /></label>
          </div>
          <h2>Document and publish <span className="muted small">Documentation Pipeline</span></h2>
          <div className="di-create__grid">
            <label>First release to document<select value={form.release} onChange={set("release")}>{releases.map((r) => <option key={r} value={r}>{r}</option>)}</select></label>
            <label>Documentation site URL<input value={form.docs_site_url} onChange={set("docs_site_url")} placeholder="https://… (optional)" aria-invalid={badUrl} /></label>
          </div>
          {badUrl && <p className="field__error">Start the address with https://, or leave it empty.</p>}
          <p className="muted small">Jira, Confluence, repositories and the models are set later in the project's Settings. Quarters, sprints, the team and work items are added in Delivery Intelligence.</p>
          <div className="actions">
            <button type="submit" className="primary" disabled={form.name.trim().length < 3 || badUrl || busy}>{busy ? "Creating…" : "Create project"}</button>
            <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
          </div>
        </form>
      )}
    </main>
  );
}
