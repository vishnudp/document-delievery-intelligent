/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { currentUser } from "../api";
import { useLoad } from "../components/useLoad";
import { usePaged } from "../components/Listing";
import { MarkdownView } from "../components/MarkdownView";
import { day, di, pct, when } from "./client";
import { confirmThen, download, useAct } from "./common";

/** Reports, trends across quarters, baselines and versions of the sizing table. The maturity assessment is on Agile process (Maturity). */
export function Reports({ ws, can, mods, onDecisions }: { ws: string; can: Set<string>; mods: Set<string>; onDecisions: () => void }) {
  const periods = useLoad(() => di.periods(ws), [ws]);
  const ps = periods.data?.periods ?? [];
  const work = can.has("delivery_work");
  return (
    <div>
      {mods.has("documents") && <ReportList ws={ws} work={work} periods={ps} onDecisions={onDecisions} />}
      {mods.has("estimation") && <>
        <Trends ws={ws} />
        <Baselines ws={ws} work={work} periods={ps} onDecisions={onDecisions} />
        <Sizing ws={ws} work={work} onDecisions={onDecisions} />
      </>}
    </div>
  );
}

function ReportList({ ws, work, periods, onDecisions }: { ws: string; work: boolean; periods: any[]; onDecisions: () => void }) {
  const list = useLoad(() => di.reports(ws), [ws]);
  const page = usePaged(list.data?.reports ?? [], "di-reports");
  const [kind, setKind] = useState("sprint");
  const [pid, setPid] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const shown = useLoad(() => (open ? di.report(ws, open) : Promise.resolve(null)), [ws, open]);
  const { act, banner, busy } = useAct(async () => { await Promise.all([list.reload(), shown.reload()]); });
  const [writing, setWriting] = useState<string | null>(null);
  const summarise = async (id: string) => {
    setWriting(id);
    try { const r = await act(() => di.summariseReport(ws, id), (x) => `Summary added by the local model ${x.model}. Every figure in it was checked against the report.`); if (r) setOpen(id); } finally { setWriting(null); }
  };
  return (
    <section>
      {banner}
      <h2 className="settings__h">Reports</h2>
      <p className="muted small">Written from the records by fixed rules: every figure can be traced. A draft can be written again; an approved report is kept as approved.
        A local model can add a short summary in words to a draft; it is kept only when every figure in it is in the report, and it is marked as written by the model.</p>
      {work && <div className="di-inline">
        <select aria-label="Kind" value={kind} onChange={(e) => { setKind(e.target.value); setPid(""); }}>{["sprint", "quarter", "release", "project"].map((k) => <option key={k}>{k}</option>)}</select>
        {kind !== "project" && <select aria-label="Period" value={pid} onChange={(e) => setPid(e.target.value)}><option value="">Choose the {kind}</option>
          {periods.filter((p) => p.kind === kind || (kind === "sprint" && p.kind === "phase")).map((p) => <option key={p.id} value={p.id}>{p.name} ({p.status})</option>)}</select>}
        <button type="button" disabled={busy || (kind !== "project" && !pid)} onClick={() => void act(() => di.writeReport(ws, kind, pid || null), "Written.").then((r) => r && setOpen(r.id))}>Write the report</button>
      </div>}
      {(list.data?.reports ?? []).length > 0 && <div className="table-wrap"><table>
        <thead><tr><th>Written</th><th>Report</th><th>Status</th><th /></tr></thead>
        <tbody>{page.rows.map((r) => <tr key={r.id} className={open === r.id ? "row-open" : ""}><td className="small">{when(r.at)} · {r.by}</td><td>{r.title}{r.data?.ai_summary && <span className="pill" title={`Summary in words by ${r.data.ai_summary.model}`}>summary by model</span>}</td>
          <td><span className={`pill ${r.status === "approved" ? "pill--ok" : ""}`}>{r.status}</span>{" "}<Published p={r.published} /></td>
          <td className="nowrap"><button type="button" className="link" onClick={() => setOpen(open === r.id ? null : r.id)}>{open === r.id ? "Close" : "View"}</button>{" "}
            <button type="button" className="link" onClick={() => void download(di.reportUrl(ws, r.id), `${r.title}.md`, currentUser())}>Download</button>{" "}
            {work && r.status === "draft" && <><button type="button" className="link" onClick={() => void act(() => di.rewriteReport(ws, r.id), "Written again from today's records.")}>Write again</button>{" "}
              <button type="button" className="link" disabled={busy || writing !== null} onClick={() => void summarise(r.id)}>{writing === r.id ? "The local model is writing…" : r.data?.ai_summary ? "Summary in words again" : "Add a summary in words"}</button>{" "}
              <button type="button" className="link" onClick={() => void act(() => di.proposeReport(ws, r.id), "Proposed for approval.").then(onDecisions)}>Propose approval</button>{" "}
              <button type="button" className="link bad" onClick={() => confirmThen("Delete this draft?", () => void act(() => di.deleteReport(ws, r.id), "Deleted.").then(() => setOpen(null)))}>Delete</button></>}
            {work && r.status === "approved" && !["proposed", "queued"].includes(r.published?.state ?? "") && <button type="button" className="link" disabled={busy}
              onClick={() => { const space = prompt("Confluence space key (empty: the space in Settings, reports.confluence_space)", r.published?.space_key ?? ""); if (space !== null) void act(() => di.publishReport(ws, r.id, space), "Publishing proposed. It waits in Decisions; the page is written once it is approved.").then(onDecisions); }}>
              {r.published?.state === "published" ? "Publish again" : "Publish to Confluence"}</button>}{" "}
            {work && ["queued", "failed"].includes(r.published?.state ?? "") && <button type="button" className="link" disabled={busy} onClick={() => void act(() => di.retryPublish(ws, r.id), "Tried again.")}>Try publishing again</button>}</td></tr>)}</tbody>
      </table>{page.pager}</div>}
      {shown.data?.markdown && <div className="di-report panel"><MarkdownView markdown={shown.data.markdown} /></div>}
    </section>
  );
}

