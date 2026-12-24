import { useState, type ReactNode } from "react";
import { useLoad } from "../components/useLoad";
import { writeStored } from "../draft";
import type { Workspace } from "../types";
import { useAct } from "./common";
import { day, di, type BacklogProposal, type ReqRun } from "./client";
import { TraceHub } from "./TraceHub";
import "./insight.css";

const TYPES: [string, string][] = [["functional", "Functional"], ["business", "Business"], ["non_functional", "Non-functional"]];
/** The requirement documents a requirements run writes, in the order they are approved. */
const KINDS: [string, string][] = [["BR", "BRD"], ["PR", "PRD"], ["FR", "FRS"]];
const runName = (r: ReqRun, i: number, n: number) => r.name || r.label || `Requirement run ${n - i}`;
const runHref = (ws: string, id: string) => `#ws-${ws}/requirements/${id}`;
/** The documents of a run are reviewed at step 15 (Gate D) of the run: open it there. */
const toReview = (id: string) => () => writeStored(`docgen.step.${id}`, 15);

/**
 * Delivery → Requirements: the first phase of the agile cycle inside Delivery. The requirement documents (BRD, PRD, FRS) are written and
 * approved in Requirement Intelligence on the same project; here they are checked against the backlog, turned into epics and stories
 * (a decision another person approves), and the stories are checked against the definition of ready.
 */
