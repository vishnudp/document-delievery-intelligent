import { useMemo, useState, type ChangeEvent } from "react";
import { matches, SearchBox, usePaged } from "../components/Listing";
import { useLoad } from "../components/useLoad";
import { di, type SheetResult, type TestDay, type TestFeature, type TestProgress as Progress } from "./client";
import { fileToBase64, useAct } from "./common";
import "./testProgress.css";

/*
 * Daily test progress of a sprint (app/delivery/test_progress.py): what the QA team used to put together every morning from their sheets
 * and Jira. On Quality and release in full, and as a card on the project overview.
 */

const pct = (x: number | null | undefined) => (x == null ? "–" : `${Math.round(x * 100)}%`);
const today = () => new Date().toISOString().slice(0, 10);
const STATUS: Record<TestFeature["status"], string> = { blocked: "pill--bad", behind: "pill--warn", "on track": "pill--ok", done: "pill--ok" };

function Delta({ x }: { x: number | null | undefined }) {
  if (!x) return null;
  return <span className={`tp-delta ${x > 0 ? "tp-delta--up" : "tp-delta--down"}`}>{x > 0 ? "+" : ""}{Math.round(x * 100)} pts</span>;
}

/** Executed and passed shares of one feature as one bar: passed, failed, blocked, not run. */
function Bar({ f }: { f: { cases: number; passed: number; failed: number; blocked: number; not_run: number; skipped: number } }) {
  if (!f.cases) return <span className="muted">–</span>;
  const part = (n: number, cls: string, label: string) => n > 0 && <span className={`tp-bar__part tp-bar__part--${cls}`} style={{ flexGrow: n }} title={`${label}: ${n}`} />;
  return <span className="tp-bar" role="img" aria-label={`${f.passed} passed, ${f.failed} failed, ${f.blocked} blocked, ${f.not_run} not run of ${f.cases}`}>
    {part(f.passed, "passed", "Passed")}{part(f.failed, "failed", "Failed")}{part(f.blocked, "blocked", "Blocked")}{part(f.skipped, "skipped", "Skipped")}{part(f.not_run, "notrun", "Not run")}
  </span>;
}

