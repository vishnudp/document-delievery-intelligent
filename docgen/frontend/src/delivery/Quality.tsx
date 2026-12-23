/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState, type ChangeEvent, type FormEvent } from "react";
import { usePaged } from "../components/Listing";
import { useLoad } from "../components/useLoad";
import { day, di, when, type TestCase } from "./client";
import { confirmThen, fileToBase64, useAct } from "./common";
import { TestProgressView } from "./TestProgress";

const RESULT: Record<string, string> = { passed: "pill--ok", failed: "pill--bad", blocked: "pill--warn", skipped: "" };
const blankCase = { title: "", item_id: "", kind: "manual", priority: "medium", steps: "", expected: "", automation_ref: "" };

/** Phase 4 records, in two places of the cycle: part "testing" (Quality and testing: test progress, test cases, defects, code quality) and
 * part "release" (DevOps and release: release readiness with UAT sign-off, and recorded deployments). */
export function Quality({ ws, can, mods, onDecisions, onConnectors, part = "testing" }: { ws: string; can: Set<string>; mods: Set<string>; onDecisions: () => void; onConnectors?: () => void; part?: "testing" | "release" }) {
  const [archived, setArchived] = useState(false);
  const qa = useLoad(() => di.qa(ws, archived), [ws, archived]);
  const items = useLoad(() => di.items(ws, {}), [ws]);
  const q = useLoad(() => di.quality(ws), [ws]);
  const { act, banner, busy } = useAct(async () => { await Promise.all([qa.reload(), q.reload(), items.reload()]); });
  const [f, setF] = useState(blankCase);
  const [edit, setEdit] = useState<string | null>(null);
  const [rel, setRel] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const write = can.has("qa_work");
  const releases = qa.data?.releases ?? q.data?.releases ?? [];
  const stories = (items.data?.items ?? []).filter((i) => ["story", "requirement", "epic", "bug"].includes(i.kind));
  const save = (e: FormEvent) => {
    e.preventDefault();
    const body = { ...f, item_id: f.item_id || null } as Partial<TestCase>;
    void act(() => (edit ? di.changeCase(ws, edit, body) : di.addCase(ws, body)), edit ? "Test case saved." : "Test case added.").then((r) => { if (r) { setF(blankCase); setEdit(null); } });
  };
  const t = qa.data?.traceability;
  const deploys = usePaged<any>(q.data?.deployments ?? [], "di-deployments", 10);
  return (
    <div>
      {banner}
      {part === "testing" && mods.has("qa") && <TestProgressView ws={ws} can={can} onConnectors={onConnectors} />}
      {part === "testing" && mods.has("qa") && <>
        <h2 className="settings__h">Test cases</h2>
        {qa.data && <p className="small">{Object.entries(qa.data.results).map(([k, n]) => <span key={k} className={`pill ${RESULT[k]}`}>{k} {n}</span>)}
          {t && <span className="muted"> · traceability: {t.covered} of {t.stories} stories have a test case</span>}</p>}
        <label className="small"><input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Show archived test cases</label>
        <div className="table-wrap"><table className="di-items">
          <thead><tr><th>Key</th><th>Title</th><th>Covers</th><th>Kind</th><th>Priority</th><th>Last result</th>{write && <th>Record</th>}<th /></tr></thead>
          <tbody>{(qa.data?.cases ?? []).map((c) => <>
            <tr key={c.id}><td>{c.key}</td><td>{c.title}{c.automation_ref && <div className="muted small">{c.automation_ref}</div>}</td><td>{c.item_key ?? "–"}</td><td>{c.kind}</td><td>{c.priority}</td>
              <td>{c.last ? <><span className={`pill ${RESULT[c.last.result]}`}>{c.last.result}</span> <span className="muted small">{day(c.last.on)} · {c.last.environment}</span></> : "–"}</td>
              {write && <td className="nowrap">{(["passed", "failed", "blocked"] as const).map((r) => <button key={r} type="button" className="small" disabled={busy}
                onClick={() => { const defect = r === "failed" && window.confirm("Raise a defect (a bug work item) for this failure?"); void act(() => di.addRun(ws, c.id, { result: r, release_id: rel || null, raise_defect: defect }), `${c.key}: ${r}${defect ? ", defect raised" : ""}.`); }}>{r}</button>)}</td>}
              <td className="nowrap"><button type="button" className="link" onClick={() => setOpen(open === c.id ? null : c.id)}>{open === c.id ? "Close" : "History"}</button>{" "}
                {write && <><button type="button" className="di-editbtn" onClick={() => { setEdit(c.id); setF({ title: c.title, item_id: c.item_id ?? "", kind: c.kind, priority: c.priority, steps: c.steps, expected: c.expected, automation_ref: c.automation_ref }); }}>Edit</button>{" "}
                  <button type="button" className="link" onClick={() => void act(() => di.changeCase(ws, c.id, { ...c, archived: !c.archived }), c.archived ? "Restored." : "Archived.")}>{c.archived ? "Restore" : "Archive"}</button>{" "}
                  <button type="button" className="link bad" onClick={() => confirmThen(`Delete ${c.key}? Only a case without results can be deleted.`, () => void act(() => di.deleteCase(ws, c.id), "Deleted."))}>Delete</button></>}</td></tr>
            {open === c.id && <tr key={`${c.id}-h`} className="row-open"><td colSpan={8}><CaseHistory ws={ws} id={c.id} write={write} act={act} />{c.steps && <p className="small"><strong>Steps:</strong> {c.steps}</p>}{c.expected && <p className="small"><strong>Expected:</strong> {c.expected}</p>}</td></tr>}
          </>)}</tbody>
        </table></div>
        {write && <p className="small">Results are recorded for release <select aria-label="Release of results" value={rel} onChange={(e) => setRel(e.target.value)}><option value="">none</option>{releases.map((r: any) => <option key={r.id} value={r.id}>{r.name}</option>)}</select></p>}
        {write && <form className="di-inline" onSubmit={save}>
          <input aria-label="Title" placeholder="Test case title" required minLength={3} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} className="di-grow" />
          <select aria-label="Covers" value={f.item_id} onChange={(e) => setF({ ...f, item_id: e.target.value })}><option value="">Covers no item</option>{stories.map((s) => <option key={s.id} value={s.id}>{s.key} {s.title.slice(0, 40)}</option>)}</select>
          <select aria-label="Kind" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option>manual</option><option>automated</option></select>
          <select aria-label="Priority" value={f.priority} onChange={(e) => setF({ ...f, priority: e.target.value })}>{["low", "medium", "high", "critical"].map((p) => <option key={p}>{p}</option>)}</select>
          <input aria-label="Steps" placeholder="Steps" value={f.steps} onChange={(e) => setF({ ...f, steps: e.target.value })} />
          <input aria-label="Expected" placeholder="Expected result" value={f.expected} onChange={(e) => setF({ ...f, expected: e.target.value })} />
          <button type="submit">{edit ? "Save" : "Add"}</button>{edit && <button type="button" className="link" onClick={() => { setEdit(null); setF(blankCase); }}>Cancel</button>}
        </form>}
        {write && mods.has("automation_testing") && <Upload label="Upload automated results (JUnit XML from Playwright, Selenium, Cypress, pytest, Newman)" accept=".xml"
          onFile={async (file) => act(async () => di.testReport(ws, { file_name: file.name, content_base64: await fileToBase64(file), tool: "junit", release_id: rel || null }),
            (r: any) => `${r.tests} tests: ${r.passed} passed, ${r.failed} failed, ${r.skipped} skipped; ${r.new_cases} new automated case(s).`)} />}
        <h2 className="settings__h">Defects</h2>
        {(qa.data?.defects ?? []).length === 0 ? <p className="muted">No bugs.</p> : <ul className="plain-list">{qa.data!.defects.map((b: any) =>
          <li key={b.id}><strong>{b.key}</strong> {b.title} <span className={`pill ${b.priority === "critical" || b.priority === "high" ? "pill--bad" : ""}`}>{b.priority || "–"}</span> <span className="muted small">{b.status}</span></li>)}</ul>}
      </>}
      {part === "release" && mods.has("release") && <Release ws={ws} can={can} mods={mods} releases={releases} act={act} onDecisions={onDecisions} />}
      {part === "testing" && (mods.has("release") || mods.has("sonarqube")) && q.data && <>
        <h2 className="settings__h">Code quality</h2>
        {q.data.measures.length === 0 ? <p className="muted">No figures yet.</p> : <div className="table-wrap"><table className="small">
          <thead><tr><th>When</th><th>Metric</th><th>Value</th><th>Release</th><th>Source</th>{write && <th />}</tr></thead>
          <tbody>{q.data.measures.slice(0, 40).map((m: any) => <tr key={m.id}><td>{when(m.at)}</td><td>{m.metric}</td><td>{m.metric === "quality_gate" ? (m.value ? "passed" : "failed") : m.value}</td>
            <td>{releases.find((r: any) => r.id === m.release_id)?.name ?? "–"}</td><td>{m.source}</td>
            {write && <td><button type="button" className="link bad" onClick={() => void act(() => di.deleteMeasure(ws, m.id), "Removed.")}>remove</button></td>}</tr>)}</tbody></table></div>}
        {write && <Measure metrics={q.data.metrics} releases={releases} onAdd={(b) => act(() => di.addMeasure(ws, b), "Figure recorded.")} />}
        {write && mods.has("sonarqube") && <Upload label="Upload a SonarQube measures export (JSON of api/measures/component)" accept=".json"
          onFile={async (file) => act(async () => di.sonar(ws, { content_base64: await fileToBase64(file), release_id: rel || null }), (r: any) => `Read: ${Object.entries(r.measures).map(([k, v]) => `${k} ${v}`).join(", ")}.`)} />}
      </>}
      {part === "release" && q.data && <>
        {mods.has("cicd") && <>
          <h2 className="settings__h">Deployments</h2>
          {q.data.deployments.length === 0 ? <p className="muted">None recorded.</p> : <div className="table-wrap"><table className="small">
            <thead><tr><th>When</th><th>Environment</th><th>Version</th><th>Status</th><th>Release</th><th>Build</th>{can.has("delivery_configure") && <th />}</tr></thead>
            <tbody>{deploys.rows.map((x: any) => <tr key={x.id}><td>{when(x.at)}</td><td>{x.environment}</td><td>{x.version}</td><td><span className={`pill ${x.status === "succeeded" ? "pill--ok" : "pill--bad"}`}>{x.status}</span></td>
              <td>{releases.find((r: any) => r.id === x.release_id)?.name ?? "–"}</td><td>{x.build_ref}</td>
              {can.has("delivery_configure") && <td><button type="button" className="link bad" onClick={() => void act(() => di.deleteDeployment(ws, x.id), "Removed.")}>remove</button></td>}</tr>)}</tbody></table></div>}
          {q.data.deployments.length > 0 && deploys.pager}
          {can.has("delivery_work") && <Deploy releases={releases} onAdd={(b) => act(() => di.addDeployment(ws, b), "Deployment recorded.")} />}
        </>}
      </>}
    </div>
  );
}

