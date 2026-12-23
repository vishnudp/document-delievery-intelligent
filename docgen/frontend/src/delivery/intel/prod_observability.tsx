import type { ComponentType } from "react";

/*
 * Shown under the insight observability (backend/app/delivery/intel/prod_observability.py): where the alerts and metrics come from.
 * It records nothing itself. Key: the insight key.
 */

type Props = { ws: string; can: Set<string>; onChanged: () => void };

const TOOLS = ["prometheus", "grafana", "datadog", "generic"];

function AlertSources({ ws }: Props) {
  const base = `${window.location.origin}/api/hooks/alerts/${ws}`;
  return (
    <section className="ins-records">
      <h3>Where the alerts come from</h3>
      <p className="muted small">Import → Connectors, all read only: nothing is created, muted, silenced or resolved in the tools.</p>
      <ul className="muted small">
        <li><b>Datadog</b>: monitors in Alert, Warn or No Data (OK resolves them); optional metric queries per service become error rate and p95 figures.</li>
        <li><b>Prometheus / Alertmanager</b>: active alerts with their service, env and severity labels; optional PromQL per service.</li>
        <li><b>Grafana alerts</b>: unified alerting, with a link to the dashboard panel.</li>
      </ul>
      <p className="muted small">Or let the tool push alerts as they fire and resolve, with the header <code>X-Alert-Token: &lt;ALERT_WEBHOOK_SECRET&gt;</code> (or <code>Authorization: Bearer …</code>):</p>
      <ul className="small">{TOOLS.map((t) => <li key={t}><code>POST {base}/{t}</code></li>)}</ul>
      <p className="muted small">An alert is recorded once per firing; it is resolved when the tool says so, or when its connector no longer reports it.
        Turning an alert into an incident stays a person's decision.</p>
    </section>
  );
}

export const EXTRAS: Record<string, ComponentType<Props>> = { observability: AlertSources };
