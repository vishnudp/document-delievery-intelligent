import { useState, type ComponentType, type FormEvent } from "react";
import { request, send } from "../../api";
import { useLoad } from "../../components/useLoad";
import { useAct } from "../common";

/**
 * Record forms of the operations insights (backend/app/delivery/intel/operations*.py), shown under the insight they feed.
 * Environment management: the environment list (edit, reserve, release, health check, add those of the settings).
 * Production monitoring: record an incident; how a monitoring tool pushes figures; where the Sentry and ServiceNow connectors are.
 * Root cause intelligence: confirm the cause of an incident from its candidates, optionally raising a bug.
 */
type Props = { ws: string; can: Set<string>; onChanged: () => void };

interface Env {
  id: string; name: string; kind: string; position: number; url: string; owner: string; status: string; note: string;
  reserved_by: string; reserved_until: string | null; reserved_for: string; reserved: boolean; reservation_expired: boolean; checked_at: string | null;
}
interface EnvList { environments: Env[]; names: string[]; missing: string[] }
interface Incident { id: string; key: string; title: string; severity: string; status: string; service: string; cause: { kind?: string; title?: string }; bug_key: string | null }
interface Candidate { incident: string; rank: number; kind: string; what: string; score: number; why: string; incident_id: string; cause_kind: string; ref: string }
interface Report { sections: { key: string; rows: Record<string, unknown>[] }[] }

const base = (ws: string) => `/api/projects/${ws}/delivery`;
const when = (s: string | null) => (s ? s.slice(0, 16).replace("T", " ") : "–");
const PILL: Record<string, string> = { available: "pill--ok", degraded: "pill--warn", maintenance: "pill--warn", down: "pill--bad" };

// ------------------------------------------------------------------ environments

function EnvEdit({ ws, env, onDone }: { ws: string; env: Env; onDone: () => void }) {
  const [f, setF] = useState({ url: env.url, owner: env.owner, status: env.status, kind: env.kind, position: env.position, note: env.note });
  const { act, busy, banner } = useAct();
  async function save(e: FormEvent) {
    e.preventDefault();
    const ok = await act(() => request<Env>(`${base(ws)}/environments/${env.id}`, send("PUT", { name: env.name, ...f })), "Saved.");
    if (ok) onDone();
  }
  return (
    <form className="ins-form" onSubmit={save}>
      <label>Address<input value={f.url} placeholder="https://qa.example.org/health" onChange={(e) => setF({ ...f, url: e.target.value })} /></label>
      <label>Owner<input value={f.owner} onChange={(e) => setF({ ...f, owner: e.target.value })} /></label>
      <label>Kind<select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
        {["dev", "qa", "uat", "staging", "production", "other"].map((k) => <option key={k}>{k}</option>)}</select></label>
      <label>Order<input type="number" min={0} max={1000} value={f.position} onChange={(e) => setF({ ...f, position: Number(e.target.value) })} /></label>
      <label>Status<select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
        {["available", "degraded", "down", "maintenance"].map((k) => <option key={k}>{k}</option>)}</select></label>
      <label>Note<input value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></label>
      <button className="btn" disabled={busy}>Save</button>
      <button type="button" className="btn btn--ghost" onClick={onDone}>Cancel</button>
      {banner}
    </form>
  );
}