function CaseHistory({ ws, id, write, act }: { ws: string; id: string; write: boolean; act: (f: () => Promise<unknown>, d?: string) => Promise<unknown> }) {
  const { data, reload } = useLoad(() => di.caseRuns(ws, id), [id]);
  return data?.runs.length ? <table className="small"><tbody>{data.runs.map((r) => <tr key={r.id}><td>{day(r.on)}</td><td><span className={`pill ${RESULT[r.result]}`}>{r.result}</span></td><td>{r.environment}</td>
    <td>{r.by} · {r.source}</td><td>{r.note}</td>{write && r.source === "manual" && <td><button type="button" className="link bad" onClick={() => void act(() => di.deleteRun(ws, r.id), "Result removed.").then(reload)}>remove</button></td>}</tr>)}</tbody></table>
    : <p className="muted small">No results yet.</p>;
}

function Upload({ label, accept, onFile }: { label: string; accept: string; onFile: (f: File) => Promise<unknown> }) {
  const [file, setFile] = useState<File | null>(null);
  return <div className="di-inline"><span className="small">{label}</span>
    <input type="file" aria-label={label} accept={accept} onChange={(e: ChangeEvent<HTMLInputElement>) => setFile(e.target.files?.[0] ?? null)} />
    <button type="button" disabled={!file} onClick={() => file && void onFile(file)}>Upload</button></div>;
}

