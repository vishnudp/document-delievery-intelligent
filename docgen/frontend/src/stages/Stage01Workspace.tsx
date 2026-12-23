import { StepLine } from "../components/StageShell";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "../api";
import { modelName } from "../components/ModelPicker";
import { cleanPolicy, ModelPolicy, NEW_POLICY, policySummary } from "../components/ModelPolicy";
import { ProgressPanel } from "../components/ProgressPanel";
import { QuarterPicker } from "../components/QuarterPicker";
import { clearDraft, useDraft } from "../draft";
import { useMe } from "../me";
import type {
  IntegrationInfo, LLMPolicy, ModelInfo, StageDef, StageEvent, StageRun, Workspace,
} from "../types";

export const INTEGRATION_LABELS: Record<string, string> = {
  jira: "Jira",
  confluence: "Confluence",
  github: "GitHub",
  postman: "Postman",
};

interface Props {
  def: StageDef;
  releases: string[];
  workspace: Workspace | null;
  stage: StageRun | undefined;
  events: StageEvent[];
  onCreated: (ws: Workspace) => Promise<void>;
  onStart: (modelOverride: string | null) => Promise<void>;
  onContinue: () => void;
  onWorkspaceChanged: () => Promise<void>;
  /** the run, so a readiness check that is running can be stopped */
  runId?: string | null;
  onChanged?: () => Promise<unknown> | void;
}

export function Stage01Workspace(props: Props) {
  return props.workspace ? <Readiness {...props} workspace={props.workspace} /> : <CreateForm {...props} />;
}

/* ---------------------------------------------------------------- form */