function Environments({ ws, can, onChanged }: Props) {
  const list = useLoad(() => request<EnvList>(`${base(ws)}/environments`), [ws]);
  const { act, busy, banner } = useAct(async () => { await list.reload(); onChanged(); });
  const [editing, setEditing] = useState<string | null>(null);
  const [reserve, setReserve] = useState<{ id: string; hours: number; reserved_for: string } | null>(null);
  const work = can.has("delivery_work");
  const approve = can.has("release_approve");
  if (list.error) return <section className="ins-records"><div className="notice notice--error" role="alert">{list.error}</div></section>;
  if (!list.data) return null;
  const { environments, missing } = list.data;
  return (
    <section className="ins-records">
      <h3>Environments</h3>
      {banner}
      {environments.length > 0 && <table className="table">
        <thead><tr><th>Environment</th><th>Kind</th><th>Status</th><th>Checked</th><th>Address</th><th>Owner</th><th>Reserved</th><th /></tr></thead>
        <tbody>{environments.map((e) => <tr key={e.id}>
          <td>{e.name}</td><td>{e.kind}</td>
          <td><span className={`pill ${PILL[e.status] ?? ""}`}>{e.status}</span></td>
          <td>{when(e.checked_at)}</td><td className="small">{e.url || "–"}</td><td>{e.owner || "–"}</td>
          <td>{e.reserved ? <>{e.reserved_by} until {when(e.reserved_until)}{e.reserved_for && <span className="muted small"> · {e.reserved_for}</span>}</>
            : e.reservation_expired ? <span className="muted">expired ({e.reserved_by})</span> : "free"}</td>
          <td>
            {work && e.url && <button type="button" className="btn btn--ghost" disabled={busy}
              onClick={() => act(() => request<Env & { check: { http_status: number | null; ms: number; error: string } }>(`${base(ws)}/environments/${e.id}/check`, send("POST")),
                (r) => `${e.name}: ${r.status} (${r.check.http_status ?? r.check.error}, ${r.check.ms} ms).`)}>Check</button>}
            {work && !e.reserved && <button type="button" className="btn btn--ghost" onClick={() => setReserve({ id: e.id, hours: 8, reserved_for: "" })}>Reserve</button>}
            {work && e.reserved_by && <button type="button" className="btn btn--ghost" disabled={busy}
              onClick={() => act(() => request<Env>(`${base(ws)}/environments/${e.id}/release`, send("POST")), `${e.name} is free.`)}>Release</button>}
            {approve && <button type="button" className="btn btn--ghost" onClick={() => setEditing(e.id)}>Edit</button>}
          </td>
        </tr>)}</tbody>
      </table>}
      {reserve && <form className="ins-form" onSubmit={(ev) => { ev.preventDefault();
        void act(() => request<Env>(`${base(ws)}/environments/${reserve.id}/reserve`, send("POST", { hours: reserve.hours, reserved_for: reserve.reserved_for })), "Reserved.")
          .then((r) => { if (r) setReserve(null); }); }}>
        <label>Hours<input type="number" min={1} max={720} value={reserve.hours} onChange={(ev) => setReserve({ ...reserve, hours: Number(ev.target.value) })} /></label>
        <label>For what<input value={reserve.reserved_for} placeholder="regression run of the release" onChange={(ev) => setReserve({ ...reserve, reserved_for: ev.target.value })} /></label>
        <button className="btn" disabled={busy}>Reserve</button>
        <button type="button" className="btn btn--ghost" onClick={() => setReserve(null)}>Cancel</button>
      </form>}
      {editing && environments.find((e) => e.id === editing) &&
        <EnvEdit ws={ws} env={environments.find((e) => e.id === editing)!} onDone={() => { setEditing(null); void list.reload(); onChanged(); }} />}
      {missing.length > 0 && <p className="muted small">Not added yet: {missing.join(", ")}.{" "}
        {work && <button type="button" className="btn btn--ghost" disabled={busy}
          onClick={() => act(() => request<{ added: string[] }>(`${base(ws)}/environments/sync`, send("POST")), (r) => `Added ${r.added.join(", ") || "nothing"}.`)}>
          Add the environments from settings</button>}</p>}
      <p className="muted small">The names come from the setting qa.environments. A reservation held by someone else can only be taken over by a release manager.</p>
    </section>
  );
}

// ------------------------------------------------------------------ incidents and service figures

function Monitoring({ ws, can, onChanged }: Props) {
  const envs = useLoad(() => request<EnvList>(`${base(ws)}/environments`), [ws]);
  const blank = { title: "", severity: "sev3", status: "open", service: "", environment: "production", version: "", started_at: "" };
  const [f, setF] = useState(blank);
  const { act, busy, banner } = useAct(onChanged);
  const names = envs.data?.names ?? ["production"];
  async function save(e: FormEvent) {
    e.preventDefault();
    const body = { ...f, started_at: f.started_at ? new Date(f.started_at).toISOString() : null };
    const r = await act(() => request<Incident>(`${base(ws)}/incidents`, send("POST", body)), (x) => `Recorded ${x.key}.`);
    if (r) setF(blank);
  }
  const curl = `curl -X POST ${window.location.origin}${base(ws)}/service-measures \\
  -H 'Content-Type: application/json' -H 'Authorization: Bearer <token>' \\
  -d '[{"service": "auth-service", "metric": "p95_ms", "value": 640},
       {"service": "auth-service", "metric": "availability", "value": 0.9991}]'`;
  return (
    <section className="ins-records">
      <h3>Record an incident</h3>
      {banner}
      {can.has("delivery_work") ? <form className="ins-form" onSubmit={save}>
        <label>Title<input required minLength={3} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
        <label>Severity<select value={f.severity} onChange={(e) => setF({ ...f, severity: e.target.value })}>
          {["sev1", "sev2", "sev3", "sev4"].map((s) => <option key={s}>{s}</option>)}</select></label>
        <label>Status<select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
          {["open", "investigating", "resolved", "closed"].map((s) => <option key={s}>{s}</option>)}</select></label>
        <label>Service<input value={f.service} placeholder="auth-service" onChange={(e) => setF({ ...f, service: e.target.value })} /></label>
        <label>Environment<select value={f.environment} onChange={(e) => setF({ ...f, environment: e.target.value })}>
          {names.map((n) => <option key={n}>{n}</option>)}</select></label>
        <label>Version<input value={f.version} onChange={(e) => setF({ ...f, version: e.target.value })} /></label>
        <label>Started<input type="datetime-local" value={f.started_at} onChange={(e) => setF({ ...f, started_at: e.target.value })} /></label>
        <button className="btn" disabled={busy}>Record</button>
      </form> : <p className="muted small">Recording incidents needs the right to plan and update work.</p>}
      <p className="muted small">Incidents and error groups can also come in by themselves: Import → Connectors → Sentry (production errors) or ServiceNow incidents,
        pulled by hand or on a schedule.</p>
      <details><summary className="small">Push service figures from a monitoring tool</summary>
        <p className="muted small">Error rate and availability are shares (0.995 for 99.5%), p95 in milliseconds. The targets are the setting monitoring.slo.</p>
        <pre className="small">{curl}</pre>
      </details>
    </section>
  );
}

