import { useState, type ComponentType, type FormEvent } from "react";
import { request, send } from "../../api";
import { useLoad } from "../../components/useLoad";
import { useAct } from "../common";

/**
 * Record forms of Deployment intelligence (backend/app/delivery/intel/devops_deploy.py), shown under the insight.
 * Ask for a deployment approval (its readiness checks first), the approvals with their decision, and record a rollback.
 * The platform never deploys or rolls back: approvals are decided by people in Decisions, and the pipeline asks whether it may deploy.
 */
type Props = { ws: string; can: Set<string>; onChanged: () => void };

interface Check { key: string; title: string; state: "passed" | "failed" | "info"; value: unknown; how: string }
interface Readiness { checks: Check[]; all_passed: boolean; failing: string[]; needs_approval: boolean }
interface Approval {
  id: string; environment: string; service: string; version: string; status: string; status_reason: string; decision_id: string | null;
  decision_number: number | null; checks: Check[]; failing: string[]; note: string; requested_by: string; requested_at: string | null;
  decided_by: string | null; valid_until: string | null; deployment_id: string | null;
}
interface ApprovalList { approvals: Approval[]; environments: string[]; approval_required: string[]; approval_hours: number }
interface Deployment { id: string; environment: string; service: string; version: string; status: string; at: string; failure_reason: string; rollback_of: string | null }

const base = (ws: string) => `/api/projects/${ws}/delivery`;
const when = (s: string | null) => (s ? s.slice(0, 16).replace("T", " ") : "–");
const PILL: Record<string, string> = { approved: "pill--ok", used: "pill--ok", passed: "pill--ok", requested: "pill--warn", expired: "", info: "",
  rejected: "pill--bad", failed: "pill--bad", succeeded: "pill--ok", rolled_back: "pill--warn" };

function Checks({ checks }: { checks: Check[] }) {
  return (
    <table className="table small">
      <thead><tr><th>Check</th><th>Result</th><th>How</th></tr></thead>
      <tbody>{checks.map((c) => <tr key={c.key}><td>{c.title}</td>
        <td><span className={`pill ${PILL[c.state] ?? ""}`}>{c.state === "info" ? "not counted" : c.state}</span></td><td>{c.how}</td></tr>)}</tbody>
    </table>
  );
}