/** Executed and passed on each day of the sprint, with the share of the sprint gone by. */
function Trend({ days, day }: { days: TestDay[]; day: string }) {
  if (days.length < 2) return <p className="muted small">The trend appears from the second day of the sprint.</p>;
  const W = 640, H = 160, L = 34, B = 22, T = 8, w = W - L - 8, h = H - B - T;
  const x = (i: number) => L + (i * w) / (days.length - 1);
  const y = (v: number | null) => T + h - (v ?? 0) * h;
  const line = (k: "execution" | "pass_rate" | "expected") => days.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d[k]).toFixed(1)}`).join("");
  const at = days.findIndex((d) => d.day === day);
  return (
    <figure className="tp-trend di-viz">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Executed and passed share of the test cases on each day of the sprint">
        {[0, 0.5, 1].map((g) => <g key={g}><line x1={L} x2={W - 8} y1={y(g)} y2={y(g)} className="tp-grid" /><text x={L - 6} y={y(g) + 4} className="tp-axis" textAnchor="end">{g * 100}%</text></g>)}
        {days.some((d) => d.expected != null) && <path d={line("expected")} className="tp-line tp-line--expected" />}
        <path d={line("execution")} className="tp-line tp-line--executed" />
        <path d={line("pass_rate")} className="tp-line tp-line--passed" />
        {at >= 0 && <line x1={x(at)} x2={x(at)} y1={T} y2={T + h} className="tp-now" />}
        {days.map((d, i) => <g key={d.day} className="tp-hit"><rect x={x(i) - w / days.length / 2} y={T} width={w / days.length} height={h} />
          <title>{`${d.day}: executed ${pct(d.execution)}, passed ${pct(d.pass_rate)}, blocked ${d.blocked}${d.expected != null ? `, expected ${pct(d.expected)}` : ""}`}</title></g>)}
        {[0, days.length - 1].map((i) => <text key={i} x={x(i)} y={H - 6} className="tp-axis" textAnchor={i ? "end" : "start"}>{days[i].day.slice(5)}</text>)}
      </svg>
      <figcaption className="tp-legend small">
        <span><i className="tp-key tp-key--executed" />Executed</span><span><i className="tp-key tp-key--passed" />Passed</span><span><i className="tp-key tp-key--expected" />Expected (sprint gone by)</span>
      </figcaption>
      <table className="sr-only"><caption>Daily test progress</caption><thead><tr><th>Day</th><th>Executed</th><th>Passed</th><th>Blocked</th><th>Expected</th></tr></thead>
        <tbody>{days.map((d) => <tr key={d.day}><td>{d.day}</td><td>{pct(d.execution)}</td><td>{pct(d.pass_rate)}</td><td>{d.blocked}</td><td>{pct(d.expected)}</td></tr>)}</tbody></table>
    </figure>
  );
}

function Tiles({ r }: { r: Progress }) {
  const t = r.totals;
  return (
    <div className="tp-tiles">
      <div className="tp-tile"><span>Test cases</span><strong>{t.cases}</strong><small>{r.data.items_in_sprint} work items in the sprint</small></div>
      <div className="tp-tile tp-tile--main"><span>Executed</span><strong>{pct(t.execution)} <Delta x={r.change.execution} /></strong><small>{t.executed} of {t.cases} (passed + failed)</small></div>
      <div className="tp-tile"><span>Passed</span><strong>{pct(t.pass_rate)}</strong><small>{t.passed} case(s)</small></div>
      <div className="tp-tile"><span>Pending</span><strong>{t.pending}</strong><small>{t.not_run} not run · {t.blocked} blocked · {t.failed} failed</small></div>
      <div className={`tp-tile ${r.blockers.length ? "tp-tile--bad" : ""}`}><span>Blockers</span><strong>{r.blockers.length}</strong><small>{r.blockers.length ? "Tests, defects and items" : "Nothing blocks testing"}</small></div>
      <div className="tp-tile"><span>Expected by now</span><strong>{pct(r.expected)}</strong><small>Share of the sprint's working days gone by</small></div>
    </div>
  );
}

function Upload({ ws, onDone }: { ws: string; onDone: () => void }) {
  const [file, setFile] = useState<{ name: string; b64: string } | null>(null);
  const [preview, setPreview] = useState<SheetResult | null>(null);
  const { act, banner, busy } = useAct();
  const pick = async (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    if (!f) return;
    const b64 = await fileToBase64(f);
    setFile({ name: f.name, b64 });
    const r = await act(() => di.testResultsSheet(ws, { file_name: f.name, content_base64: b64, apply: false }));
    setPreview(r ?? null);
  };
  const apply = async () => {
    if (!file) return;
    const r = await act(() => di.testResultsSheet(ws, { file_name: file.name, content_base64: file.b64, apply: true }),
      (x) => `Recorded: ${Object.entries(x.counts).map(([k, n]) => `${n} ${k}`).join(", ")}.`);
    if (r) { setPreview(null); setFile(null); onDone(); }
  };
  const errors = preview?.rows.filter((r) => r.status === "error") ?? [];
  return (
    <div className="tp-upload">
      {banner}
      <label className="btn tp-file">Upload today's sheet<input type="file" accept=".xlsx,.csv" onChange={(e) => void pick(e)} disabled={busy} /></label>
      <a className="small" href={di.testResultsTemplateUrl(ws)}>Download the template</a>
      {preview && <div className="tp-preview">
        <p className="small"><strong>{file?.name}</strong>: {Object.entries(preview.counts).map(([k, n]) => `${n} ${k}`).join(", ")}. Columns read: {Object.values(preview.columns).join(", ")}.</p>
        {errors.length > 0 && <ul className="small tp-errors">{errors.slice(0, 8).map((e) => <li key={e.row}>Row {e.row}: {e.problem}</li>)}{errors.length > 8 && <li>… and {errors.length - 8} more</li>}</ul>}
        <button type="button" className="primary" disabled={busy || preview.rows.every((r) => ["error", "unchanged", "not run"].includes(r.status))} onClick={() => void apply()}>Record the results</button>
        <button type="button" onClick={() => { setPreview(null); setFile(null); }}>Cancel</button>
      </div>}
    </div>
  );
}

function Pending({ r }: { r: Progress }) {
  const [q, setQ] = useState("");
  const shown = r.pending.filter((p) => matches(q, p.case, p.title, p.item, p.feature, p.state, p.note));
  const { rows, pager } = usePaged(shown, "tp-pending", 10);
  if (!r.pending.length) return <p className="muted">Nothing is pending.</p>;
  return <>
    <SearchBox value={q} onChange={setQ} placeholder="Search a case, story or note…" label="Search the pending cases" found={shown.length} total={r.pending.length} />
    <div className="table-wrap"><table className="di-items">
      <thead><tr><th>Case</th><th>Title</th><th>Story</th><th>State</th><th>Last result</th><th>Note</th></tr></thead>
      <tbody>{rows.map((p) => <tr key={p.case}><td>{p.case}</td><td>{p.title}</td><td>{p.item}</td>
        <td><span className={`pill ${p.state === "blocked" ? "pill--warn" : p.state === "failed" ? "pill--bad" : ""}`}>{p.state}</span></td>
        <td>{p.last_on ? `${p.last_on}${p.by ? `, ${p.by}` : ""}` : "–"}</td><td className="small">{p.note}</td></tr>)}</tbody>
    </table></div>{pager}
  </>;
}

/** The full report, on Quality and release. */
export function TestProgressView({ ws, can, onConnectors }: { ws: string; can: Set<string>; onConnectors?: () => void }) {
  const [period, setPeriod] = useState("");
  const [day, setDay] = useState(today());
  const r = useLoad(() => di.testProgress(ws, period, day), [ws, period, day]);
  const s = useLoad(() => di.testProgressSeries(ws, period), [ws, period]);
  const data = r.data;
  const reload = () => { void r.reload(); void s.reload(); };
  const sprint = data?.period;
  const max = useMemo(() => (sprint?.ends_on && sprint.ends_on < today() ? sprint.ends_on : today()), [sprint?.ends_on]);
  return (
    <section className="tp">
      <div className="tp-head">
        <div><h2 className="settings__h">Daily test progress</h2>
          <p className="small muted">How much of the sprint's testing is done on a day, by feature, from the results of people, sheets, Jira and automation.</p></div>
        <div className="tp-controls">
          <label className="small">Sprint <select value={period || sprint?.id || ""} onChange={(e) => setPeriod(e.target.value)}>
            {(data?.sprints ?? []).map((x) => <option key={x.id} value={x.id}>{x.name}{x.status === "active" ? " (running)" : ""}</option>)}</select></label>
          <label className="small">Day <input type="date" value={day} max={max} min={sprint?.starts_on ?? undefined} onChange={(e) => setDay(e.target.value || today())} /></label>
          <button type="button" onClick={() => setDay(today())} disabled={day === today()}>Today</button>
          <a className="btn" href={di.testProgressReportUrl(ws, period, day)} data-icon="download">Download report</a>
        </div>
      </div>
      {r.error && <div className="notice notice--error" role="alert">{r.error}</div>}
      {data && <>
        <p className="tp-summary">{data.summary}</p>
        {data.data.stale && <p className="notice notice--warn small">No result has been recorded since {data.data.last_result_on}. Upload today's sheet or pull Jira to bring it up to date.</p>}
        <Tiles r={data} />
        <p className="small muted">On {data.day}: {data.on_the_day.results ? <>{data.on_the_day.results} result(s) recorded ({Object.entries(data.on_the_day.sources).map(([k, n]) => `${k} ${n}`).join(", ")})
          {data.on_the_day.people.length > 0 && <> by {data.on_the_day.people.join(", ")}</>}.</> : "no result recorded."}
          {data.data.items_without_cases > 0 && <> {data.data.items_without_cases} item(s) of the sprint have no test case.</>}</p>
        {s.data && <Trend days={s.data.days} day={data.day} />}
        <h3 className="tp-h3">By feature</h3>
        {data.features.length ? <div className="table-wrap"><table className="di-items tp-features">
          <thead><tr><th>Feature</th><th>Cases</th><th>Progress</th><th>Executed</th><th>Passed</th><th>Pending</th><th>Defects</th><th>Status</th></tr></thead>
          <tbody>{data.features.map((f) => <tr key={f.id ?? "none"}><td><strong>{f.key}</strong> {f.title}</td><td>{f.cases}</td><td><Bar f={f} /></td>
            <td>{pct(f.execution)}</td><td>{pct(f.pass_rate)}</td><td>{f.pending}</td><td>{f.open_defects || ""}</td>
            <td><span className={`pill ${STATUS[f.status]}`}>{f.status}</span></td></tr>)}</tbody>
        </table><p className="tp-legend small"><span><i className="tp-key tp-key--passed" />Passed</span><span><i className="tp-key tp-key--failed" />Failed</span>
          <span><i className="tp-key tp-key--blocked" />Blocked</span><span><i className="tp-key tp-key--notrun" />Not run</span></p></div>
          : <p className="muted">No test case is linked to a work item of {data.period.name}. Link test cases to stories below, or upload a sheet with a Story column.</p>}
        <h3 className="tp-h3">Blockers</h3>
        {data.blockers.length ? <ul className="tp-blockers">{data.blockers.map((b) => <li key={`${b.kind}-${b.key}`}>
          <span className={`pill ${b.kind === "open defect" ? "pill--bad" : "pill--warn"}`}>{b.kind}</span> <strong>{b.key}</strong> {b.title}
          <span className="small muted"> · {b.detail}{b.since ? ` · since ${b.since}` : ""}</span></li>)}</ul> : <p className="muted">Nothing blocks testing.</p>}
        <h3 className="tp-h3">Pending</h3>
        <Pending r={data} />
      </>}
      <div className="tp-sources">
        <h3 className="tp-h3">How results arrive</h3>
        <div className="tp-source-cards">
          <div className="tp-source"><strong>The QA team's daily sheet</strong><p className="small">Excel or CSV with a Result column. Preview, then record. The same sheet again adds nothing twice.</p>
            {can.has("qa_work") ? <Upload ws={ws} onDone={reload} /> : <p className="small muted">Recording results needs the QA lead's role.</p>}</div>
          <div className="tp-source"><strong>Jira test cases, every morning</strong><p className="small">A connector of kind <em>Jira test cases</em> with a JQL of your test issues and the schedule <em>Every day</em> records their status as results without anyone. Status names: setting <code>qa.jira_results</code>.</p>
            {onConnectors && <button type="button" className="link" onClick={onConnectors}>Set it up under Import → Connectors</button>}</div>
          <div className="tp-source"><strong>Automation and people</strong><p className="small">JUnit reports (Playwright, Selenium, Cypress, pytest, Newman) and results recorded by hand below. With <code>qa.daily_digest</code> on, the day's figures go to the Teams channel after the morning pull.</p></div>
        </div>
      </div>
    </section>
  );
}

/** A short card on the project overview: the running sprint today. */
export function TestProgressCard({ ws, onOpen }: { ws: string; onOpen: () => void }) {
  const r = useLoad(() => di.testProgress(ws, "", today()), [ws]);
  const d = r.data;
  return (
    <section className="panel">
      <h2>Testing today</h2>
      {r.error ? <p className="muted small">{r.error}</p> : !d ? <p className="muted">Reading…</p> : !d.totals.cases
        ? <p className="muted small">{d.period.name} has no test cases linked to its work items yet.</p>
        : <>
          <p className="di-big">{pct(d.totals.execution)} <span className="muted">executed in {d.period.name}</span> <Delta x={d.change.execution} /></p>
          <Bar f={d.totals} />
          <ul className="plain-list small tp-card-list">
            <li>{d.totals.passed} passed ({pct(d.totals.pass_rate)}), {d.totals.pending} pending</li>
            <li className={d.blockers.length ? "tp-bad" : ""}>{d.blockers.length ? `${d.blockers.length} blocker(s)` : "No blockers"}</li>
            <li>{d.features.filter((f) => f.status === "behind" || f.status === "blocked").length} of {d.features.length} feature(s) behind or blocked{d.expected != null && `; expected ${pct(d.expected)}`}</li>
          </ul>
        </>}
      <button type="button" className="link" onClick={onOpen}>Open the daily test progress</button>
    </section>
  );
}
