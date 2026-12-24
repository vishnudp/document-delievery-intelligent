import { useMemo, useState } from "react";
import { useLoad } from "../components/useLoad";
import { di, type TraceRow } from "./client";

const STEP_TITLE: Record<string, string> = { requirement: "Requirement", design: "Design", code: "Code", build: "Build", test: "Tested", deployed: "Deployed", production: "In production" };
const SHOWN = 25;

const mark = (ok: boolean, text: string, title?: string) => <span className={`pill ${ok ? "pill--ok" : ""} trace__cell`} title={title}>{ok ? "✓ " : ""}{text}</span>;

/**
 * The shared traceability hub (backend app/delivery/trace_hub.py): every story and bug from its requirement through design, code, build,
 * tests and deployment to production, with what is missing. Every link comes from a record that names the other one.
 */
export function TraceHub({ ws, project }: { ws: string; project: string }) {
  const { data, error } = useLoad(() => di.trace(ws), [ws]);
  const [q, setQ] = useState("");
  const [gapsOnly, setGapsOnly] = useState(false);
  const [all, setAll] = useState(false);
  const rows = useMemo(() => (data?.rows ?? []).filter((r) => (!gapsOnly || r.gaps.length) && (!q || `${r.key} ${r.title} ${r.requirement?.id ?? ""}`.toLowerCase().includes(q.toLowerCase()))), [data, q, gapsOnly]);
  if (error) return <div className="notice notice--error" role="alert">{error}</div>;
  if (!data) return null;
  const s = data.summary;
  const shown = all ? rows : rows.slice(0, SHOWN);
  return (
    <section className="panel trace">
      <h2 className="settings__h">Traceability hub: from requirement to production</h2>
      <p className="muted small">Each story and bug with its requirement, designs (Figma, Miro), code, builds, tests, deployments and incidents. A link exists only when a
        record names the other one: a requirement id on the story, a story key in a pull request, commit, design or incident.</p>
      {!data.rows.length ? <p className="muted">No stories yet. Add them on the <a href={`#ws-${project}/delivery/work`}>Work</a> page or make them from approved requirements.</p> : <>
        <ol className="trace__funnel" aria-label="How many stories reached each step">
          {data.steps.map((st) => <li key={st}><strong>{s[`with_${st}`] ?? 0}</strong><span>{STEP_TITLE[st]}</span></li>)}
        </ol>
        <p className="small">{s.items} stories and bugs; <strong>{s.with_gaps}</strong> with something missing.
          {s.requirements_without_story.length > 0 && <> {s.requirements_without_story.length} approved requirement(s) have no story yet: {s.requirements_without_story.slice(0, 5).join(", ")}{s.requirements_without_story.length > 5 ? " …" : ""}.</>}</p>
        <div className="trace__tools">
          <input type="search" placeholder="Key, title or requirement" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search the hub" />
          <label className="small"><input type="checkbox" checked={gapsOnly} onChange={(e) => setGapsOnly(e.target.checked)} /> Only with something missing</label>
          <span className="muted small">{rows.length} shown</span>
        </div>
        <div className="table-wrap"><table className="ins-table trace__table">
          <thead><tr><th>Story</th><th>Requirement</th><th>Design</th><th>Code</th><th>Build</th><th>Tests</th><th>Deployed</th><th>Incidents</th><th>Missing</th></tr></thead>
          <tbody>{shown.map((r) => <Row key={r.id} r={r} />)}</tbody>
        </table></div>
        {rows.length > SHOWN && <button type="button" className="link small" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${rows.length}`}</button>}
      </>}
    </section>
  );
}

function Row({ r }: { r: TraceRow }) {
  const t = r.tests;
  const bad = (t.failed ?? 0) + (t.blocked ?? 0);
  const prod = r.deployments.find((d) => /^prod/i.test(d.environment) && d.status === "succeeded");
  return (
    <tr>
      <td><code>{r.key}</code> {r.title}<div className="muted small">{r.kind}{r.sprint ? ` · ${r.sprint}` : ""} · {r.status.replace("_", " ")}</div></td>
      <td>{r.requirement ? mark(true, r.requirement.id, r.requirement.statement) : <span className="muted small">–</span>}
        {r.requirement?.documents?.length ? <div className="muted small">{r.requirement.documents.map((d) => d.code).filter((v, i, a) => a.indexOf(v) === i).join(", ")}</div> : null}</td>
      <td>{r.designs.length ? r.designs.slice(0, 2).map((d, i) => <div key={i}><a href={d.url} target="_blank" rel="noreferrer" className="small">{d.tool === "figma" ? "Figma" : "Miro"}: {d.name}</a></div>) : <span className="muted small">–</span>}</td>
      <td>{r.code.pull_requests || r.code.commits ? mark(r.code.merged > 0, `${r.code.pull_requests} PR · ${r.code.commits} commit${r.code.commits === 1 ? "" : "s"}`) : <span className="muted small">–</span>}</td>
      <td>{r.builds.total ? mark(r.builds.succeeded > 0, `${r.builds.succeeded}/${r.builds.total} ok`) : <span className="muted small">–</span>}</td>
      <td>{t.cases ? <span className={`pill ${bad ? "pill--bad" : t.passed ? "pill--ok" : ""} trace__cell`}>{t.passed ?? 0}/{t.cases} passed{bad ? `, ${bad} failing` : ""}</span> : <span className="muted small">–</span>}</td>
      <td>{r.deployments.length ? (prod ? mark(true, `production ${prod.version}`) : <span className="small">{r.deployments.map((d) => d.environment).join(", ")}</span>) : <span className="muted small">–</span>}</td>
      <td>{r.incidents.length ? r.incidents.map((i) => <div key={i.key} className="small"><span className={`pill ${i.status === "open" || i.status === "investigating" ? "pill--bad" : ""}`}>{i.key}</span> {i.severity}</div>) : <span className="muted small">–</span>}</td>
      <td>{r.gaps.length ? r.gaps.map((g) => <span key={g} className="pill pill--warn trace__gap">{g}</span>) : <span className="pill pill--ok">complete so far</span>}</td>
    </tr>
  );
}