// ------------------------------------------------------------------ confirming a root cause

function RootCause({ ws, can, onChanged }: Props) {
  const list = useLoad(() => request<{ incidents: Incident[] }>(`${base(ws)}/incidents?limit=200`), [ws]);
  const [pick, setPick] = useState("");
  const inc = list.data?.incidents.find((i) => i.id === pick);
  const rep = useLoad(() => request<Report>(`${base(ws)}/insights/root_cause?incident_key=${encodeURIComponent(inc?.key ?? "")}`), [ws, inc?.key], !!inc);
  const cands = ((rep.data?.sections.find((s) => s.key === "candidates")?.rows ?? []) as unknown as Candidate[]).filter((c) => c.incident_id === pick);
  const [choice, setChoice] = useState<string>("");
  const [note, setNote] = useState("");
  const [bug, setBug] = useState(false);
  const { act, busy, banner } = useAct(async () => { await list.reload(); onChanged(); });
  if (!can.has("delivery_work")) return null;
  async function confirm(e: FormEvent) {
    e.preventDefault();
    if (!inc) return;
    const c = cands.find((x) => `${x.cause_kind}:${x.ref}` === choice);
    const body = c ? { kind: c.cause_kind, ref: c.ref, note, raise_bug: bug } : { kind: "other", ref: "", note, raise_bug: bug };
    const r = await act(() => request<Incident>(`${base(ws)}/incidents/${inc.id}/cause`, send("POST", body)),
      (x) => `Cause of ${x.key} confirmed${x.bug_key ? `; bug ${x.bug_key}` : ""}.`);
    if (r) { setChoice(""); setNote(""); setBug(false); }
  }
  return (
    <section className="ins-records">
      <h3>Confirm a root cause</h3>
      {banner}
      <form className="ins-form" onSubmit={confirm}>
        <label>Incident<select value={pick} onChange={(e) => { setPick(e.target.value); setChoice(""); }}>
          <option value="">Choose…</option>
          {(list.data?.incidents ?? []).map((i) => <option key={i.id} value={i.id}>{i.key} {i.title.slice(0, 60)} ({i.severity}, {i.status}){i.cause.kind ? " ✓" : ""}</option>)}
        </select></label>
        {inc && <>
          <label>Cause<select value={choice} onChange={(e) => setChoice(e.target.value)}>
            <option value="">Something else (describe it in the note)</option>
            {cands.map((c) => <option key={`${c.cause_kind}:${c.ref}`} value={`${c.cause_kind}:${c.ref}`}>{c.score} · {c.kind}: {c.what.slice(0, 70)}</option>)}
          </select></label>
          <label>Note<input value={note} required={!choice} onChange={(e) => setNote(e.target.value)} /></label>
          <label className="small"><span><input type="checkbox" checked={bug} disabled={!!inc.bug_key} onChange={(e) => setBug(e.target.checked)} /> Raise a bug for the fix</span></label>
          <button className="btn" disabled={busy}>Confirm</button>
        </>}
      </form>
      {inc?.cause.title && <p className="muted small">Confirmed now: {inc.cause.title}{inc.bug_key ? ` · bug ${inc.bug_key}` : ""}. Confirming again replaces it.</p>}
      {inc && rep.data && !cands.length && <p className="muted small">No candidates line up with this incident; describe the cause in the note.</p>}
    </section>
  );
}

export const EXTRAS: Record<string, ComponentType<Props>> = {
  environment_management: Environments,
  production_monitoring: Monitoring,
  root_cause: RootCause,
};
