import { useState, type ComponentType, type FormEvent } from "react";
import { request, send } from "../../api";
import { useAct } from "../common";

/**
 * Under the insight "Incident intelligence" (backend/app/delivery/intel/prod_incidents.py): where its data comes from, a button that
 * identifies incidents from firing alerts now, and "Correlate again" for one incident. The tables themselves are the insight's own.
 */
type Props = { ws: string; can: Set<string>; onChanged: () => void };

interface Identified { created: string[]; linked: number; alerts: number; correlated: number }
interface Link { rule: string; confidence: string }
interface Correlation {
  incident: string;
  summary: string;
  confidence: string;
  deployment: (Link & { version: string; service: string; minutes_before: number | null }) | null;
  pull_requests: (Link & { ref: string })[];
  stories: (Link & { key: string })[];
  release: (Link & { name: string }) | null;
  root_cause: { agrees: boolean | null; note?: string };
}

const base = (ws: string) => `/api/projects/${ws}/delivery`;

function IncidentTools({ ws, can, onChanged }: Props) {
  const { act, busy, banner } = useAct();
  const [key, setKey] = useState("");
  const [corr, setCorr] = useState<Correlation | null>(null);
  const work = can.has("delivery_work");

  async function identify() {
    const r = await act(() => request<Identified>(`${base(ws)}/incidents/identify`, send("POST")),
      (x) => x.alerts
        ? `${x.alerts} alert(s): ${x.created.length ? `new incident(s) ${x.created.join(", ")}` : "no new incident"}, ${x.linked} joined an open incident.`
        : "No firing critical or error alerts in production without an incident.");
    if (r) onChanged();
  }

  async function correlate(e: FormEvent) {
    e.preventDefault();
    const k = key.trim();
    if (!k) return;
    const r = await act(() => request<Correlation>(`${base(ws)}/incidents/${encodeURIComponent(k)}/correlate`, send("POST")),
      (x) => `${x.incident} correlated again.`);
    if (r) { setCorr(r); onChanged(); }
  }

  return (
    <section className="ins-records">
      <h3>Where the data comes from</h3>
      <ul className="muted small">
        <li><b>Alerts</b> of Datadog, Prometheus and Grafana (Monitoring and alerts): firing critical or error alerts in production of one service
          within <i>incidents.group_minutes</i> become one incident (INC-A-n) after every pull, or with the button below.</li>
        <li><b>PagerDuty</b> (Import → Connectors → PagerDuty, optional <i>services</i>, <i>service_map</i>): incidents PD-n with their
          acknowledge and resolve times, for MTTA and MTTR.</li>
        <li><b>ServiceNow change requests</b> (Import → Connectors → ServiceNow change requests, optional <i>query</i>): changes implemented
          shortly before an incident are linked to it.</li>
        <li><b>Correlation</b> reads deployments, Kubernetes / Argo CD versions, builds and images, commits, pull requests, stories and releases
          already in the hub. Each link shows its rule and confidence.</li>
      </ul>
      <p className="muted small">The connectors only read: nothing is acknowledged, resolved or created in PagerDuty or ServiceNow.</p>
      {banner}
      {work ? <>
        <p><button type="button" className="btn" disabled={busy} onClick={() => void identify()}>Identify incidents from alerts now</button></p>
        <form className="ins-form" onSubmit={correlate}>
          <label>Incident key<input value={key} placeholder="INC-A-1 or PD-101" maxLength={60} onChange={(e) => setKey(e.target.value)} /></label>
          <button type="submit" className="btn btn--ghost" disabled={busy || !key.trim()}>Correlate again</button>
        </form>
        {corr && <div className="small">
          <p><b>{corr.incident}</b>: {corr.summary} <span className="pill">{corr.confidence}</span></p>
          <ul className="muted">
            {corr.deployment && <li>Deployment {corr.deployment.service} {corr.deployment.version}: {corr.deployment.rule} ({corr.deployment.confidence})</li>}
            {corr.pull_requests.slice(0, 5).map((p) => <li key={p.ref}>PR {p.ref}: {p.rule} ({p.confidence})</li>)}
            {corr.stories.slice(0, 5).map((s) => <li key={s.key}>{s.key}: {s.rule} ({s.confidence})</li>)}
            {corr.release && <li>Release {corr.release.name}: {corr.release.rule} ({corr.release.confidence})</li>}
            {corr.root_cause.note && <li>Root cause intelligence: {corr.root_cause.note}</li>}
          </ul>
        </div>}
      </> : <p className="muted small">Identifying and correlating incidents needs the permission to work on delivery.</p>}
    </section>
  );
}

export const EXTRAS: Record<string, ComponentType<Props>> = { incident_intelligence: IncidentTools };