function Measure({ metrics, releases, onAdd }: { metrics: string[]; releases: any[]; onAdd: (b: any) => Promise<unknown> }) {
  const [m, setM] = useState({ metric: metrics[0] ?? "coverage", value: "", release_id: "" });
  return <form className="di-inline" onSubmit={(e) => { e.preventDefault(); void onAdd({ metric: m.metric, value: Number(m.value), release_id: m.release_id || null }).then(() => setM({ ...m, value: "" })); }}>
    <select aria-label="Metric" value={m.metric} onChange={(e) => setM({ ...m, metric: e.target.value })}>{metrics.map((x) => <option key={x}>{x}</option>)}</select>
    <input aria-label="Value" type="number" step="any" required placeholder="Value" value={m.value} onChange={(e) => setM({ ...m, value: e.target.value })} />
    <select aria-label="Release" value={m.release_id} onChange={(e) => setM({ ...m, release_id: e.target.value })}><option value="">No release</option>{releases.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select>
    <button type="submit">Record</button></form>;
}

function Deploy({ releases, onAdd }: { releases: any[]; onAdd: (b: any) => Promise<unknown> }) {
  const [x, setX] = useState({ environment: "staging", version: "", status: "succeeded", build_ref: "", release_id: "" });
  return <form className="di-inline" onSubmit={(e) => { e.preventDefault(); void onAdd({ ...x, release_id: x.release_id || null }); }}>
    <select aria-label="Environment" value={x.environment} onChange={(e) => setX({ ...x, environment: e.target.value })}>{["dev", "qa", "staging", "uat", "production"].map((v) => <option key={v}>{v}</option>)}</select>
    <input aria-label="Version" placeholder="Version" value={x.version} onChange={(e) => setX({ ...x, version: e.target.value })} />
    <select aria-label="Status" value={x.status} onChange={(e) => setX({ ...x, status: e.target.value })}>{["succeeded", "failed", "rolled_back"].map((v) => <option key={v}>{v}</option>)}</select>
    <input aria-label="Build" placeholder="Build or pipeline link" value={x.build_ref} onChange={(e) => setX({ ...x, build_ref: e.target.value })} />
    <select aria-label="Release" value={x.release_id} onChange={(e) => setX({ ...x, release_id: e.target.value })}><option value="">No release</option>{releases.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select>
    <button type="submit">Record</button></form>;
}

/** Gates that count things (findings, defects, sign-offs): their figures are numbers, never a share. */
const COUNT_GATES = new Set(["defects", "uat", "security"]);
const gateFigure = (key: string, x: unknown) => (typeof x === "number" && x <= 1 && !COUNT_GATES.has(key) ? `${Math.round(x * 100)}%` : String(x));

function Release({ ws, can, mods, releases, act, onDecisions }: { ws: string; can: Set<string>; mods: Set<string>; releases: any[]; act: any; onDecisions: () => void }) {
  const [rel, setRel] = useState("");
  const r = useLoad(() => (rel ? di.readiness(ws, rel) : Promise.resolve(null)), [ws, rel]);
  const [who, setWho] = useState("");
  const run = (f: () => Promise<unknown>, d?: string) => act(f, d).then(() => r.reload());
  return (
    <section>
      <h2 className="settings__h">Release readiness</h2>
      <select aria-label="Release to check" value={rel} onChange={(e) => setRel(e.target.value)}><option value="">Choose a release</option>{releases.map((x) => <option key={x.id} value={x.id}>{x.name} ({x.status})</option>)}</select>
      {r.data && <>
        <p className="di-big">{r.data.all_passed ? <span className="pill pill--ok">ALL GATES PASS</span> : <span className="pill pill--bad">NOT READY</span>} <span className="muted small">{r.data.release} · {r.data.status}</span></p>
        <div className="table-wrap"><table><thead><tr><th>Gate</th><th>Result</th><th>Needed</th><th>How</th></tr></thead>
          <tbody>{r.data.gates.map((g) => <tr key={g.key}><td>{g.title}</td><td><span className={`pill ${g.passed ? "pill--ok" : "pill--bad"}`}>{g.passed ? "passes" : "fails"}</span> {gateFigure(g.key, g.value ?? "–")}</td>
            <td>{gateFigure(g.key, g.need)}</td><td className="small muted">{g.how}</td></tr>)}</tbody></table></div>
        <p className="muted small">The gates are settings (qa.gate_*) in Settings.</p>
        {can.has("delivery_work") && r.data.status !== "closed" && <button type="button" onClick={() => void run(() => di.runAgent(ws, "release_readiness", { period_id: rel, propose: true }),
          r.data!.all_passed ? "Checked: approving the release is proposed in Decisions." : "Checked: some gates fail; nothing proposed.")}>Check and propose the release</button>}{" "}
        <button type="button" className="link" onClick={onDecisions}>Open Decisions</button>
        {mods.has("uat") && <>
          <h3 className="settings__h">UAT sign-off</h3>
          {r.data.uat.length === 0 ? <p className="muted small">No stakeholders named.</p> : <ul className="plain-list">{r.data.uat.map((s: any) => <li key={s.id}>
            <strong>{s.stakeholder}</strong> <span className={`pill ${s.status === "approved" ? "pill--ok" : s.status === "rejected" ? "pill--bad" : ""}`}>{s.status}</span>{s.note && <span className="muted small"> {s.note}</span>}{" "}
            {s.status !== "approved" && <button type="button" className="small" onClick={() => void run(() => di.signUat(ws, s.id, "approved", window.prompt("Note (optional)") ?? ""), "Signed off.")}>Approve</button>}{" "}
            {s.status !== "rejected" && <button type="button" className="small" onClick={() => { const why = window.prompt("Why is UAT rejected?"); if (why) void run(() => di.signUat(ws, s.id, "rejected", why), "Rejected."); }}>Reject</button>}{" "}
            {s.status === "pending" && can.has("delivery_work") && <button type="button" className="link bad" onClick={() => void run(() => di.deleteUat(ws, s.id), "Removed.")}>remove</button>}
          </li>)}</ul>}
          <p className="muted small">Each stakeholder signs for themselves; a release manager can record it for them.</p>
          {can.has("delivery_work") && <form className="di-inline" onSubmit={(e) => { e.preventDefault(); void run(() => di.addUat(ws, rel, who), "Stakeholder added.").then(() => setWho("")); }}>
            <input aria-label="Stakeholder" placeholder="User name of the stakeholder" required value={who} onChange={(e) => setWho(e.target.value)} /><button type="submit">Add</button></form>}
        </>}
      </>}
    </section>
  );
}
