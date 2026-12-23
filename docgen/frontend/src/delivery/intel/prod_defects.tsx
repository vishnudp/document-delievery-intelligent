import { useState, type ComponentType, type FormEvent } from "react";
import { request, send } from "../../api";
import { useLoad } from "../../components/useLoad";
import { useAct } from "../common";

/**
 * Production defects and production quality (backend/app/delivery/intel/prod_defects.py), shown under the two insights.
 * A defect is proposed from an incident and goes into Decisions (incident.defect); only after another person approves it is the bug
 * created in Delivery and written to Jira or ServiceNow. A failed write can be sent again under the same approval.
 */
type Props = { ws: string; can: Set<string>; onChanged: () => void };

type Target = "delivery" | "jira" | "servicenow";
interface TargetState { target: Target; state: "queued" | "written" | "failed" | null; key: string | null; url: string | null; mock: boolean;
  error: string | null; unknown?: boolean; attempts?: number }
interface DefectState {
  incident: { id: string; key: string; title: string; severity: string; status: string; service: string; started_at: string | null };
  state: "none" | "proposed" | "created" | "rejected" | "withdrawn" | "failed" | string;
  via: string | null;
  decision: { id: string; number: number; status: string; proposed_by: string; decided_by: string | null; targets: string[] } | null;
  bug: { id: string; key: string; status: string; done_on: string | null } | null;
  targets: Partial<Record<Target, TargetState>>;
  failed: string[];
  can_propose: boolean;
}
interface DefectList { allowed_targets: Target[]; servicenow_table: string; incidents: DefectState[] }

const base = (ws: string) => `/api/projects/${ws}/delivery`;
const NAME: Record<Target, string> = { delivery: "Delivery", jira: "Jira", servicenow: "ServiceNow" };
const SEV: Record<string, number> = { sev1: 0, sev2: 1, sev3: 2, sev4: 3 };
const PILL: Record<string, string> = { written: "pill--ok", created: "pill--ok", proposed: "pill--warn", queued: "pill--warn", failed: "pill--bad",
  rejected: "pill--bad", withdrawn: "", none: "" };

function Where({ t }: { t?: TargetState }) {
  if (!t || !t.state) return <span className="muted">–</span>;
  if (t.state === "written") {
    const label = <>{t.key}{t.mock && <span className="muted small"> (demonstration)</span>}</>;
    return t.url ? <a href={t.url} target="_blank" rel="noreferrer">{label}</a> : label;
  }
  return <span className={`pill ${PILL[t.state] ?? ""}`} title={t.error ?? ""}>{t.state}</span>;
}