function DeploymentRecords({ ws, can, onChanged }: Props) {
  const list = useLoad(() => request<ApprovalList>(`${base(ws)}/deployments/approvals`), [ws]);
  const recent = useLoad(() => request<{ deployments: Deployment[] }>(`${base(ws)}/deployments/recent?limit=100`), [ws]);
  const reload = async () => { await Promise.all([list.reload(), recent.reload()]); onChanged(); };
  const { act, busy, banner } = useAct(reload);
  const blank = { environment: "production", service: "", version: "", note: "" };
  const [f, setF] = useState(blank);
  const [checks, setChecks] = useState<Readiness | null>(null);
  const [rb, setRb] = useState({ deployment_id: "", to_version: "", reason: "" });
  const work = can.has("delivery_work");

  if (list.error) return <section className="ins-records"><div className="notice notice--error" role="alert">{list.error}</div></section>;
  if (!list.data) return null;
  const { approvals, environments, approval_required, approval_hours } = list.data;
  const bad = (recent.data?.deployments ?? []).filter((d) => d.status !== "rolled_back" && !d.rollback_of);

  async function preview() {
    if (!f.version) return;
    const q = new URLSearchParams({ environment: f.environment, service: f.service, version: f.version });
    const r = await act(() => request<Readiness>(`${base(ws)}/deployments/approvals/checks?${q}`));
    if (r) setChecks(r);
  }
  async function requestApproval(e: FormEvent) {
    e.preventDefault();
    const r = await act(() => request<Approval>(`${base(ws)}/deployments/approvals`, send("POST", f)),
      (x) => `Asked for approval: decision #${x.decision_number}. ${x.failing.length ? `${x.failing.length} check(s) fail.` : "Every check passes."}`);
    if (r) { setF(blank); setChecks(null); }
  }
  async function rollback(e: FormEvent) {
    e.preventDefault();
    const r = await act(() => request<{ rollback: Deployment; rolled_back: Deployment }>(`${base(ws)}/deployments/${rb.deployment_id}/rollback`,
      send("POST", { to_version: rb.to_version, reason: rb.reason })),
      (x) => `Recorded: ${x.rolled_back.version} rolled back to ${x.rollback.version} in ${x.rollback.environment}.`);
    if (r) setRb({ deployment_id: "", to_version: "", reason: "" });
  }

  return (
    <section className="ins-records">
      <h3>Deployment approvals</h3>
      <p className="muted small">The platform does not deploy and does not roll back. A person approves a deployment in Decisions (someone other than
        who asked, with the right to approve releases); the pipeline then asks <code>GET …/deployments/approval?environment=&amp;service=&amp;version=</code>
        {" "}and records the deployment with the approval it got. Approval needed for: {approval_required.join(", ") || "no environment"}; an approval
        is valid for {approval_hours} h and for one deployment.</p>
      {banner}
      {work ? <form className="ins-form" onSubmit={requestApproval}>
        <label>Environment<select value={f.environment} onChange={(e) => { setF({ ...f, environment: e.target.value }); setChecks(null); }}>
          {environments.map((n) => <option key={n}>{n}</option>)}</select></label>
        <label>Service<input value={f.service} placeholder="payment-service (empty: the whole application)"
          onChange={(e) => { setF({ ...f, service: e.target.value }); setChecks(null); }} /></label>
        <label>Version<input required value={f.version} placeholder="2.4.1" onChange={(e) => { setF({ ...f, version: e.target.value }); setChecks(null); }} /></label>
        <label>Note<input value={f.note} placeholder="What it brings, why now" onChange={(e) => setF({ ...f, note: e.target.value })} /></label>
        <button type="button" className="btn btn--ghost" disabled={busy || !f.version} onClick={() => void preview()}>Show the checks</button>
        <button className="btn" disabled={busy || !f.version}>Ask for approval</button>
      </form> : <p className="muted small">Asking for a deployment approval needs the right to plan and update work.</p>}
      {checks && <>
        <p className="small">{checks.all_passed ? "Every counted check passes." : `Failing: ${checks.failing.join(", ")}. The approver sees this.`}
          {!checks.needs_approval && " This environment needs no approval; asking is optional."}</p>
        <Checks checks={checks.checks} />
      </>}
      {approvals.length > 0 ? <div className="table-wrap"><table className="table">
        <thead><tr><th>Requested</th><th>Environment</th><th>Service</th><th>Version</th><th>Status</th><th>Asked by</th><th>Decided by</th>
          <th>Valid until</th><th>Failing checks</th><th>Decision</th></tr></thead>
        <tbody>{approvals.map((a) => <tr key={a.id}>
          <td>{when(a.requested_at)}</td><td>{a.environment}</td><td>{a.service || "–"}</td><td>{a.version}</td>
          <td><span className={`pill ${PILL[a.status] ?? ""}`} title={a.status_reason}>{a.status}</span></td>
          <td>{a.requested_by}</td><td>{a.decided_by ?? "–"}</td><td>{when(a.valid_until)}</td>
          <td className="small">{a.failing.join(", ") || "none"}</td>
          <td>{a.decision_number ? <a href={`#ws-${ws}/delivery/decisions`}>#{a.decision_number}</a> : "–"}</td>
        </tr>)}</tbody>
      </table></div> : <p className="muted small">No deployment approval was asked for yet.</p>}

      <h3>Record a rollback</h3>
      <p className="muted small">When a deployment was rolled back in the CD tool, record it here: the bad deployment is marked rolled back and the version
        rolled back to is recorded as a deployment. Nothing is rolled back by the platform.</p>
      {work ? <form className="ins-form" onSubmit={rollback}>
        <label>Deployment<select required value={rb.deployment_id} onChange={(e) => setRb({ ...rb, deployment_id: e.target.value })}>
          <option value="">Choose…</option>
          {bad.map((d) => <option key={d.id} value={d.id}>{when(d.at)} · {d.environment} · {d.service || "app"} {d.version} ({d.status.replace("_", " ")})</option>)}
        </select></label>
        <label>Rolled back to<input value={rb.to_version} placeholder="empty: the last good version" onChange={(e) => setRb({ ...rb, to_version: e.target.value })} /></label>
        <label>Reason<input required minLength={3} value={rb.reason} onChange={(e) => setRb({ ...rb, reason: e.target.value })} /></label>
        <button className="btn" disabled={busy || !rb.deployment_id}>Record the rollback</button>
      </form> : <p className="muted small">Recording a rollback needs the right to plan and update work.</p>}
    </section>
  );
}

export const EXTRAS: Record<string, ComponentType<Props>> = { deployment_intelligence: DeploymentRecords };
