import { useEffect, useState, type ChangeEvent, type ComponentType } from "react";
import { request, send } from "../../api";
import { fileToBase64, useAct } from "../common";

/** Record forms of test automation intelligence (backend/app/delivery/intel/eng_tests.py), shown under the insight test_automation:
 *  a report upload (preview, then record), test case generation from acceptance criteria (preview, then save the picked ones), and the
 *  evidence pack of a failed result, opened from the links of the insight's tables (#ws-…/delivery/engineering/evidence/{run id}). */

type Props = { ws: string; can: Set<string>; onChanged: () => void };
type Row = { ref: string; title: string; result: string; duration_ms: number | null; error: string; story: string; case: string; status: string; flaky: boolean; browser: string };
type LoadRow = { label: string; samples: number; errors: number; p95_ms: number | null; mean_ms: number | null; throughput: number | null; status: string };
type Upload = { tool: string; kind: "tests" | "load"; run_ref: string; rows: Row[]; load: LoadRow[]; counts: Record<string, number>; applied: boolean };
type Case = { item_id: string; item_key: string; title: string; steps: string; expected: string; priority: string; variant: string; exists: boolean };
type Generated = { cases: Case[]; without_criteria: { item_key: string; title: string }[]; period: { name: string } | null };
type Item = { id: string; key: string; title: string };
type Pack = { run_id: string; result: string; defect_id: string | null; markdown: string; test: { key: string; title: string } };

const TOOLS = ["auto", "playwright", "cypress", "selenium", "junit", "testng", "pytest", "newman", "browserstack", "jmeter", "k6"];
const base = (ws: string) => `/api/projects/${ws}/delivery/test-automation`;
const pill = (s: string) => (s === "failed" ? "pill--bad" : s === "passed" ? "pill--ok" : "");