function Trends({ ws }: { ws: string }) {
  const { data } = useLoad(() => di.trends(ws), [ws]);
  if (!data) return null;
  return (
    <section>
      <h2 className="settings__h">Trends across quarters</h2>
      {data.quarters.length === 0 ? <p className="muted">No quarters yet. Trends need quarters: add them on the <a href={`#ws-${ws}/delivery/plan`}>Plan</a> page.</p> : <div className="table-wrap"><table>
        <thead><tr><th>Quarter</th><th>Committed</th><th>Delivered</th><th>Say/do</th><th>Effort vs estimate</th><th>Velocity per sprint</th><th>Items done</th></tr></thead>
        <tbody>{data.quarters.map((q) => <tr key={q.quarter_id}><td>{q.quarter} <span className="muted small">{q.status}</span></td><td>{q.committed_h} h <span className="muted small">({q.committed_from})</span></td>
          <td>{q.delivered_h} h</td><td>{pct(q.say_do)}</td><td>{q.effort_vs_estimate === null ? "–" : `${Math.round(q.effort_vs_estimate * 100)}%`}</td>
          <td>{q.velocity_h === null ? "–" : `${q.velocity_h} h (${q.closed_sprints} sprints)`}</td><td>{q.done} of {q.items}</td></tr>)}</tbody></table></div>}
      <ul className="muted small">{Object.entries(data.formulas).map(([k, v]) => <li key={k}>{k.replace(/_/g, " ")}: {v}</li>)}</ul>
    </section>
  );
}

function Baselines({ ws, work, periods, onDecisions }: { ws: string; work: boolean; periods: any[]; onDecisions: () => void }) {
  const list = useLoad(() => di.baselines(ws), [ws]);
  const [pid, setPid] = useState("");
  const [cmp, setCmp] = useState<any>(null);
  const { act, banner } = useAct(list.reload);
  return (
    <section>
      {banner}
      <h2 className="settings__h">Baselines</h2>
      <p className="muted small">A baseline keeps what a quarter, sprint or release committed to, with the estimates of that moment. It is frozen through Decisions.</p>
      {work && <div className="di-inline"><select aria-label="Period" value={pid} onChange={(e) => setPid(e.target.value)}><option value="">Choose a period</option>
        {periods.filter((p) => p.status !== "closed").map((p) => <option key={p.id} value={p.id}>{p.kind}: {p.name}</option>)}</select>
        <button type="button" disabled={!pid} onClick={() => void act(() => di.freezeBaseline(ws, pid), "Proposed. It waits in Decisions.").then(onDecisions)}>Propose freezing the baseline</button></div>}
      {(list.data?.baselines ?? []).length > 0 && <ul className="plain-list">{list.data!.baselines.map((b) => <li key={b.id}>
        <strong>{b.name}</strong> <span className="muted small">{b.totals.items} items · {b.totals.estimate_h} h · sizing v{b.sizing_version} · {day(b.at)} by {b.by}</span>{" "}
        <button type="button" className="link" onClick={() => void di.compareBaseline(ws, b.id).then(setCmp)}>Compare with now</button></li>)}</ul>}
      {cmp && <div className="panel small">
        <p><strong>{cmp.baseline.name}</strong>: say/do {pct(cmp.say_do)} · scope change {cmp.scope_change_h > 0 ? "+" : ""}{cmp.scope_change_h} h · {cmp.delivered} delivered · now {cmp.now.items} items, {cmp.now.estimate_h} h</p>
        {cmp.added.length > 0 && <p>Added: {cmp.added.map((i: any) => `${i.key} (${i.estimate_h ?? "?"} h)`).join(", ")}</p>}
        {cmp.removed.length > 0 && <p>Removed: {cmp.removed.map((i: any) => `${i.key} (${i.estimate_h ?? "?"} h)`).join(", ")}</p>}
        {cmp.re_estimated.length > 0 && <p>Re-estimated: {cmp.re_estimated.map((i: any) => `${i.key} ${i.before_h ?? "–"} → ${i.now_h ?? "–"} h`).join(", ")}</p>}
        <p className="muted">{cmp.formula}</p><button type="button" className="link" onClick={() => setCmp(null)}>Close</button></div>}
    </section>
  );
}

