import { useState, type ChangeEvent, type ComponentType, type FormEvent } from "react";
import { request, send } from "../../api";
import { useLoad } from "../../components/useLoad";
import { fileToBase64, useAct } from "../common";

/*
 * Record forms of the pipeline insights (backend/app/delivery/intel/pipeline*.py), shown under the insight they feed. Key: the insight key.
 *   cicd_intelligence      where builds come from, and a JSON upload of builds
 *   test_orchestration     test suites with Start, the add/edit form, latest runs and "Start requested runs"
 *   security_intelligence  scanner report upload (preview → record) and the status of findings
 */

type Props = { ws: string; can: Set<string>; onChanged: () => void };
const base = (ws: string) => `/api/projects/${ws}/delivery`;

interface Counts { [k: string]: number }
interface BuildUpload { applied: boolean; counts: Counts; rows: { row: number; status: string; problem?: string; pipeline?: string }[] }

interface Job {
  id: string; suite_id: string; suite: string | null; trigger: string; status: string; environment: string; version: string;
  totals: { passed?: number; failed?: number; skipped?: number; total?: number }; url: string; mock: boolean; note: string;
  requested_by: string; requested_at: string; finished_at: string | null; minutes: number | null;
}
interface Suite {
  id: string; name: string; tool: string; target: string; ref: string; environment: string; kind: string; after_deploy: boolean; active: boolean;
  waiting: number; last: Job | null;
}
interface SuiteForm { name: string; tool: string; target: string; ref: string; environment: string; kind: string; after_deploy: boolean; active: boolean }

interface SecUpload {
  tool: string; component: string; applied: boolean; counts: Counts; by_severity: Counts;
  rows: { identifier: string; package: string; severity: string; title: string; fixed_in: string; status: string }[];
  fixed: { identifier: string; package: string; severity: string }[];
}
interface SecFinding {
  id: string; tool: string; category: string; severity: string; identifier: string; title: string; package: string; fixed_in: string; component: string;
  status: string; found_on: string; note: string; url: string; age_days: number; overdue: boolean;
}

const PILL: Record<string, string> = {
  passed: "pill--ok", succeeded: "pill--ok", running: "pill--warn", requested: "pill--warn", failed: "pill--bad", error: "pill--bad",
  critical: "pill--bad", high: "pill--bad", medium: "pill--warn", low: "", open: "pill--warn", fixed: "pill--ok", accepted: "", false_positive: "",
};
const pill = (word: string) => <span className={`pill ${PILL[word] ?? ""}`}>{word.replace(/_/g, " ")}</span>;
const when = (s: string | null) => (s ? s.slice(0, 16).replace("T", " ") : "–");
const tally = (c: Counts) => Object.entries(c).filter(([, n]) => n).map(([k, n]) => `${n} ${k}`).join(", ") || "nothing";

// ------------------------------------------------------------------ CI/CD intelligence

function CicdExtras({ ws, can, onChanged }: Props) {
  const [file, setFile] = useState<{ name: string; b64: string } | null>(null);
  const [preview, setPreview] = useState<BuildUpload | null>(null);
  const { act, banner, busy } = useAct();
  const upload = (apply: boolean, f = file) => request<BuildUpload>(`${base(ws)}/builds/upload`, send("POST", { file_name: f?.name, content_base64: f?.b64, apply }));
  const pick = async (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    const x = { name: f.name, b64: await fileToBase64(f) };
    setFile(x);
    setPreview((await act(() => upload(false, x))) ?? null);
  };
  const apply = async () => {
    const r = await act(() => upload(true), (x) => `Recorded: ${tally(x.counts)}.`);
    if (r) { setPreview(null); setFile(null); onChanged(); }
  };
  const errors = preview?.rows.filter((r) => r.status === "error") ?? [];
  return (
    <section className="ins-records">
      <h3>Where the builds come from</h3>
      <p className="small muted">
        Add a connector under <strong>Import → Connectors</strong>: GitHub Actions, Jenkins or GitLab. Every run it pulls becomes a build here, and the runs
        that deploy also become deployments. Other CI systems can send each build to <code>POST …/delivery/builds</code>, or you can upload a JSON array of builds
        (pipeline, status, started_at, and if known branch, commit_sha, duration_s, failed_stage, url).
      </p>
      {banner}
      {can.has("qa_work") && <>
        <label className="btn btn--ghost">Upload builds (JSON)<input type="file" accept=".json,application/json" hidden onChange={(e) => void pick(e)} disabled={busy} /></label>
        {preview && <div>
          <p className="small"><strong>{file?.name}</strong>: {tally(preview.counts)}.</p>
          {errors.length > 0 && <ul className="small">{errors.slice(0, 8).map((e) => <li key={e.row}>Row {e.row}: {e.problem}</li>)}
            {errors.length > 8 && <li>… and {errors.length - 8} more</li>}</ul>}
          <button type="button" className="btn" disabled={busy || !preview.rows.some((r) => r.status === "new" || r.status === "updated")} onClick={() => void apply()}>Record the builds</button>{" "}
          <button type="button" className="btn btn--ghost" onClick={() => { setPreview(null); setFile(null); }}>Cancel</button>
        </div>}
      </>}
    </section>
  );
}