function ReportUpload({ ws, can, onChanged }: Props) {
  const [tool, setTool] = useState("auto");
  const [environment, setEnvironment] = useState("qa");
  const [file, setFile] = useState<{ name: string; b64: string } | null>(null);
  const [preview, setPreview] = useState<Upload | null>(null);
  const { act, banner, busy, setProblem } = useAct();
  const call = (f: { name: string; b64: string }, apply: boolean) =>
    request<Upload>(`${base(ws)}/upload`, send("POST", { file_name: f.name, content_base64: f.b64, tool, environment, apply }));
  const pick = async (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    if (f.size > 14 * 1024 * 1024) { setProblem("The file is larger than 14 MB. Split it."); return; }
    const next = { name: f.name, b64: await fileToBase64(f) };
    setFile(next);
    setPreview((await act(() => call(next, false))) ?? null);
  };
  const record = async () => {
    if (!file) return;
    const r = await act(() => call(file, true), (x) => x.kind === "load"
      ? `Recorded ${x.counts["load new"] ?? 0} load label(s); ${x.counts["load recorded already"] ?? 0} were recorded already.`
      : `Recorded ${(x.counts["new case"] ?? 0) + (x.counts.result ?? 0)} result(s); ${x.counts["recorded already"] ?? 0} were recorded already.`);
    if (r) { setFile(null); setPreview(null); onChanged(); }
  };
  const c = preview?.counts ?? {};
  const nothing = !preview || (preview.kind === "tests" ? !(c["new case"] || c.result) : !c["load new"]);
  return (
    <section className="ins-records">
      <h3>Upload a test report</h3>
      <p className="muted small">Playwright or Cypress (mochawesome) JSON, Newman JSON, JUnit or TestNG XML (Selenium, pytest…), BrowserStack sessions JSON,
        or a load test: JMeter JTL (CSV or XML) or a k6 summary. Nothing in the file is run. BrowserStack can also be pulled: Import → Connectors.</p>
      {banner}
      {can.has("qa_work") ? <>
        <div className="row">
          <label>Tool <select value={tool} onChange={(e) => setTool(e.target.value)} disabled={busy}>
            {TOOLS.map((t) => <option key={t} value={t}>{t === "auto" ? "recognise from the file" : t}</option>)}</select></label>{" "}
          <label>Environment <input value={environment} maxLength={40} onChange={(e) => setEnvironment(e.target.value)} disabled={busy} /></label>{" "}
          <label className="btn btn--ghost">Choose a report<input type="file" accept=".json,.xml,.jtl,.csv" hidden disabled={busy} onChange={(e) => void pick(e)} /></label>
        </div>
        {preview && file && <>
          <p className="small" role="status"><strong>{file.name}</strong> ({preview.tool}):{" "}
            {preview.kind === "tests"
              ? `${preview.rows.length} test(s): ${c.passed ?? 0} passed, ${c.failed ?? 0} failed, ${c.skipped ?? 0} skipped, ${c.flaky ?? 0} flaky; ${c["new case"] ?? 0} new case(s), ${c["recorded already"] ?? 0} recorded already.`
              : `${preview.load.length} label(s), ${c["load recorded already"] ?? 0} recorded already.`}</p>
          <div className="table-wrap"><table className="table">
            {preview.kind === "tests" ? <>
              <thead><tr><th>Test</th><th>Story</th><th>Browser</th><th>Result</th><th>ms</th><th>Error</th><th>State</th></tr></thead>
              <tbody>{[...preview.rows].sort((a, b) => Number(b.result === "failed") - Number(a.result === "failed")).slice(0, 50).map((r) => <tr key={r.ref}>
                <td>{r.title}{r.flaky && <> <span className="pill pill--warn">flaky</span></>}</td><td>{r.story}</td><td>{r.browser}</td>
                <td><span className={`pill ${pill(r.result)}`}>{r.result}</span></td><td>{r.duration_ms ?? ""}</td><td className="small">{r.error}</td><td>{r.status}</td></tr>)}</tbody>
            </> : <>
              <thead><tr><th>Label</th><th>Samples</th><th>Errors</th><th>Mean ms</th><th>p95 ms</th><th>Per second</th><th>State</th></tr></thead>
              <tbody>{preview.load.map((r) => <tr key={r.label}><td>{r.label}</td><td>{r.samples}</td><td>{r.errors}</td><td>{r.mean_ms ?? ""}</td>
                <td>{r.p95_ms ?? ""}</td><td>{r.throughput ?? ""}</td><td>{r.status}</td></tr>)}</tbody>
            </>}
          </table></div>
          {preview.rows.length > 50 && <p className="muted small">… and {preview.rows.length - 50} more.</p>}
          <button type="button" className="btn" disabled={busy || nothing} onClick={() => void record()}>Record</button>{" "}
          <button type="button" className="btn btn--ghost" disabled={busy} onClick={() => { setFile(null); setPreview(null); }}>Cancel</button>
        </>}
      </> : <p className="muted small">Uploading test reports needs the permission to do QA work.</p>}
    </section>
  );
}