function Sizing({ ws, work, onDecisions }: { ws: string; work: boolean; onDecisions: () => void }) {
  const list = useLoad(() => di.sizingVersions(ws), [ws]);
  const { act, banner } = useAct(list.reload);
  const vs = list.data?.versions ?? [];
  return (
    <section>
      {banner}
      <h2 className="settings__h">Versions of the sizing table</h2>
      <p className="muted small">A version is added when the table changes (in Settings, by calibration, or by going back). Going back needs a person who approves sizing models.</p>
      <div className="table-wrap"><table className="small"><thead><tr><th>Version</th><th>Table</th><th>How</th><th>When</th>{work && <th />}</tr></thead>
        <tbody>{vs.map((v, n) => <tr key={v.id}><td>v{v.version}{n === 0 && <span className="pill pill--ok">in use</span>}</td><td>{Object.entries(v.table).map(([k, h]) => `${k} ${h}`).join(" · ")}</td>
          <td>{v.origin}{v.reason && <span className="muted"> · {v.reason}</span>}</td><td>{day(v.at)} · {v.by}</td>
          {work && <td>{n > 0 && <button type="button" className="link" onClick={() => { const why = window.prompt(`Why go back to version ${v.version}?`); if (why !== null) void act(() => di.restoreSizing(ws, v.version, why), "Proposed. It waits in Decisions.").then(onDecisions); }}>Go back to this</button>}</td>}</tr>)}</tbody></table></div>
    </section>
  );
}

export function Maturity({ ws, can }: { ws: string; can: Set<string> }) {
  const { data, reload } = useLoad(() => di.maturity(ws), [ws]);
  const [ans, setAns] = useState<Record<string, number>>({});
  const [note, setNote] = useState("");
  const [show, setShow] = useState(false);
  const { act, banner } = useAct(reload);
  if (!data) return null;
  const m = data.model;
  const last = data.assessments[0];
  return (
    <section>
      {banner}
      <h2 className="settings__h">Delivery maturity</h2>
      {last ? <p>Last assessment {day(last.at)} by {last.by}: <strong>{last.overall}</strong> of 5 · {Object.entries(last.scores).map(([k, v]) => `${k} ${v}`).join(" · ")}</p>
        : <p className="muted">Not assessed yet.</p>}
      {data.assessments.length > 1 && <p className="muted small">Earlier: {data.assessments.slice(1, 6).map((a: any) => `${day(a.at)} ${a.overall}`).join(" · ")}</p>}
      {can.has("delivery_configure") && <button type="button" onClick={() => { setShow(!show); setAns(last?.answers ?? {}); }}>{show ? "Close" : "Assess now"}</button>}
      {show && <div className="panel">
        <ul className="muted small">{Object.entries(m.levels).map(([k, v]) => <li key={k}>{k}: {v}</li>)}</ul>
        <table className="small"><thead><tr><th>Dimension</th><th>Practice</th><th>Measured in the hub</th><th>Level</th></tr></thead>
          <tbody>{m.questions.map((q) => <tr key={q.id}><td>{q.dimension}</td><td>{q.text}</td>
            <td className="muted">{q.evidence ? `${q.evidence.text}${q.evidence.suggested ? ` → suggests ${q.evidence.suggested}` : ""}` : "–"}</td>
            <td><select aria-label={q.text} value={ans[q.id] ?? ""} onChange={(e) => setAns({ ...ans, [q.id]: Number(e.target.value) })}><option value="">–</option>{[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}</select></td></tr>)}</tbody></table>
        <label className="field"><span>Note</span><input value={note} onChange={(e) => setNote(e.target.value)} /></label>
        <button type="button" className="primary" disabled={Object.keys(ans).length < m.questions.length} onClick={() => void act(() => di.assess(ws, ans, note), "Assessment saved.").then((r) => r && setShow(false))}>
          Save ({Object.keys(ans).length} of {m.questions.length} answered)</button>
      </div>}
    </section>
  );
}


function Published({ p }: { p?: NonNullable<import("./client").Report["published"]> }) {
  if (!p?.state) return null;
  if (p.state === "published") return <span className="pill pill--ok small" title={`Version ${p.version ?? 1}, ${p.at ?? ""}`}>{p.url ? <a href={p.url} target="_blank" rel="noreferrer">in Confluence</a> : "in Confluence"}{p.mock ? " (demo)" : ""}</span>;
  if (p.state === "failed") return <span className="pill pill--bad small" title={p.error ?? ""}>publishing failed</span>;
  return <span className="pill small">publishing {p.state}</span>;
}
