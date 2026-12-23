import { useState, type ComponentType, type FormEvent } from "react";
import { request, send } from "../../api";
import { useLoad } from "../../components/useLoad";
import { useAct } from "../common";

/**
 * Under the insight "Service versions" (backend/app/delivery/intel/devops_env.py): where its data comes from, and a small form to record
 * by hand which version of a service runs in an environment. The matrix itself is the insight's own table.
 */
type Props = { ws: string; can: Set<string>; onChanged: () => void };

interface Matrix {
  environments: { name: string; kind: string; position: number }[];
  services: string[];
  observations: { source: string }[];
  observation_hours: number;
}

const base = (ws: string) => `/api/projects/${ws}/delivery`;

function ServiceVersionSources({ ws, can, onChanged }: Props) {
  const m = useLoad(() => request<Matrix>(`${base(ws)}/service-versions`), [ws]);
  const [f, setF] = useState({ environment: "", service: "", version: "", image: "" });
  const { act, busy, banner } = useAct(m.reload);
  const count = (src: string) => (m.data?.observations ?? []).filter((o) => o.source === src).length;
  const envs = m.data?.environments ?? [];
  async function save(e: FormEvent) {
    e.preventDefault();
    const env = f.environment || envs[0]?.name || "";
    const ok = await act(() => request(`${base(ws)}/service-versions`, send("POST", { ...f, environment: env })),
      `Recorded ${f.service} ${f.version} in ${env}.`);
    if (ok) { setF({ ...f, service: "", version: "", image: "" }); onChanged(); }
  }
  return (
    <section className="ins-records">
      <h3>Where the data comes from</h3>
      <ul className="muted small">
        <li><b>Kubernetes</b> (Import → Connectors, setting <i>namespaces</i> as environment=namespace, e.g. qa=learning-qa): the image tag or
          app.kubernetes.io/version of each Deployment and StatefulSet, replicas ready and health. {m.data && <>Now: {count("kubernetes")} row(s).</>}</li>
        <li><b>Argo CD</b> (Import → Connectors, optional <i>project</i>): version, Git revision, sync status and health of each application; the
          revision synced now is also recorded once as a deployment. {m.data && <>Now: {count("argocd")} row(s).</>}</li>
        <li><b>Deployments with a service</b>, recorded on Quality and release or by a CI/CD connector: used when Kubernetes and Argo CD have
          not reported the service within {m.data?.observation_hours ?? 24} hours (setting environments.observation_hours).</li>
        <li><b>By hand</b>: below. {m.data && <>Now: {count("manual")} row(s).</>}</li>
      </ul>
      <p className="muted small">All connectors only read: nothing is deployed, synced, scaled or rolled back from here.</p>
      {m.error && <div className="notice notice--error" role="alert">{m.error}</div>}
      {banner}
      {can.has("delivery_work") ? (
        <form className="ins-form" onSubmit={save}>
          <label>Environment
            <select value={f.environment || envs[0]?.name || ""} onChange={(e) => setF({ ...f, environment: e.target.value })}>
              {envs.map((x) => <option key={x.name} value={x.name}>{x.name}</option>)}
            </select>
          </label>
          <label>Service<input required value={f.service} list="sv-services" placeholder="api" pattern="[A-Za-z0-9][A-Za-z0-9_.\-/]*" maxLength={120}
            onChange={(e) => setF({ ...f, service: e.target.value })} /></label>
          <datalist id="sv-services">{(m.data?.services ?? []).map((s) => <option key={s} value={s} />)}</datalist>
          <label>Version<input required value={f.version} placeholder="1.5.0" maxLength={120} onChange={(e) => setF({ ...f, version: e.target.value })} /></label>
          <label>Image (optional)<input value={f.image} placeholder="registry/learning/api:1.5.0" maxLength={300} onChange={(e) => setF({ ...f, image: e.target.value })} /></label>
          <button type="submit" className="btn" disabled={busy || !envs.length}>Record the version</button>
        </form>
      ) : <p className="muted small">Recording a version by hand needs the permission to work on delivery.</p>}
    </section>
  );
}

export const EXTRAS: Record<string, ComponentType<Props>> = { service_versions: ServiceVersionSources };