function ProductionDefects({ ws, can, onChanged }: Props) {
  const list = useLoad(() => request<DefectList>(`${base(ws)}/production-defects`), [ws]);
  const reload = async () => { await list.reload(); onChanged(); };
  const { act, busy, banner } = useAct(reload);
  const [incident, setIncident] = useState("");
  const [targets, setTargets] = useState<Target[] | null>(null);
  const [note, setNote] = useState("");
  const work = can.has("delivery_work");

  if (list.error) return <section className="ins-records"><div className="notice notice--error" role="alert">{list.error}</div></section>;
  if (!list.data) return null;
  const { allowed_targets, servicenow_table, incidents } = list.data;
  const open = incidents.filter((i) => i.can_propose)
    .sort((a, b) => (SEV[a.incident.severity] ?? 9) - (SEV[b.incident.severity] ?? 9) || (a.incident.started_at ?? "").localeCompare(b.incident.started_at ?? ""));
  const withDefect = incidents.filter((i) => i.state === "created" || i.state === "proposed");
  const chosen = targets ?? allowed_targets;
  const toggle = (t: Target) => setTargets(chosen.includes(t) ? chosen.filter((x) => x !== t) : [...chosen, t]);

  async function propose(e: FormEvent) {
    e.preventDefault();
    if (!incident) return;
    const r = await act(() => request<DefectState>(`${base(ws)}/incidents/${incident}/defect-proposal`,
      send("POST", { note, targets: ["delivery", ...chosen.filter((t) => t !== "delivery")] })),
      (x) => `Proposed: decision #${x.decision?.number}. Another person approves it in Decisions; nothing is written before that.`);
    if (r) { setIncident(""); setNote(""); setTargets(null); }
  }
  const retry = (inc: DefectState, target: string) => act(() => request<DefectState>(`${base(ws)}/incidents/${inc.incident.id}/defect/retry`,
    send("POST", { target })), (x) => x.failed.length ? `Still failing: ${x.failed.map((t) => NAME[t as Target] ?? t).join(", ")}.` : "Sent.");

  return (
    <section className="ins-records">
      <h3>Propose a production defect</h3>
      <p className="muted small">The defect is built from the incident and what it is correlated with (service, version, deployment, pull requests, stories,
        release, confirmed root cause). It goes into <a href={`#ws-${ws}/delivery/decisions`}>Decisions</a>; a person with the right to approve delivery
        decisions, other than you, approves it. Then the bug is created in Delivery and, when chosen, written to Jira and to ServiceNow
        (table {servicenow_table}). Allowed here: {allowed_targets.map((t) => NAME[t]).join(", ")} (setting incidents.defect_targets). Without
        credentials Jira and ServiceNow are demonstrations and are marked so.</p>
      {banner}
      {work ? (open.length ? <form className="ins-form" onSubmit={propose}>
        <label>Incident<select required value={incident} onChange={(e) => setIncident(e.target.value)}>
          <option value="">Choose…</option>
          {open.map((i) => <option key={i.incident.id} value={i.incident.id}>{i.incident.key} · {i.incident.severity} · {i.incident.title.slice(0, 70)}
            {i.state !== "none" ? ` (last proposal ${i.state})` : ""}</option>)}
        </select></label>
        <fieldset className="ins-targets"><legend>Write to</legend>
          {allowed_targets.map((t) => <label key={t} className="small">
            <input type="checkbox" checked={t === "delivery" || chosen.includes(t)} disabled={t === "delivery"} onChange={() => toggle(t)} /> {NAME[t]}
          </label>)}
        </fieldset>
        <label>Note<input value={note} maxLength={4000} placeholder="Added to the description" onChange={(e) => setNote(e.target.value)} /></label>
        <button className="btn" disabled={busy || !incident}>Propose the defect</button>
      </form> : <p className="muted small">Every incident has a defect or a proposal.</p>)
        : <p className="muted small">Proposing a defect needs the right to plan and update work.</p>}

      <h3>Defects of incidents</h3>
      {withDefect.length ? <div className="table-wrap"><table className="table">
        <thead><tr><th>Incident</th><th>Severity</th><th>State</th><th>Decision</th><th>Delivery</th><th>Jira</th><th>ServiceNow</th><th></th></tr></thead>
        <tbody>{withDefect.map((i) => <tr key={i.incident.id}>
          <td title={i.incident.title}>{i.incident.key}</td><td>{i.incident.severity}</td>
          <td><span className={`pill ${PILL[i.state] ?? ""}`}>{i.state}</span>{i.via && i.via !== "proposal" && <span className="muted small"> ({i.via})</span>}</td>
          <td>{i.decision ? <a href={`#ws-${ws}/delivery/decisions`}>#{i.decision.number}</a> : "–"}</td>
          <td>{i.bug ? <>{i.bug.key} <span className="muted small">{i.bug.status}</span></> : <Where t={i.targets.delivery} />}</td>
          <td><Where t={i.targets.jira} /></td><td><Where t={i.targets.servicenow} /></td>
          <td>{work && (["jira", "servicenow"] as const).filter((t) => ["failed", "queued"].includes(i.targets[t]?.state ?? "")).map((t) =>
            <button key={t} type="button" className="btn btn--ghost btn--small" disabled={busy} title={i.targets[t]?.error ?? ""}
              onClick={() => void retry(i, t)}>Retry {NAME[t]}</button>)}</td>
        </tr>)}</tbody>
      </table></div> : <p className="muted small">No defect was proposed or created yet.</p>}
    </section>
  );
}

function QualityNote() {
  return (
    <section className="ins-records">
      <h3>What feeds these figures</h3>
      <ul className="small muted">
        <li><strong>Releases:</strong> production incidents (their release from the correlation, the incident, the correlated deployment or a deployment
          of their version) and production defects (the release they were found in); per 10 stories = issues ÷ done stories of the release × 10.</li>
        <li><strong>Microservices:</strong> the service of each incident; the same cause is a confirmed root cause shared by two or more incidents.</li>
        <li><strong>Effort:</strong> hours logged on production defects ÷ all hours logged in the window. A production defect is the bug of an incident,
          or a bug whose found_in or environment is production.</li>
        <li><strong>Leakage:</strong> production defects ÷ all defects of a feature (the top parent of the bug, or of the story it was caused by).</li>
        <li><strong>MTTR:</strong> resolved − started of resolved production incidents. Every project you may open:
          {" "}<code>GET /api/organisation/delivery/production-quality</code>, or ask the assistant “What is the MTTR for each project?”.</li>
      </ul>
    </section>
  );
}

export const EXTRAS: Record<string, ComponentType<Props>> = { production_defects: ProductionDefects, production_quality: QualityNote };
