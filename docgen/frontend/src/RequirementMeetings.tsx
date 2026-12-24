import { useState } from "react";
import { useLoad } from "./components/useLoad";
import { usePaged } from "./components/Listing";
import { Meetings } from "./delivery/Meetings";
import { day, di, type ReqMeeting } from "./delivery/client";
import { offers } from "./projectMenu";
import type { Workspace } from "./types";
import "./delivery/insight.css";
import "./delivery/delivery.css";
import { NotesPreview } from "./components/FullScreen";

const PRIORITY: Record<string, [string, string]> = {
  must: ["Must", "pill--bad"], should: ["Should", "pill--warn"], could: ["Could", ""], wont: ["Won't", ""],
};
const TYPE: Record<string, string> = { functional: "Functional", non_functional: "Non-functional", business: "Business", constraint: "Constraint" };

/**
 * Requirement Intelligence → Meetings: requirements captured in meetings (discovery, requirements workshops, refinement). The meetings are
 * recorded in Delivery; their requirement lines and open questions are found by fixed rules. Meetings chosen as sources at step 6 of a
 * requirement run become requirements that cite the meeting line.
 */
export function RequirementMeetings({ project, onRuns, onDecisions }: { project: Workspace; onRuns: () => void; onDecisions: () => void }) {
  const ws = project.id;
  const list = useLoad(() => di.requirementMeetings(ws), [ws]);
  // recording a meeting is a part of Delivery: it needs Delivery and its meetings module, and the permission to work on delivery
  const overview = useLoad(() => di.overview(ws), [ws], offers(project, "delivery"));
  const can = new Set(overview.data?.can ?? []);
  const meetingsOn = !!overview.data?.on && overview.data.modules.some((m) => m.key === "meetings" && m.on);
  const recordable = offers(project, "delivery") && meetingsOn && can.has("delivery_work");
  const [record, setRecord] = useState(false);
  const meetings = list.data?.meetings ?? [];
  const page = usePaged(meetings, "req-meetings");
  const c = list.data?.counts;
  return (
    <main className="main di">
      <header className="hero hero--projects panel__head library-page__head">
        <div>
          <h1>Meetings: {project.name}</h1>
          <p className="lede">Requirements captured in discovery meetings, requirement workshops and refinement. Lines such as <code>Must: …</code>,{" "}
            <code>Requirement: …</code>, <code>The system shall …</code> or <code>As a …, I want …</code> are requirements; <code>AC: …</code> adds an
            acceptance criterion to the one before it, and <code>Question: …</code> is an open question.</p>
        </div>
        {recordable && <button type="button" className="primary" onClick={() => setRecord((x) => !x)}>{record ? "Close" : "Record a meeting"}</button>}
      </header>
      <p className="notice small">Meetings chosen as sources at step 6 of a <a href={`#ws-${ws}/requirements`} onClick={(e) => { if (e.button || e.ctrlKey || e.metaKey) return; e.preventDefault(); onRuns(); }}>requirement run</a>{" "}
        become requirements that cite the meeting line, next to those from Jira, Confluence and files.</p>
      {list.error && <div className="notice notice--error" role="alert">{list.error}</div>}

      {c && <div className="ins-tiles">
        <div className="ins-tile"><span>Meetings</span><strong>{c.meetings}</strong></div>
        <div className="ins-tile ins-tile--good"><span>Requirement lines</span><strong>{c.requirements}</strong></div>
        <div className={`ins-tile ins-tile--${c.questions ? "warn" : "plain"}`}><span>Open questions</span><strong>{c.questions}</strong></div>
      </div>}

      {record && recordable && <section className="panel">
        <Meetings ws={ws} can={can} onDecisions={onDecisions} defaultKinds={["requirements workshop", "discovery", "refinement"]} onSaved={() => void list.reload()} />
      </section>}
      {!recordable && overview.data !== undefined && (
        <p className="muted small">
          {!offers(project, "delivery") || (overview.data && !overview.data.on) ? "Meetings are recorded in Delivery Intelligence, which is off for this project. An administrator can switch it on."
            : overview.data && !meetingsOn ? "Meetings are recorded in Delivery Intelligence; its Meetings module is off for this project. Someone who can configure Delivery can switch it on in its settings."
            : overview.data && !can.has("delivery_work") ? "Recording a meeting needs the permission to work on delivery in this project. Ask the project's delivery manager."
            : null}
        </p>
      )}

      {list.data && !meetings.length && <p className="muted">No meetings yet.{recordable ? " Record the first one: paste the notes or upload a Teams transcript (.vtt)." : ""}</p>}
      <div>{page.rows.map((m) => <MeetingCard key={m.id} m={m} ws={ws} />)}</div>
      {page.pager}
    </main>
  );
}

function MeetingCard({ m, ws }: { m: ReqMeeting; ws: string }) {
  const reqs = m.requirement_lines ?? [];
  const qs = m.question_lines ?? [];
  return (
    <section className="panel" style={{ display: "block" }}>
      <h2 className="settings__h" style={{ overflowWrap: "anywhere" }}>{m.title}</h2>
      <p className="muted small">{day(m.held_on)} · {m.kind}{m.attendees.length ? ` · ${m.attendees.join(", ")}` : ""}{m.source ? ` · ${m.source}` : ""} ·{" "}
        {m.requirements} {m.requirements === 1 ? "requirement" : "requirements"}, {m.questions} {m.questions === 1 ? "open question" : "open questions"}
        {" · "}<NotesPreview title={m.title} load={async () => (await di.meeting(ws, m.id)).notes ?? ""} /></p>
      {!reqs.length && !qs.length && <p className="muted small">No requirement lines or questions found in the notes.</p>}
      {!!reqs.length && <ul className="ins-findings">
        {reqs.map((r) => {
          const [pt, pc] = PRIORITY[r.priority ?? ""] ?? [null, ""];
          return (
            <li key={r.line} className="ins-finding" style={{ display: "block", overflowWrap: "anywhere" }}>
              {pt && <span className={`pill ${pc}`} style={{ marginLeft: 0, marginRight: "0.4rem" }}>{pt}</span>}
              {r.statement || r.text}
              <span className="muted small"> · {TYPE[r.type ?? ""] ?? r.type ?? "–"}{r.speaker ? ` · ${r.speaker}` : ""} · line {r.line}</span>
              {!!r.acceptance_criteria?.length && <ul className="small" style={{ margin: "0.3rem 0 0", paddingLeft: "1.2rem" }}>
                {r.acceptance_criteria.map((a) => <li key={a.line}>{a.text} <span className="muted">(line {a.line})</span></li>)}</ul>}
            </li>
          );
        })}
      </ul>}
      {!!qs.length && <>
        <h3 className="ins-h3">Open questions <span className="muted small">({qs.length})</span></h3>
        <ul className="small" style={{ overflowWrap: "anywhere" }}>{qs.map((q) => <li key={q.line}>{q.text}{q.speaker ? ` (${q.speaker})` : ""} <span className="muted">line {q.line}</span></li>)}</ul>
      </>}
    </section>
  );
}
