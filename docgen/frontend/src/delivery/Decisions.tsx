import { useState } from "react";
import { useMe } from "../me";
import { useLoad } from "../components/useLoad";
import { usePaged } from "../components/Listing";
import { di, when, type Decision } from "./client";
import { decisionTitle } from "./common";

const STATUS: Record<string, string> = { recommended: "Recommendation", proposed: "Waiting for approval", deferred: "Deferred", approved: "Approved", executed: "Carried out",
  auto_executed: "Carried out automatically", failed: "Could not be carried out", rejected: "Rejected", withdrawn: "Withdrawn", done: "Accepted" };
const MODE: Record<string, string> = { manual: "Manual: people act themselves", approval: "Needs approval", auto: "Automatic" };

/** The Decision and Approval Register: every proposed change, who decided, why, and what happened. */
export function Decisions({ ws, can, onChanged }: { ws: string; can: Set<string>; onChanged: () => Promise<unknown> }) {
  const [filter, setFilter] = useState("open");
  const [open, setOpen] = useState<string | null>(null);
  const { data, error, reload } = useLoad(() => di.decisions(ws, filter === "all" ? undefined : filter), [ws, filter]);
  const page = usePaged(data?.decisions ?? [], "di-decisions");
  return (
    <div>
      <p className="muted">Changes that matter are proposed here, by people or by agents, and carried out only after the decision the project's policy asks for.
        Agents never act on their own.</p>
      <div className="seg seg--tabs" role="tablist">{[["open", "Open"], ["executed", "Carried out"], ["rejected", "Rejected"], ["all", "All"]].map(([k, t]) =>
        <button key={k} type="button" role="tab" aria-selected={filter === k} className={filter === k ? "is-on" : ""} onClick={() => setFilter(k)}>{t}</button>)}</div>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {data && data.decisions.length === 0 && <p className="muted">{filter === "open" ? "Nothing waits for a decision. A proposal appears here when someone changes a sprint's scope, imports work, closes a period or asks to approve a release, and when an agent recommends a change."
        : filter === "executed" ? "No decision was carried out yet." : filter === "rejected" ? "No decision was rejected." : "No decision yet: proposals and recommendations appear here."}</p>}
      <ul className="di-decisions">{page.rows.map((d) => <li key={d.id} className={`di-decision di-decision--${d.status}`}>
        <button type="button" className="di-decision__head" aria-expanded={open === d.id} onClick={() => setOpen(open === d.id ? null : d.id)}>
          <span className="muted">#{d.number}</span> <strong>{decisionTitle(d.title)}</strong>
          <span className="pill">{STATUS[d.status] ?? d.status}</span><span className={`pill ${d.risk === "high" || d.risk === "critical" ? "pill--warn" : ""}`}>risk {d.risk}</span>
          {d.origin.startsWith("agent:") && <span className="pill" title="Proposed by an agent from the project's data">agent</span>}
        </button>
        {open === d.id && <Detail ws={ws} id={d.id} can={can} onDone={async () => { await Promise.all([reload(), onChanged()]); }} />}
      </li>)}</ul>
      {page.pager}
    </div>
  );
}

