import { useState } from "react";
import { useLoad } from "../components/useLoad";
import { di, when } from "./client";

/** Workflows of the project: start one, see where it is, and which decision it waits for. */
export function Workflows({ ws, can, onDecisions }: { ws: string; can: Set<string>; onDecisions: () => void }) {
  const { data, error, reload } = useLoad(() => di.workflows(ws), [ws]);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const periods = useLoad(() => di.periods(ws), [ws]);
  const [pick, setPick] = useState<Record<string, string>>({});
  const titles = new Map((data?.templates ?? []).map((t) => [t.key, t.title]));
  async function start(key: string) {
    setBusy(key);
    setProblem(null);
    try { await di.startWorkflow(ws, key, pick[key] || undefined); await reload(); } catch (e) { setProblem((e as Error).message); } finally { setBusy(null); }
  }
  return (
    <div>
      {(error || problem) && <div className="notice notice--error" role="alert">{error ?? problem}</div>}
      <h2 className="settings__h">Workflows</h2>
      <ul className="di-modules">{data?.templates.map((t) => <li key={t.key}>
        <strong>{t.title}</strong> <span className="pill">{t.own ? "your organisation" : "standard"} · v{t.version}</span>
        {t.own && can.has("delivery_configure") && <button type="button" className="link bad" onClick={() => { if (window.confirm(`Delete the workflow ${t.title}? Runs that are going must finish or be cancelled first; finished runs keep their history.`))
          void di.deleteOrgWorkflow(t.key).then(reload, (e: Error) => setProblem(e.message)); }}>Delete</button>}
        <div className="muted small">{t.description}</div>
        <ol className="small">{t.steps.map((s, i) => <li key={i}>{String(s.title || s.agent || s.type)}{s.type === "approval" ? " (a person decides)" : s.type === "action" ? ` (proposes ${String(s.action)}; a person decides)` : s.type === "condition" ? ` (${String(s.metric)} ${String(s.op)} ${s.value ?? ""}; otherwise ${s.otherwise === "stop" ? "stop" : "a person decides"})` : ""}</li>)}</ol>
        {t.blocked ? <p className="muted small">{t.blocked}</p> : can.has("delivery_work") && <div className="di-inline">
          {t.asks && <select aria-label={`${t.asks} for ${t.title}`} value={pick[t.key] ?? ""} onChange={(e) => setPick({ ...pick, [t.key]: e.target.value })}>
            <option value="">Choose the {t.asks}</option>
            {(periods.data?.periods ?? []).filter((p) => (t.asks_kinds ?? []).includes(p.kind) && p.status !== "closed").map((p) => <option key={p.id} value={p.id}>{p.name} ({p.status})</option>)}</select>}
          <button type="button" disabled={busy === t.key || (!!t.asks && !pick[t.key])} onClick={() => void start(t.key)}>{busy === t.key ? "Running…" : "Start"}</button></div>}
      </li>)}</ul>
      <h2 className="settings__h">Runs</h2>
      {data && data.runs.length === 0 && <p className="muted">No workflow has run yet. Choose a workflow above and press Start; each step that needs a person waits in Decisions.</p>}
      <ul className="di-decisions">{data?.runs.map((r) => <li key={r.id} className="di-decision">
        <div><strong>{titles.get(r.workflow) ?? r.workflow}</strong>{r.context?.period && <span className="muted"> · {r.context.period}</span>} <span className={`pill ${r.status === "succeeded" ? "pill--ok" : r.status === "waiting" ? "pill--warn" : ""}`}>{r.status}</span>
          <span className="muted small"> started by {r.started_by} · {when(r.started_at)}</span>
          {r.status === "waiting" && <> <button type="button" className="link" onClick={onDecisions}>Open the decision it waits for</button>{" "}
            {can.has("delivery_work") && <button type="button" className="link bad" onClick={() => void di.cancelWorkflow(ws, r.id).then(reload)}>Cancel</button>}</>}
        </div>
        {r.error && <p className="warn-text small">{r.error}</p>}
        <ol className="small">{r.history.map((h, i) => <li key={i}>{when(h.at)} · {h.text}</li>)}</ol>
      </li>)}</ul>
    </div>
  );
}