export function RequirementsTab({ ws, project, can, insights }: { ws: string; project: Workspace; can: Set<string>; insights: ReactNode }) {
  const summary = useLoad(() => di.requirementsSummary(ws), [ws]);
  const runs = summary.data?.runs ?? [];
  const cov = summary.data?.coverage ?? null;
  const meetings = useLoad(() => di.requirementMeetings(ws, 50), [ws]);
  const mc = meetings.data?.counts;
  return (
    <div>
      <section className="panel">
        <div className="ins-head">
          <div>
            <h2 className="settings__h">Requirement documents</h2>
            <p className="muted small">The business, product and functional requirements (BRD, PRD and FRS) are written and approved in Requirement
              Intelligence, before development. The stories planned here should come from the approved requirements.</p>
          </div>
          <a className="btn" href={`#ws-${project.id}/requirements`}>Open Requirement Intelligence</a>
        </div>
        {summary.error && <div className="notice notice--warn" role="status">The requirement summary could not be loaded: {summary.error}</div>}
        {summary.data && !runs.length && <p className="muted">No requirement run yet. <a href={`#ws-${project.id}/requirements`}>Start one in Requirement Intelligence</a>.</p>}
        {!!runs.length && (
          <div className="table-wrap">
            <table className="ins-table">
              <thead><tr><th>Run</th><th>Started</th><th>Now at</th>{KINDS.map(([, t]) => <th key={t}>{t}</th>)}<th className="num">Requirements</th><th>Gate B</th></tr></thead>
              <tbody>
                {runs.slice(0, 8).map((r, i) => (
                  <tr key={r.id}>
                    <td><a href={runHref(project.id, r.id)}>{runName(r, i, runs.length)}</a></td>
                    <td className="nowrap">{day(r.created_at)}</td>
                    <td className="small">{r.current_stage ? `Step ${r.current_stage.shown_no ?? r.current_stage.stage_no}: ${r.current_stage.title}` : r.status === "completed" || r.current_stage === null ? "Finished" : "–"}</td>
                    {KINDS.map(([code, t]) => {
                      const ds = (r.documents ?? []).filter((x) => x.code === code);
                      if (!ds.length) return <td key={code}><span className="muted">–</span></td>;
                      const ok = ds.filter((x) => x.approved).length;
                      return <td key={code}><a className={`pill ${ok === ds.length ? "pill--ok" : "pill--warn"}`} style={{ marginLeft: 0 }} href={runHref(project.id, r.id)} onClick={toReview(r.id)}
                        title={`${t}: ${ds.map((x) => `${x.title} v${x.version ?? 1} (${x.status})`).join("; ")}. Opens the review of the documents in the run.`}>
                        {ok === ds.length ? "Approved" : ds.length === 1 ? ds[0].status.replace(/_/g, " ") || "Draft" : `${ok} of ${ds.length} approved`}</a></td>;
                    })}
                    <td className="num">{r.requirements ? `${r.requirements.accepted} of ${r.requirements.total}` : "–"}</td>
                    <td>{r.gate_b_approved === undefined ? "–" : <span className={`pill ${r.gate_b_approved ? "pill--ok" : ""}`}>{r.gate_b_approved ? "Approved" : "Not yet"}</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {mc && <p className="small">From meetings: <strong>{mc.requirements}</strong> requirement {mc.requirements === 1 ? "line" : "lines"} and {mc.questions} open {mc.questions === 1 ? "question" : "questions"} in {mc.meetings} {mc.meetings === 1 ? "meeting" : "meetings"}.{" "}
        <a href={`#ws-${project.id}/requirements/meetings`}>Open the meetings</a></p>}

      {cov && (
        <section className="panel">
          <h2 className="settings__h">Requirements and the backlog</h2>
          <div className="ins-tiles">
            <div className="ins-tile"><span>Requirements</span><strong>{cov.requirements}</strong></div>
            <div className={`ins-tile ins-tile--${cov.requirements && cov.with_story === cov.requirements ? "good" : "plain"}`}><span>With a story</span><strong>{cov.with_story}</strong></div>
            <div className={`ins-tile ins-tile--${cov.without_story.length ? "warn" : "good"}`}><span>Without a story</span><strong>{cov.without_story.length}</strong></div>
            <div className={`ins-tile ins-tile--${cov.stories_without_requirement.length ? "warn" : "good"}`}><span>Stories without a requirement</span><strong>{cov.stories_without_requirement.length}</strong></div>
          </div>
          {!!cov.without_story.length && (
            <section className="ins-section">
              <h3 className="ins-h3">Requirements without a story <span className="muted small">({cov.without_story.length})</span></h3>
              <div className="table-wrap">
                <table className="ins-table">
                  <thead><tr><th>Requirement</th><th>Type</th><th>Feature</th><th>Statement</th></tr></thead>
                  <tbody>{cov.without_story.slice(0, 100).map((r) => <tr key={r.req_id}><td>{r.req_id}</td><td>{r.type}</td><td>{r.feature}</td><td>{r.statement}</td></tr>)}</tbody>
                </table>
              </div>
            </section>
          )}
          {!!cov.stories_without_requirement.length && (
            <section className="ins-section">
              <h3 className="ins-h3">Stories without a requirement <span className="muted small">({cov.stories_without_requirement.length})</span></h3>
              <div className="table-wrap">
                <table className="ins-table">
                  <thead><tr><th>Story</th><th>Title</th><th>Status</th></tr></thead>
                  <tbody>{cov.stories_without_requirement.slice(0, 100).map((s) => <tr key={s.id ?? s.key}><td>{s.key}</td><td>{s.title}</td><td>{s.status ?? "–"}</td></tr>)}</tbody>
                </table>
              </div>
            </section>
          )}
        </section>
      )}

      {!!runs.length && <Propose ws={ws} runs={runs} can={can} />}
      <TraceHub ws={ws} project={project.id} />
      {insights}
    </div>
  );
}

/** Epics and stories from the accepted requirements of a run: a decision that another person approves in Decisions. */
function Propose({ ws, runs, can }: { ws: string; runs: ReqRun[]; can: Set<string> }) {
  const ready = runs.filter((r) => r.gate_b_approved !== false);
  const [run, setRun] = useState(ready[0]?.id ?? runs[0].id);
  const [types, setTypes] = useState<string[]>(["functional"]);
  const [note, setNote] = useState("");
  const [made, setMade] = useState<BacklogProposal | null>(null);
  const { act, busy, banner } = useAct();
  const chosen = runs.find((r) => r.id === run);
  const allowed = can.has("delivery_work");
  const submit = async () => {
    const r = await act(() => di.proposeBacklog(ws, run, { include_types: types, ...(note.trim() ? { note: note.trim() } : {}) }));
    if (r) setMade(r);
  };
  return (
    <section className="panel">
      <h2 className="settings__h">Propose the backlog from the requirements</h2>
      <p className="muted small">Epics and stories are made from the accepted requirements of a run whose requirements were approved (Gate B). The
        proposal waits in Decisions; another person approves it before anything is added to the backlog.</p>
      {!allowed ? <p className="muted">Proposing the backlog needs the permission to work on delivery in this project.</p> : (
        <form className="di-create__grid" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
          <label>Requirement run
            <select style={{ width: "100%", maxWidth: "100%", minWidth: 0 }} value={run} onChange={(e) => { setRun(e.target.value); setMade(null); }}>
              {runs.map((r, i) => <option key={r.id} value={r.id}>{runName(r, i, runs.length)}, {day(r.created_at)}{r.gate_b_approved === false ? " (Gate B not approved)" : ""}</option>)}
            </select>
          </label>
          <fieldset className="di-create__wide" style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
            <legend className="small">Requirements to include</legend>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem 1rem" }}>
              {TYPES.map(([k, t]) => <label key={k} className="ins-check" style={{ display: "flex", alignItems: "center", gap: "0.35rem", fontWeight: 400 }}>
                <input type="checkbox" checked={types.includes(k)} onChange={(e) => setTypes((x) => e.target.checked ? [...x, k] : x.filter((y) => y !== k))} /> {t}</label>)}
            </div>
          </fieldset>
          <label className="di-create__wide">Note for the approver (optional)
            <textarea rows={2} value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} />
          </label>
          <div className="di-create__wide">
            {chosen?.gate_b_approved === false && <p className="muted small">The requirements of this run are not approved yet (Gate B), so the proposal will be refused.</p>}
            <button type="submit" className="primary" disabled={busy || !types.length}>{busy ? "Proposing…" : "Propose the backlog"}</button>
          </div>
        </form>
      )}
      {banner}
      {made && <Preview ws={ws} made={made} />}
    </section>
  );
}

function Preview({ ws, made }: { ws: string; made: BacklogProposal }) {
  const { epics = [], stories = [], skipped = [] } = made.preview ?? {};
  return (
    <div className="ins-section">
      <div className="notice notice--ok" role="status">
        Proposed{made.decision?.number ? ` as decision ${made.decision.number}` : ""}: {epics.length} {epics.length === 1 ? "epic" : "epics"} and {stories.length} {stories.length === 1 ? "story" : "stories"}
        {skipped.length ? `, ${skipped.length} skipped` : ""}. Another person approves it in Decisions.
      </div>
      <p><a className="btn btn--primary" href={`#ws-${ws}/delivery/decisions`}>Open Decisions</a></p>
      {!!epics.length && <>
        <h3 className="ins-h3">Epics <span className="muted small">({epics.length})</span></h3>
        <div className="table-wrap"><table className="ins-table">
          <thead><tr><th>Epic</th><th>Jira</th><th>In the backlog</th><th className="num">Stories</th></tr></thead>
          <tbody>{epics.map((e, i) => <tr key={e.feature_id ?? i}><td>{e.title}</td><td>{e.feature_jira_key ?? "–"}</td><td>{e.existing_key ? `Exists: ${e.existing_key}` : "New"}</td>
            <td className="num">{stories.filter((s) => s.feature_id && s.feature_id === e.feature_id).length}</td></tr>)}</tbody>
        </table></div>
      </>}
      {!!stories.length && <>
        <h3 className="ins-h3">Stories <span className="muted small">({stories.length})</span></h3>
        <div className="table-wrap"><table className="ins-table">
          <thead><tr><th>Requirement</th><th>Story</th><th>Type</th><th>Epic</th><th className="num">Acceptance criteria</th></tr></thead>
          <tbody>{stories.slice(0, 200).map((s, i) => <tr key={s.req_id ?? i}><td>{s.req_id ?? "–"}</td><td>{s.title}</td><td>{s.requirement_type ?? "–"}</td>
            <td>{epics.find((e) => e.feature_id === s.feature_id)?.title ?? "–"}</td>
            <td className="num">{Array.isArray(s.acceptance_criteria) ? s.acceptance_criteria.length : s.acceptance_criteria ? 1 : 0}</td></tr>)}</tbody>
        </table></div>
      </>}
      {!!skipped.length && <details className="ins-notes"><summary>Skipped ({skipped.length})</summary>
        <ul>{skipped.map((s, i) => <li key={s.req_id ?? i}>{s.req_id ?? "–"}{s.reason ? `: ${s.reason}` : ""}{s.item_key ? ` (${s.item_key})` : ""}</li>)}</ul></details>}
    </div>
  );
}