// ------------------------------------------------------------------ automated test orchestration

const EMPTY: SuiteForm = { name: "", tool: "github_actions", target: "", ref: "main", environment: "qa", kind: "regression", after_deploy: false, active: true };
const TARGET_HINT: Record<string, string> = { github_actions: "owner/repository:workflow.yml", jenkins: "folder/job", gitlab: "group/project" };

function SuiteEditor({ ws, initial, id, onDone, onCancel }: { ws: string; initial: SuiteForm; id: string | null; onDone: () => void; onCancel: () => void }) {
  const [f, setF] = useState<SuiteForm>(initial);
  const { act, banner, busy } = useAct();
  const set = <K extends keyof SuiteForm>(k: K, v: SuiteForm[K]) => setF((x) => ({ ...x, [k]: v }));
  const save = async (e: FormEvent) => {
    e.preventDefault();
    const r = await act(() => request<Suite>(id ? `${base(ws)}/test-suites/${id}` : `${base(ws)}/test-suites`, send(id ? "PUT" : "POST", f)), "Saved.");
    if (r) onDone();
  };
  return (
    <form className="ins-form" onSubmit={(e) => void save(e)}>
      {banner}
      <label>Name<input value={f.name} onChange={(e) => set("name", e.target.value)} required maxLength={120} /></label>
      <label>Tool<select value={f.tool} onChange={(e) => set("tool", e.target.value)}>
        <option value="github_actions">GitHub Actions</option><option value="jenkins">Jenkins</option><option value="gitlab">GitLab</option></select></label>
      <label>Target<input value={f.target} onChange={(e) => set("target", e.target.value)} placeholder={TARGET_HINT[f.tool]} required maxLength={300} /></label>
      <label>Branch<input value={f.ref} onChange={(e) => set("ref", e.target.value)} required maxLength={200} /></label>
      <label>Environment<input value={f.environment} onChange={(e) => set("environment", e.target.value)} required maxLength={40} /></label>
      <label>Kind<select value={f.kind} onChange={(e) => set("kind", e.target.value)}>
        {["smoke", "regression", "api", "ui", "performance", "security"].map((k) => <option key={k} value={k}>{k}</option>)}</select></label>
      <label><input type="checkbox" checked={f.after_deploy} onChange={(e) => set("after_deploy", e.target.checked)} /> Request a run when a deployment to this environment succeeds</label>
      {id && <label><input type="checkbox" checked={f.active} onChange={(e) => set("active", e.target.checked)} /> Active</label>}
      <div>
        <button type="submit" className="btn" disabled={busy}>{id ? "Save the suite" : "Add the suite"}</button>{" "}
        <button type="button" className="btn btn--ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function TestExtras({ ws, can, onChanged }: Props) {
  const suites = useLoad(() => request<{ suites: Suite[] }>(`${base(ws)}/test-suites`), [ws]);
  const jobs = useLoad(() => request<{ jobs: Job[] }>(`${base(ws)}/test-jobs?limit=20`), [ws]);
  const reload = async () => { await Promise.all([suites.reload(), jobs.reload()]); onChanged(); };
  const { act, banner, busy } = useAct(reload);
  const [editing, setEditing] = useState<{ id: string | null; form: SuiteForm } | null>(null);
  const may = can.has("qa_work");
  const list = suites.data?.suites ?? [];
  const waiting = list.reduce((n, s) => n + s.waiting, 0);
  const start = (s: Suite) => act(() => request<Job>(`${base(ws)}/test-suites/${s.id}/run`, send("POST", {})),
    (j) => j.status === "running" ? `${s.name} started${j.mock ? " (demonstration mode: nothing ran in CI)" : ""}.` : `${s.name} did not start: ${j.note}`);
  const startWaiting = () => act(() => request<{ started: number; errors: number }>(`${base(ws)}/test-jobs/start-requested`, send("POST", {})),
    (r) => `${r.started} run(s) started${r.errors ? `, ${r.errors} could not start` : ""}.`);
  const remove = (s: Suite) => {
    if (!window.confirm(`Delete the suite ${s.name}? A suite with runs is switched off instead.`)) return;
    void act(() => request<{ switched_off: boolean }>(`${base(ws)}/test-suites/${s.id}`, send("DELETE")), (r) => r.switched_off ? "It has runs, so it was switched off." : "Deleted.");
  };
  return (
    <section className="ins-records">
      <h3>Test suites</h3>
      <p className="small muted">Starting a suite asks the CI system to run it now; that is recorded. Without CI credentials on the server it runs in
        demonstration mode and starts nothing. Runs requested after a deployment wait until someone presses Start requested runs.</p>
      {banner}
      {(suites.error || jobs.error) && <div className="notice notice--error">{suites.error || jobs.error}</div>}
      {list.length === 0 ? <p className="muted small">No test suites yet.</p> :
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Suite</th><th>Tool</th><th>Target</th><th>Environment</th><th>Last run</th><th>Waiting</th><th /></tr></thead>
          <tbody>{list.map((s) => <tr key={s.id} className={s.active ? "" : "muted"}>
            <td>{s.name}{s.after_deploy && <span className="small muted"> · after deploy</span>}{!s.active && <span className="small"> (off)</span>}</td>
            <td>{s.tool.replace("_", " ")}</td><td className="small">{s.target} @ {s.ref}</td><td>{s.environment}</td>
            <td>{s.last ? <>{pill(s.last.status)} <span className="small">{when(s.last.requested_at)}</span></> : <span className="muted small">never</span>}</td>
            <td>{s.waiting || ""}</td>
            <td>{may && <>
              <button type="button" className="btn" disabled={busy || !s.active} onClick={() => void start(s)}>Start</button>{" "}
              <button type="button" className="btn btn--ghost" onClick={() => setEditing({ id: s.id, form: { name: s.name, tool: s.tool, target: s.target, ref: s.ref,
                environment: s.environment, kind: s.kind, after_deploy: s.after_deploy, active: s.active } })}>Edit</button>{" "}
              <button type="button" className="btn btn--danger" disabled={busy} onClick={() => remove(s)}>Delete</button></>}</td>
          </tr>)}</tbody>
        </table></div>}
      {may && <p>
        {!editing && <button type="button" className="btn btn--ghost" onClick={() => setEditing({ id: null, form: EMPTY })}>Add a test suite</button>}{" "}
        {waiting > 0 && <button type="button" className="btn" disabled={busy} onClick={() => void startWaiting()}>Start requested runs ({waiting})</button>}
      </p>}
      {editing && <SuiteEditor key={editing.id ?? "new"} ws={ws} id={editing.id} initial={editing.form} onCancel={() => setEditing(null)}
        onDone={() => { setEditing(null); void reload(); }} />}
      <h3>Latest runs</h3>
      {(jobs.data?.jobs ?? []).length === 0 ? <p className="muted small">No runs yet.</p> :
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Suite</th><th>Status</th><th>Environment</th><th>Version</th><th>Started by</th><th>Requested</th><th>Totals</th><th /></tr></thead>
          <tbody>{(jobs.data?.jobs ?? []).map((j) => <tr key={j.id}>
            <td>{j.suite}</td><td>{pill(j.status)}{j.mock && <span className="small muted"> demo</span>}</td><td>{j.environment}</td><td>{j.version || "–"}</td>
            <td className="small">{j.trigger === "after_deploy" ? "a deployment" : j.requested_by}</td><td className="small">{when(j.requested_at)}</td>
            <td className="small">{j.totals.total ? `${j.totals.passed ?? 0} passed, ${j.totals.failed ?? 0} failed, ${j.totals.skipped ?? 0} skipped` : (j.status === "error" ? j.note : "–")}</td>
            <td>{j.url && <a href={j.url} target="_blank" rel="noreferrer" className="small">Open</a>}</td>
          </tr>)}</tbody>
        </table></div>}
    </section>
  );
}

// ------------------------------------------------------------------ security intelligence

function SecurityUpload({ ws, onDone }: { ws: string; onDone: () => void }) {
  const [file, setFile] = useState<{ name: string; b64: string } | null>(null);
  const [component, setComponent] = useState("");
  const [preview, setPreview] = useState<SecUpload | null>(null);
  const { act, banner, busy } = useAct();
  const upload = (apply: boolean, f = file) =>
    request<SecUpload>(`${base(ws)}/security/upload`, send("POST", { file_name: f?.name, content_base64: f?.b64, component, apply }));
  const pick = async (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    const x = { name: f.name, b64: await fileToBase64(f) };
    setFile(x);
    setPreview((await act(() => upload(false, x))) ?? null);
  };
  const apply = async () => {
    const r = await act(() => upload(true), (x) => `Recorded from ${x.tool}: ${tally(x.counts)}.`);
    if (r) { setPreview(null); setFile(null); onDone(); }
  };
  return (
    <div>
      {banner}
      <div className="ins-form">
        <label>Component (service, image or repository; optional)<input value={component} onChange={(e) => setComponent(e.target.value)} maxLength={200} /></label>
        <label className="btn btn--ghost">Upload a scanner report<input type="file" accept=".json,.sarif,application/json" hidden onChange={(e) => void pick(e)} disabled={busy} /></label>
      </div>
      <p className="small muted">Trivy JSON, OWASP Dependency-Check JSON, npm audit JSON or SARIF 2.1 (CodeQL, Semgrep…). Findings of the same tool and component
        that a new report no longer has are marked fixed.</p>
      {preview && <div>
        <p className="small"><strong>{file?.name}</strong> ({preview.tool}, {preview.component}): {preview.counts.new} new, {preview.counts.known} known,
          {" "}{preview.counts.reopened} back again, {preview.counts.fixed} would be marked fixed. By severity: {tally(preview.by_severity)}.</p>
        <button type="button" className="btn" disabled={busy} onClick={() => void apply()}>Record the findings</button>{" "}
        <button type="button" className="btn btn--ghost" onClick={() => { setPreview(null); setFile(null); }}>Cancel</button>
      </div>}
    </div>
  );
}

function FindingStatus({ ws, f, decide, work, onDone }: { ws: string; f: SecFinding; decide: boolean; work: boolean; onDone: () => void }) {
  const [status, setStatus] = useState("");
  const [note, setNote] = useState("");
  const { act, banner, busy } = useAct();
  const choices = [...(work ? [["fixed", "Fixed"], ["open", "Open again"]] : []), ...(decide ? [["accepted", "Accept the risk"], ["false_positive", "False positive"]] : [])]
    .filter(([v]) => v !== f.status);
  if (!choices.length) return null;
  const save = async (e: FormEvent) => {
    e.preventDefault();
    const r = await act(() => request<SecFinding>(`${base(ws)}/security/findings/${f.id}`, send("PUT", { status, note })));
    if (r) { setStatus(""); setNote(""); onDone(); }
  };
  return (
    <form className="ins-form" onSubmit={(e) => void save(e)}>
      {banner}
      <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label={`New status of ${f.identifier}`}>
        <option value="">Change…</option>{choices.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
      {status && <>
        <input value={note} onChange={(e) => setNote(e.target.value)} placeholder={status === "accepted" || status === "false_positive" ? "Why (required)" : "Note"}
          required={status === "accepted" || status === "false_positive"} minLength={status === "accepted" || status === "false_positive" ? 3 : 0} maxLength={2000} />
        <button type="submit" className="btn" disabled={busy}>Save</button></>}
    </form>
  );
}

function SecurityExtras({ ws, can, onChanged }: Props) {
  const [show, setShow] = useState("open");
  const list = useLoad(() => request<{ findings: SecFinding[]; can_decide: boolean }>(`${base(ws)}/security/findings?status=${show}&limit=200`), [ws, show]);
  const reload = () => { void list.reload(); onChanged(); };
  const work = can.has("qa_work");
  const decide = can.has("release_approve");
  const rows = list.data?.findings ?? [];
  return (
    <section className="ins-records">
      <h3>Security findings</h3>
      <p className="small muted">Dependabot alerts come from the connector under <strong>Import → Connectors</strong>. Accepting a risk or calling a finding a
        false positive needs the permission to approve releases and a reason.</p>
      {work && <SecurityUpload ws={ws} onDone={reload} />}
      {list.error && <div className="notice notice--error">{list.error}</div>}
      <label className="small">Show <select value={show} onChange={(e) => setShow(e.target.value)}>
        <option value="open">open</option><option value="accepted">accepted risks</option><option value="false_positive">false positives</option>
        <option value="fixed">fixed</option><option value="">all</option></select></label>
      {rows.length === 0 ? <p className="muted small">No findings to show.</p> :
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Severity</th><th>Finding</th><th>Package or file</th><th>Fix</th><th>Component</th><th>Found</th><th>Status</th>{(work || decide) && <th />}</tr></thead>
          <tbody>{rows.map((f) => <tr key={f.id}>
            <td>{pill(f.severity)}</td>
            <td>{f.url ? <a href={f.url} target="_blank" rel="noreferrer">{f.identifier}</a> : f.identifier}<div className="small muted">{f.title}</div></td>
            <td className="small">{f.package}</td><td className="small">{f.fixed_in || "–"}</td><td className="small">{f.component}</td>
            <td className="small">{f.found_on}{f.overdue && <> {pill("overdue")}</>}</td>
            <td>{pill(f.status)}{f.note && <div className="small muted">{f.note.split("\n").slice(-1)[0]}</div>}</td>
            {(work || decide) && <td><FindingStatus ws={ws} f={f} work={work} decide={decide} onDone={reload} /></td>}
          </tr>)}</tbody>
        </table></div>}
    </section>
  );
}

export const EXTRAS: Record<string, ComponentType<Props>> = {
  cicd_intelligence: CicdExtras,
  test_orchestration: TestExtras,
  security_intelligence: SecurityExtras,
};