function Detail({ ws, id, can, onDone }: { ws: string; id: string; can: Set<string>; onDone: () => Promise<void> }) {
  const { me } = useMe();
  const { data: d, reload } = useLoad(() => di.decision(ws, id), [id]);
  const { data: all } = useLoad(() => di.items(ws, {}), [ws, id]);
  const keyOf = (iid: string) => all?.items.find((i) => i.id === iid)?.key ?? iid.slice(0, 8);
  const [reason, setReason] = useState("");
  const [modify, setModify] = useState<string[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (!d) return null;
  const mayDecide = !!d.permission && can.has(d.permission);
  const open = ["recommended", "proposed", "deferred"].includes(d.status);
  async function act(verdict: string, payload?: Record<string, unknown>) {
    setBusy(true);
    setProblem(null);
    try { await di.decide(ws, id, verdict, reason, payload); await reload(); await onDone(); setModify(null); } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }
  const removeList = (d.payload.remove as string[] | undefined) ?? [];
  return (
    <div className="di-detail">
      {d.summary && <p>{d.summary}</p>}
      <dl className="facts">
        <dt>Action</dt><dd>{d.action_title}</dd>
        <dt>Policy</dt><dd>{MODE[d.mode] ?? d.mode}</dd>
        <dt>Proposed</dt><dd>{d.proposed_by} · {when(d.proposed_at)}</dd>
        {d.decided_by && <><dt>Decided</dt><dd>{d.decided_by} · {when(d.decided_at)}{d.reason && `: ${d.reason}`}</dd></>}
        {d.recommendation?.text && <><dt>Recommendation</dt><dd>{d.recommendation.text}{d.recommendation.ai_generated && <span className="pill pill--warn">written by a model</span>}</dd></>}
        {d.outcome && <><dt>Outcome</dt><dd>{d.outcome}{d.outcome_rating && ` · turned out ${d.outcome_rating.replace("_", " ")}`}{d.outcome_note && `: ${d.outcome_note}`}</dd></>}
      </dl>
      <Payload d={d} keyOf={keyOf} />
      {d.impact && Object.keys(d.impact).length > 0 && <p className="small di-impact"><strong>Impact:</strong>{" "}
        {d.impact.added_h !== undefined ? <>{String(d.impact.period)}: +{String(d.impact.added_h)} h / −{String(d.impact.removed_h)} h → {String(d.impact.committed_after_h)} h committed
          {d.impact.capacity_h ? <> of {String(d.impact.capacity_h)} h (<span className={Number(d.impact.load_after) > 1 ? "warn-text" : ""}>{Math.round(Number(d.impact.load_after) * 100)}% load</span>)</> : null}
          {Array.isArray(d.impact.unestimated_added) && d.impact.unestimated_added.length > 0 && <span className="warn-text"> · not estimated: {(d.impact.unestimated_added as string[]).join(", ")}</span>}</>
          : Object.entries(d.impact).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(" · ")}</p>}
      {d.evidence.length > 0 && <details><summary>Evidence ({d.evidence.length})</summary><ul className="small">{d.evidence.map((e) => <li key={e.ref}>{e.text || e.ref}</li>)}</ul></details>}
      {Object.keys(d.result).length > 0 && <p className={d.status === "failed" ? "warn-text" : "small"}>Result: {resultText(d.result)}</p>}
      {d.events && <details><summary>History</summary><ul className="small">{d.events.map((e, i) => <li key={i}>{when(e.at)} · {e.kind} by {e.actor}</li>)}</ul></details>}
      {problem && <div className="notice notice--error" role="alert">{problem}</div>}
      {open && mayDecide && <div className="di-decide">
        <label className="field"><span>Reason{d.status === "recommended" ? "" : " (needed to reject)"}</span><textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
        {modify && <fieldset className="di-pick"><legend>Keep these removals</legend>{removeList.map((r) => <label key={r} className="small"><input type="checkbox" checked={modify.includes(r)}
          onChange={() => setModify(modify.includes(r) ? modify.filter((x) => x !== r) : [...modify, r])} /> {keyOf(r)}</label>)}</fieldset>}
        <div className="actions">
          {d.status === "recommended" ? <>
            {d.can_execute && <button type="button" className="primary" disabled={busy} onClick={() => void act("apply")}>Apply it</button>}
            {!d.can_execute && <button type="button" className="primary" disabled={busy} onClick={() => void act("apply")}>Accept the advice</button>}
            <button type="button" disabled={busy} onClick={() => void act("dismiss")}>Dismiss</button>
          </> : <>
            <button type="button" className="primary" disabled={busy || (d.proposed_by === me.user && !!me.user)} onClick={() => void act(modify ? "modify" : "approve", modify ? { ...d.payload, remove: modify } : undefined)}>
              {modify ? "Approve the changed version" : "Approve"}</button>
            {d.action === "work.scope_change" && removeList.length > 0 && !modify && <button type="button" onClick={() => setModify(removeList)}>Change before approving</button>}
            <button type="button" disabled={busy} onClick={() => void act("defer")}>Defer</button>
            <button type="button" className="danger" disabled={busy} onClick={() => void act("reject")}>Reject</button>
          </>}
        </div>
      </div>}
      {open && !mayDecide && <p className="muted small">Deciding needs the permission “{d.permission}”.</p>}
      {!open && can.has("delivery_work") && !d.outcome_rating && <Outcome ws={ws} id={id} onDone={async () => { await reload(); }} />}
    </div>
  );
}

function Payload({ d, keyOf }: { d: Decision; keyOf: (id: string) => string }) {
  const p = d.approved_payload ?? d.payload;
  if (d.action === "work.scope_change") {
    const add = (p.add as string[]) ?? [], remove = (p.remove as string[]) ?? [];
    return <p className="small">Take in: {add.map(keyOf).join(", ") || "nothing"}. Take out: {remove.map(keyOf).join(", ") || "nothing"}.{d.approved_payload && " Approved in a changed version."}</p>;
  }
  if (d.action === "advice" && Array.isArray(p.items)) return <p className="small">Concerns {(p.items as string[]).map(keyOf).join(", ")}.</p>;
  return null;
}

function Outcome({ ws, id, onDone }: { ws: string; id: string; onDone: () => Promise<void> }) {
  const [rating, setRating] = useState("as_expected");
  const [note, setNote] = useState("");
  return (
    <form className="di-inline" onSubmit={(e) => { e.preventDefault(); void di.outcome(ws, id, rating, note).then(onDone); }}>
      <span className="small">How did it turn out?</span>
      <select aria-label="Outcome" value={rating} onChange={(e) => setRating(e.target.value)}><option value="better">Better than expected</option><option value="as_expected">As expected</option><option value="worse">Worse</option><option value="unknown">Unknown</option></select>
      <input aria-label="Note" placeholder="Note" value={note} onChange={(e) => setNote(e.target.value)} className="di-grow" />
      <button type="submit">Record</button>
    </form>
  );
}

/** What an action did, in words. Unknown results are listed as "name: value". */
export function resultText(r: Record<string, unknown>): string {
  if (r.error) return String(r.error);
  const n = (k: string) => Number(r[k] ?? 0);
  if ("added" in r || "removed" in r) return `${n("added")} item(s) taken into ${r.period ?? "the period"}, ${n("removed")} taken out.`;
  if ("items" in r && "moved" in r) return `Closed: ${n("done")} of ${n("items")} item(s) done; ${n("moved")} open item(s) moved ${r.moved_to ? `to ${r.moved_to}` : "out of the period"}.`;
  if (r.sizes && typeof r.sizes === "object") {
    const before = (r.before ?? {}) as Record<string, number>;
    return "Sizing table set: " + Object.entries(r.sizes as Record<string, number>).map(([k, v]) => before[k] !== undefined && before[k] !== v ? `${k} ${before[k]} → ${v} h` : `${k} ${v} h`).join(", ") + ".";
  }
  return Object.entries(r).map(([k, v]) => `${k.replace(/_/g, " ")}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(", ");
}