function CreateForm({ def, releases, onCreated }: Props) {
  const { me } = useMe();
  const DRAFT = `new-workspace.${me.organisation?.id ?? ""}`;      // what was typed for one organisation is not shown in another
  const first = me.organisation?.id === "default";
  const [name, setName] = useDraft(DRAFT, "name", "");
  const [platform, setPlatform] = useDraft(DRAFT, "platform", first ? "iGOT Karmayogi" : me.organisation?.name ?? "");
  const [description, setDescription] = useDraft(DRAFT, "description", "");
  const [quarters, setQuarters] = useDraft<string[]>(DRAFT, "quarter-options", releases);
  const [picked, setPicked] = useDraft<string[]>(DRAFT, "quarters-picked", releases);
  const [docsUrl, setDocsUrl] = useDraft(DRAFT, "docsUrl", first ? "https://kb-igot.github.io/igot-docs/" : "");
  const [integrations, setIntegrations] = useState<IntegrationInfo[]>([]);
  const [enabled, setEnabled] = useDraft<string[]>(DRAFT, "enabled", ["jira", "confluence", "github", "postman"]);
  const [policy, setPolicy] = useDraft<LLMPolicy>(DRAFT, "policy", NEW_POLICY);
  const [policyOpen, setPolicyOpen] = useState(false);
  const [usable, setUsable] = useState(true);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.integrations().then(setIntegrations).catch(() => setIntegrations([]));
  }, []);

  const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

  function validate(): Record<string, string> {
    const e: Record<string, string> = {};
    if (name.trim().length < 3) e.name = "Enter a project name of at least 3 characters.";
    if (!platform.trim()) e.platform = "Enter the product or platform name.";
    if (picked.length === 0) e.releases = "Select at least one release.";
    if (docsUrl.trim() && !/^https?:\/\/\S+$/.test(docsUrl.trim())) e.docsUrl = "Start the address with https://, or leave it empty.";
    if (!usable) e.models = "No model is allowed by this policy. Allow online models or configure a local one.";
    return e;
  }

  async function submit() {
    const e = validate();
    setErrors(e);
    setSubmitError(null);
    if (e.models) setPolicyOpen(true);
    if (Object.keys(e).length) return;
    setBusy(true);
    try {
      const ws = await api.createWorkspace({
        name: name.trim(),
        platform: platform.trim(),
        description: description.trim(),
        releases: picked,
        docs_site_url: docsUrl.trim(),
        enabled_integrations: enabled,
        llm_policy: cleanPolicy(policy),
      });
      clearDraft(DRAFT);
      await onCreated(ws);
    } catch (err) {
      setSubmitError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const modeOf = (n: string) => integrations.find((i) => i.name === n)?.mode;

  return (
    <section className="panel">
      <header className="panel__head">
        <StepLine no={1} />
        <h1>Create a project</h1>
        <p className="lede">{def.summary}</p>
      </header>

      <div className="form">
        <fieldset>
          <legend>Project</legend>
          <Field label="Project name" error={errors.name} htmlFor="ws-name">
            <input id="ws-name" value={name} onChange={(e) => { setName(e.target.value); setErrors((x) => ({ ...x, name: "" })); }}
              placeholder="Feature documentation, Q1 to Q14" />
          </Field>
          <Field label="Product or platform" error={errors.platform} htmlFor="ws-platform">
            <input id="ws-platform" value={platform} onChange={(e) => { setPlatform(e.target.value); setErrors((x) => ({ ...x, platform: "" })); }} />
          </Field>
          <Field label="Description" htmlFor="ws-desc" hint="Optional. Shown to reviewers on every step.">
            <textarea id="ws-desc" rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
          </Field>
        </fieldset>

        <fieldset>
          <legend>Releases in scope</legend>
          <QuarterPicker options={quarters} picked={picked} onOptions={setQuarters}
            onPicked={(p) => { setPicked(p); setErrors((x) => ({ ...x, releases: "" })); }} />
          {errors.releases && <p id="rel-err" className="field__error">{errors.releases}</p>}
        </fieldset>

        <fieldset>
          <legend>Publishing target</legend>
          <Field label="Documentation site URL" error={errors.docsUrl} htmlFor="ws-docs"
            hint="Optional. Approved documents are published here in step 17. This app never writes to it directly.">
            <input id="ws-docs" value={docsUrl} onChange={(e) => { setDocsUrl(e.target.value); setErrors((x) => ({ ...x, docsUrl: "" })); }} />
          </Field>
        </fieldset>

        <fieldset>
          <legend>Sources to connect</legend>
          <p className="muted small">Their addresses and tokens are set under <a href="#organisation/connections">Organisation, Connections</a>.</p>
          <div className="checks">
            {Object.keys(INTEGRATION_LABELS).map((n) => (
              <label key={n} className="check">
                <input type="checkbox" checked={enabled.includes(n)} onChange={() => setEnabled((e) => toggle(e, n))} />
                <span>{INTEGRATION_LABELS[n]}</span>
                {modeOf(n) && <span className={`tag tag--${modeOf(n)}`}>{modeOf(n) === "mock" ? "Mock data" : "Live"}</span>}
              </label>
            ))}
          </div>
        </fieldset>

        <details className="accordion" open={policyOpen} onToggle={(e) => setPolicyOpen(e.currentTarget.open)}>
          <summary><span className="accordion__title">Model policy</span> <span className="muted small">{policySummary(policy)}</span></summary>
          <p className="muted small">Rovo does every task once it is set up; until then your own model does. You can choose a model for every task and document type here, and change it later in the project's settings, under Models.</p>
          <ModelPolicy value={policy} onChange={(p) => { setPolicy(p); setErrors((x) => ({ ...x, models: "" })); }} onUsable={setUsable} />
          {errors.models && <p className="field__error">{errors.models}</p>}
        </details>

        {submitError && <div className="notice notice--error" role="alert">{submitError}</div>}
        <div className="actions">
          <button type="button" className="primary" onClick={submit} disabled={busy}>
            {busy ? "Creating project…" : "Create project and check readiness"}
          </button>
        </div>
      </div>
    </section>
  );
}

function Field(p: { label: string; htmlFor: string; error?: string; hint?: string; children: ReactNode }) {
  return (
    <div className={`field ${p.error ? "field--error" : ""}`}>
      <label htmlFor={p.htmlFor}>{p.label}</label>
      {p.children}
      {p.error ? <p className="field__error">{p.error}</p> : p.hint ? <p className="field__hint">{p.hint}</p> : null}
    </div>
  );
}

/* ---------------------------------------------------------------- readiness */

function Readiness({ workspace, releases, stage, events, onStart, onContinue, onWorkspaceChanged, runId, onChanged }: Props & { workspace: Workspace }) {
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [override, setOverride] = useState("");
  const [startError, setStartError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);

  useEffect(() => {
    api.models({ workspaceId: workspace.id }).then((r) => setModels(r.models.filter((m) => m.allowed))).catch(() => setModels([]));
  }, [workspace.id]);

  const status = stage?.status ?? "ready";
  const out = stage?.output as Readiness | null | undefined;
  const canRun = status === "ready" || status === "failed" || status === "stale";
  const stopped = status === "failed" && /^Stopped by /.test(stage?.error ?? "");
  const [stopping, setStopping] = useState(false);
  async function stop() {
    if (!runId) return;
    setStopping(true);
    setStartError(null);
    try { await api.stopStage(runId, 1); await onChanged?.(); } catch (e) { setStartError((e as Error).message); } finally { setStopping(false); }
  }

  async function start() {
    setStarting(true);
    setStartError(null);
    try {
      await onStart(override || null);
    } catch (e) {
      setStartError((e as Error).message);
    } finally {
      setStarting(false);
    }
  }

  return (
    <section className="panel">
      <header className="panel__head">
        <StepLine no={1} />
        <h1>{workspace.name}</h1>
        <p className="lede">
          {workspace.platform}. Releases {workspace.releases.join(", ")}.{workspace.docs_site_url && <> Publishes to{" "}
          <a href={workspace.docs_site_url} target="_blank" rel="noreferrer">{workspace.docs_site_url}</a>.</>}
        </p>
      </header>

      <EditReleases key={workspace.id} workspace={workspace} releases={releases} onSaved={onWorkspaceChanged} />

      <details className="accordion">
        <summary><span className="accordion__title">Model policy</span> <span className="muted small">{policySummary(workspace.llm_policy)}</span></summary>
        <PolicyView policy={workspace.llm_policy} models={models} />
        <p><a href={`#ws-${workspace.id}/settings/models`}>Change in Settings</a></p>
      </details>

      {status === "running" && runId && (
        <div className="run-box">
          <p className="run-box__text">Taking too long, or the computer is getting busy? Stop the check: what is finished is kept, and you can run it again later.</p>
          <button type="button" className="secondary" disabled={stopping} onClick={() => void stop()}>{stopping ? "Stopping…" : "Stop this step"}</button>
          {startError && <p className="field__error">{startError}</p>}
        </div>
      )}
      <ProgressPanel stage={stage} events={events} openLog={status === "running"} />

      <div className="status-line" aria-live="polite">
        {status === "completed" && <p className="ok">Readiness check passed{stage?.warnings.length ? ` with ${stage.warnings.length} warning${stage.warnings.length > 1 ? "s" : ""}` : ""}. Step 2 is ready.</p>}
        {status === "failed" && stage?.error && <div className={stopped ? "notice" : "notice notice--error"} role={stopped ? "status" : "alert"}>{stage.error}</div>}
      </div>

      {canRun && (
        <div className="run-box">
          <label htmlFor="override">Models to check</label>
          <select id="override" value={override} onChange={(e) => setOverride(e.target.value)}>
            <option value="">All models this project allows</option>
            {models.map((m) => <option key={m.alias} value={m.alias}>Only {m.alias} ({m.locality})</option>)}
          </select>
          <button type="button" className="primary" onClick={start} disabled={starting}>
            {stopped ? "Run the readiness check again" : status === "failed" ? "Retry readiness check" : "Run readiness check"}
          </button>
          {startError && <p className="field__error">{startError}</p>}
        </div>
      )}

      {stage?.warnings?.length ? (
        <section className="block">
          <h2>Warnings</h2>
          <ul className="warnings">{stage.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
        </section>
      ) : null}

      {out?.integrations && (
        <section className="block">
          <h2>Sources</h2>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Source</th><th>Mode</th><th>Result</th><th>Detail</th></tr></thead>
              <tbody>
                {out.integrations.map((i) => (
                  <tr key={i.integration}>
                    <td>{INTEGRATION_LABELS[i.integration] ?? i.integration}</td>
                    <td><span className={`tag tag--${i.mode}`}>{i.mode === "mock" ? "Mock data" : i.mode}</span></td>
                    <td className={i.ok ? (i.mode === "mock" ? "muted" : "ok") : "bad"}>{!i.ok ? "Not connected" : i.mode === "mock" ? "Mock only" : "Connected"}</td>
                    <td>{i.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {out?.models && (
        <section className="block">
          <h2>Models</h2>
          <p className="muted small">
            Each model answers two questions from a fixed source: one it can answer, one it cannot.
            It passes only if it returns valid JSON, cites the source, and says UNKNOWN instead of guessing.
          </p>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Model</th><th>Where</th><th>Reachable</th><th>Valid JSON</th><th>No guessing</th><th>Time</th><th>Detail</th></tr></thead>
              <tbody>
                {out.models.map((m) => (
                  <tr key={m.alias} className={m.passed ? "row-pass" : ""}>
                    <td><strong>{m.alias}</strong><br /><span className="muted small">{m.model}</span></td>
                    <td>{m.locality === "local" ? "Local" : "Online"}</td>
                    <Tick v={m.available} /><Tick v={m.json_valid} na={!m.available} /><Tick v={m.grounded} na={!m.json_valid} />
                    <td>{m.latency_ms != null ? `${(m.latency_ms / 1000).toFixed(1)} s${m.cache_hit ? " (cached)" : ""}` : "–"}</td>
                    <td>{m.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {out?.effective_routes && (
        <section className="block">
          <h2>Model used for each task</h2>
          <p className="muted small">{out.online_models_allowed ? "Online models are allowed." : `Online models are off: ${out.online_models_reason}.`}</p>
          <dl className="routes">
            {Object.entries(out.effective_routes).map(([route, alias]) => (
              <div key={route}>
                <dt>{route.replace(/_/g, " ")}</dt>
                <dd className={alias ? "" : "bad"}>{alias ?? "No passing model"}</dd>
              </div>
            ))}
          </dl>
          <p className="muted small">Configuration fingerprint <code>{out.config_fingerprint.slice(0, 16)}</code></p>
        </section>
      )}

      {status === "completed" && (
        <div className="actions">
          <button type="button" className="primary" onClick={onContinue}>Continue to step 2: Bulk import</button>
        </div>
      )}
    </section>
  );
}

/** The policy of an existing project, to read. It is changed in the project's settings. */
function PolicyView({ policy, models }: { policy: LLMPolicy; models: ModelInfo[] }) {
  const own = Object.entries(policy.route_overrides);
  return (
    <dl className="policy">
      <div><dt>Data classification</dt><dd>{policy.data_classification.replace(/^./, (c) => c.toUpperCase())}</dd></div>
      <div><dt>Rovo and online models</dt><dd>{cleanPolicy(policy).allow_online ? "Allowed" : "Not allowed"}</dd></div>
      <div><dt>Models in use</dt><dd>{models.map((m) => m.alias).join(", ") || "None"}</dd></div>
      <div><dt>Model per task</dt><dd>{own.length ? own.map(([r, m]) => `${r === "*" ? "every task" : r.replace("document:", "").replace(/_/g, " ")}: ${modelName(m)}`).join(", ") : cleanPolicy(policy).allow_online ? "Rovo, or your own model while Rovo is not ready" : "The first local model that answers"}</dd></div>
    </dl>
  );
}

/** Quarters can be added or removed at any time; the import checklist in step 2 follows them. */
function EditReleases({ workspace, releases, onSaved }: { workspace: Workspace; releases: string[]; onSaved: () => Promise<void> }) {
  const [options, setOptions] = useState(releases);
  const [picked, setPicked] = useState(workspace.releases);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const changed = picked.join() !== workspace.releases.join();
  async function save() {
    setBusy(true);
    setError(null);
    try { await api.setReleases(workspace.id, picked); await onSaved(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <details className="advanced edit-releases">
      <summary>Change or add quarters</summary>
      <QuarterPicker options={options} picked={picked} onOptions={setOptions} onPicked={setPicked} />
      {error && <p className="field__error">{error}</p>}
      <div className="actions">
        <button type="button" className="primary" disabled={busy || !changed || !picked.length} onClick={save}>{busy ? "Saving…" : "Save quarters"}</button>
      </div>
    </details>
  );
}

function Tick({ v, na = false }: { v: boolean | undefined; na?: boolean }) {
  if (na) return <td className="muted">Not tested</td>;
  return <td className={v ? "ok" : "bad"}>{v ? "Yes" : "No"}</td>;
}

interface Readiness {
  config_fingerprint: string;
  integrations: { integration: string; ok: boolean; mode: string; detail: string }[];
  models: {
    alias: string; model: string; locality: string; available: boolean; json_valid: boolean;
    grounded: boolean; passed: boolean; latency_ms: number | null; cache_hit: boolean; detail: string;
  }[];
  effective_routes: Record<string, string | null>;
  online_models_allowed: boolean;
  online_models_reason: string;
}