function GenerateCases({ ws, can, onChanged }: Props) {
  const [items, setItems] = useState<Item[]>([]);
  const [target, setTarget] = useState("");
  const [got, setGot] = useState<Generated | null>(null);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const { act, banner, busy } = useAct();
  useEffect(() => {
    if (!can.has("qa_work")) return;
    request<{ items: Item[] }>(`/api/projects/${ws}/delivery/items?kind=story&limit=500`).then((r) => setItems(r.items)).catch(() => setItems([]));
  }, [ws, can]);
  if (!can.has("qa_work")) return null;
  const generate = async () => {
    const r = await act(() => request<Generated>(`${base(ws)}/generate`, send("POST", target ? { item_id: target } : {})));
    if (r) { setGot(r); setPicked(new Set(r.cases.map((x, n) => (x.exists ? -1 : n)).filter((n) => n >= 0 && r.cases[n].variant === "positive"))); }
  };
  const save = async () => {
    if (!got) return;
    const cases = got.cases.filter((_, n) => picked.has(n)).map(({ item_id, title, steps, expected, priority }) => ({ item_id, title, steps, expected, priority }));
    const r = await act(() => request<{ saved: unknown[]; already: number }>(`${base(ws)}/generate/apply`, send("POST", { cases })),
      (x) => `Saved ${x.saved.length} test case(s)${x.already ? `; ${x.already} existed already` : ""}.`);
    if (r) { setGot(null); onChanged(); }
  };
  const toggle = (n: number) => setPicked((s) => { const t = new Set(s); if (t.has(n)) t.delete(n); else t.add(n); return t; });
  return (
    <section className="ins-records">
      <h3>Generate test cases</h3>
      <p className="muted small">From each story's acceptance criteria, by rules: a positive case per criterion (Given/When/Then), negative cases for input,
        limits and permissions, and boundary cases for numbers. Nothing is saved until you pick cases and press Save.</p>
      {banner}
      <div className="row">
        <label>For <select value={target} onChange={(e) => setTarget(e.target.value)} disabled={busy}>
          <option value="">the stories of the running sprint</option>
          {items.map((i) => <option key={i.id} value={i.id}>{i.key} {i.title}</option>)}</select></label>{" "}
        <button type="button" className="btn btn--ghost" disabled={busy} onClick={() => void generate()}>Generate</button>
      </div>
      {got && <>
        {got.without_criteria.length > 0 && <p className="muted small">No acceptance criteria: {got.without_criteria.map((x) => x.item_key).join(", ")}.</p>}
        {got.cases.length === 0 ? <p className="muted small">No cases to propose.</p> : <>
          <div className="table-wrap"><table className="table">
            <thead><tr><th scope="col">Save</th><th>Story</th><th>Kind</th><th>Title</th><th>Expected</th></tr></thead>
            <tbody>{got.cases.map((x, n) => <tr key={n}>
              <td><input type="checkbox" aria-label={`Save ${x.title}`} checked={picked.has(n)} disabled={busy || x.exists} onChange={() => toggle(n)} /></td>
              <td>{x.item_key}</td><td>{x.variant}{x.exists && <span className="muted"> (exists)</span>}</td><td>{x.title}</td><td className="small">{x.expected}</td></tr>)}</tbody>
          </table></div>
          <button type="button" className="btn" disabled={busy || picked.size === 0} onClick={() => void save()}>Save selected ({picked.size})</button>{" "}
          <button type="button" className="btn btn--ghost" disabled={busy} onClick={() => setGot(null)}>Cancel</button>
        </>}
      </>}
    </section>
  );
}

const RUN = /\/evidence\/([A-Za-z0-9-]{8,64})$/;

function EvidencePack({ ws, can, onChanged }: Props) {
  const [pack, setPack] = useState<Pack | null>(null);
  const { act, banner, busy } = useAct();
  useEffect(() => {
    const open = () => {
      const m = window.location.hash.match(RUN);
      if (m) void act(() => request<Pack>(`${base(ws)}/evidence/${m[1]}`)).then((p) => p && setPack(p));
    };
    open();
    window.addEventListener("hashchange", open);
    return () => window.removeEventListener("hashchange", open);
  }, [ws]); // eslint-disable-line react-hooks/exhaustive-deps
  const defect = async () => {
    if (!pack) return;
    const r = await act(() => request<{ defect: { key: string } }>(`${base(ws)}/evidence/${pack.run_id}/defect`, send("POST", {})), (x) => `Defect ${x.defect.key} raised.`);
    if (r) { setPack({ ...pack, defect_id: r.defect.key }); onChanged(); }
  };
  return (
    <section className="ins-records" aria-live="polite">
      <h3>Defect evidence</h3>
      {banner}
      {!pack ? <p className="muted small">Evidence packs open from the Evidence links in the tables above (regressions, API tests, failing without a defect):
        error, stack, screenshot, trace and video links, browser, deployment and the code changes since the test last passed.</p> : <>
        <pre className="small" style={{ whiteSpace: "pre-wrap" }}>{pack.markdown}</pre>
        {pack.result === "failed" && !pack.defect_id && can.has("qa_work") &&
          <button type="button" className="btn" disabled={busy} onClick={() => void defect()}>Raise a defect with this evidence</button>}{" "}
        <button type="button" className="btn btn--ghost" onClick={() => setPack(null)}>Close</button>
      </>}
    </section>
  );
}

function TestAutomation(p: Props) {
  return <><ReportUpload {...p} /><GenerateCases {...p} /><EvidencePack {...p} /></>;
}

export const EXTRAS: Record<string, ComponentType<Props>> = { test_automation: TestAutomation };
