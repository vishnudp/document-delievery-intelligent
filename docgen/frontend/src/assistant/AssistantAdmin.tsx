import { Fold, Folds } from "../components/Folds";
import { useState, type FormEvent } from "react";
import { api } from "../api";
import { useLoad } from "../components/useLoad";
import { SettingsTable } from "../delivery/SettingsTable";
import type { Setting as DiSetting } from "../delivery/client";
import { as } from "./client";
import "./assistant.css";

const show = (v: unknown) => (v === null || v === undefined ? "–" : Array.isArray(v) ? v.join(", ") : typeof v === "boolean" ? (v ? "On" : "Off") : String(v));

/** For administrators of an organisation: the assistant's settings at each level, people, the permission simulator, usage and audit. */
export function AssistantAdmin() {
  return <div className="di">
    <p className="muted">One assistant for the whole platform. Three things are kept apart: whether it is available (these settings), what it may read
      (each person's permissions and the data classification), and what it may prepare (the way of acting; changes always go through the Decision register).
      A lower level can only narrow what a higher level allows.</p>
    <Folds label="Sections of the Assistant's settings">
      <Fold id="settings" title="Settings" note="available, levels, what is in force"><Settings /></Fold>
      <Fold id="people" title="People" note="the level “user”"><People /></Fold>
      <Fold id="simulator" title="Permission simulator"><Simulator /></Fold>
      <Fold id="usage" title="Usage" note="questions, answers, model use"><Usage /></Fold>
      <Fold id="audit" title="Audit trail"><Audit /></Fold>
      <Fold id="catalogue" title="Capabilities (plug-ins)"><Catalogue /></Fold>
    </Folds>
  </div>;
}

function Settings() {
  const projects = useLoad(api.workspaces, []);
  const [level, setLevel] = useState<{ level: string; id?: string }>({ level: "tenant" });
  const cfg = useLoad(() => as.orgConfig(level.level, level.id), [level.level, level.id]);
  const [problem, setProblem] = useState<string | null>(null);
  return <section>
    <label>Level <select aria-label="Level" value={level.id ? `project:${level.id}` : level.level} onChange={(e) => {
      const v = e.target.value;
      setLevel(v.startsWith("project:") ? { level: "project", id: v.slice(8) } : { level: v });
    }}><option value="tenant">The whole organisation</option>{(projects.data ?? []).map((w) => <option key={w.id} value={`project:${w.id}`}>Project: {w.name}</option>)}</select></label>
    {(problem || cfg.error) && <div className="notice notice--error" role="alert">{problem ?? cfg.error}</div>}
    {cfg.data && <>
      <SettingsTable settings={cfg.data.settings as unknown as DiSetting[]} level={level.level} canChange canLock
        onSet={async (key, value, locked) => { setProblem(null); try { await as.setOrgConfig(key, value, locked, level.level, level.id); await cfg.reload(); } catch (e) { setProblem((e as Error).message); throw e; } }} />
      <h3 className="settings__h">In force here (narrow only)</h3>
      <div className="table-wrap"><table><thead><tr><th>Setting</th><th>In force</th><th>Decided at</th></tr></thead>
        <tbody>{cfg.data.settings.filter((s) => s.narrow_only).map((s) => <tr key={s.key}><td>{s.title}</td><td>{show(s.effective)}</td><td>{(s.effective_from ?? "").replace("tenant", "organisation")}</td></tr>)}</tbody></table></div>
    </>}
  </section>;
}

function People() {
  const list = useLoad(as.users, []);
  const [f, setF] = useState({ user: "", enabled: true, read_only: false, note: "" });
  const [problem, setProblem] = useState<string | null>(null);
  async function save(e: FormEvent, body = f) {
    e.preventDefault(); setProblem(null);
    try { await as.setUser(body); setF({ user: "", enabled: true, read_only: false, note: "" }); await list.reload(); } catch (x) { setProblem((x as Error).message); }
  }
  return <section>
    <p className="muted small">Switch the assistant off for a person, or make it read-only for them. Everyone else follows the settings and their roles.</p>
    {problem && <div className="notice notice--error" role="alert">{problem}</div>}
    {!!list.data?.users.length && <div className="table-wrap"><table><thead><tr><th>Person</th><th>Assistant</th><th>Read-only</th><th>Note</th><th>Set by</th><th /></tr></thead>
      <tbody>{list.data.users.map((u) => <tr key={u.user}><td>{u.user}</td><td>{u.enabled ? "on" : "off"}</td><td>{u.read_only ? "yes" : "no"}</td><td>{u.note}</td><td>{u.set_by}</td>
        <td><button type="button" className="link small" onClick={(e) => void save(e as unknown as FormEvent, { user: u.user, enabled: true, read_only: false, note: "" })}>Reset</button></td></tr>)}</tbody></table></div>}
    <form className="di-inline" onSubmit={(e) => void save(e)}>
      <input aria-label="User name" placeholder="User name" required value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} />
      <label><input type="checkbox" checked={f.enabled} onChange={(e) => setF({ ...f, enabled: e.target.checked })} /> assistant on</label>
      <label><input type="checkbox" checked={f.read_only} onChange={(e) => setF({ ...f, read_only: e.target.checked })} /> read-only</label>
      <input aria-label="Note" placeholder="Note" value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
      <button type="submit">Save</button>
    </form>
  </section>;
}

function Simulator() {
  const projects = useLoad(api.workspaces, []);
  const cat = useLoad(as.catalogue, []);
  const [f, setF] = useState({ project_id: "", role: "team_member", user: "" });
  const [out, setOut] = useState<Awaited<ReturnType<typeof as.simulate>> | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  return <section>
    <p className="muted small">What a role, or one person, could ask in a project, and why the rest is refused. Nothing is run.</p>
    <form className="di-inline" onSubmit={(e) => { e.preventDefault(); setProblem(null); as.simulate({ project_id: f.project_id, ...(f.user ? { user: f.user } : { role: f.role }) }).then(setOut).catch((x) => setProblem((x as Error).message)); }}>
      <select aria-label="Project" required value={f.project_id} onChange={(e) => setF({ ...f, project_id: e.target.value })}><option value="">Choose a project</option>
        {(projects.data ?? []).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select>
      <select aria-label="Role" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{(cat.data?.roles ?? []).map((r) => <option key={r} value={r}>{r.replace(/_/g, " ")}</option>)}</select>
      <input aria-label="Or a person" placeholder="or a user name" value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} />
      <button type="submit">Simulate</button>
    </form>
    {problem && <div className="notice notice--error" role="alert">{problem}</div>}
    {out && (!out.on ? <p><strong>Off</strong> for {out.who} in {out.project}: {out.why}</p> : <>
      <p className="small">{out.who} in {out.project}: way of acting <strong>{out.actions}</strong>.</p>
      <div className="table-wrap"><table><thead><tr><th>Capability</th><th>Area</th><th>Kind</th><th>Data</th><th>Available</th><th>Why not</th></tr></thead>
        <tbody>{out.capabilities.map((c) => <tr key={c.key}><td>{c.title}</td><td>{c.area}</td><td>{c.kind}</td><td>{c.classification}</td>
          <td>{c.available ? <span className="pill pill--ok">yes</span> : <span className="pill pill--bad">no</span>}</td><td className="small">{c.why ?? ""}</td></tr>)}</tbody></table></div></>)}
  </section>;
}

function Usage() {
  const [days, setDays] = useState(30);
  const u = useLoad(() => as.usage(days), [days]);
  return <section>
    <label>Last <select aria-label="Days" value={days} onChange={(e) => setDays(Number(e.target.value))}>{[7, 30, 90].map((d) => <option key={d} value={d}>{d} days</option>)}</select></label>
    {u.data && <>
      <p>{u.data.answers} answer(s) to {u.data.people} person(s); on average {u.data.avg_latency_ms} ms.
        {" "}{Object.entries(u.data.by_outcome).map(([k, n]) => `${k}: ${n}`).join(", ")}.</p>
      <p className="small">Feedback: {Object.entries(u.data.feedback).map(([k, n]) => `${k.replace(/_/g, " ")} ${n}`).join(", ") || "none yet"}.
        Tool calls: {Object.entries(u.data.tool_calls).map(([k, n]) => `${k} ${n}`).join(", ") || "none"}.</p>
      {!!u.data.by_capability.length && <div className="table-wrap"><table><thead><tr><th>Capability</th><th>Answers</th></tr></thead>
        <tbody>{u.data.by_capability.map((c) => <tr key={c.capability}><td>{c.capability}</td><td>{c.answers}</td></tr>)}</tbody></table></div>}
      {u.data.tokens && <>
        <h3>Model use and cost</h3>
        <p className="small">Tokens sent {u.data.tokens.in.toLocaleString()}, written {u.data.tokens.out.toLocaleString()}; cost at list price ${u.data.tokens.cost_usd.toFixed(4)}
          <span className="muted"> (local models have no list price: their cost is the server's own)</span>.</p>
        {!!u.data.tokens.by_model.length && <div className="table-wrap"><table className="small"><thead><tr><th>Model</th><th>Answers</th><th>Tokens in</th><th>Tokens out</th><th>Cost</th></tr></thead>
          <tbody>{u.data.tokens.by_model.map((r) => <tr key={r.model}><td>{r.model}</td><td>{r.answers}</td><td>{r.tokens_in.toLocaleString()}</td><td>{r.tokens_out.toLocaleString()}</td>
            <td>{r.priced ? `$${r.cost_usd.toFixed(4)}` : "local: $0"}</td></tr>)}</tbody></table></div>}
        {!!u.data.tokens.recent.length && <details><summary className="small">Last answers that used a model</summary><div className="table-wrap"><table className="small">
          <thead><tr><th>When</th><th>Capability</th><th>Model</th><th>In</th><th>Out</th><th>ms</th></tr></thead>
          <tbody>{u.data.tokens.recent.map((r, i) => <tr key={i}><td>{new Date(r.at).toLocaleString()}</td><td>{r.capability}</td><td>{r.model}</td><td>{r.tokens_in}</td><td>{r.tokens_out}</td><td>{r.ms}</td></tr>)}</tbody>
        </table></div></details>}
      </>}
      {u.data.load && <p className="small"><strong>Load:</strong> model breaker {String(u.data.load.breaker)} ({String(u.data.load.failures_in_a_row)} failure(s) in a row, opened {String(u.data.load.trips)} time(s));
        {" "}{String(u.data.load.running)} of {String(u.data.load.limit)} model call(s) running, {String(u.data.load.waiting)} waiting (at most {String(u.data.load.queue)});
        {" "}{String(u.data.load.answered_without_model_because_busy)} answered from the records alone because the model was busy.</p>}
      {u.data.embeddings && <p className="small"><strong>Meaning (embeddings):</strong> {u.data.embeddings.model} {u.data.embeddings.available ? "available" : "not answering: TF-IDF alone for now"};
        {" "}{u.data.embeddings.cached} text(s) in memory{u.data.embeddings.stored != null && `, ${u.data.embeddings.stored} kept on disk`}, {u.data.embeddings.calls} call(s) to the model.{u.data.embeddings.last_error && <span className="muted"> Last problem: {u.data.embeddings.last_error}</span>}</p>}
      <p className="muted small">The text of questions and answers is not shown here.</p>
    </>}
  </section>;
}

function Audit() {
  const [f, setF] = useState({ user: "", capability: "", outcome: "" });
  const [q, setQ] = useState(f);
  const a = useLoad(() => as.audit(q), [q.user, q.capability, q.outcome]);
  return <section>
    <form className="di-inline" onSubmit={(e) => { e.preventDefault(); setQ(f); }}>
      <input aria-label="User" placeholder="user" value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} />
      <input aria-label="Capability" placeholder="capability" value={f.capability} onChange={(e) => setF({ ...f, capability: e.target.value })} />
      <select aria-label="Outcome" value={f.outcome} onChange={(e) => setF({ ...f, outcome: e.target.value })}><option value="">any outcome</option>
        {["ok", "denied", "clarify", "failed", "proposed", "executed"].map((o) => <option key={o}>{o}</option>)}</select>
      <button type="submit">Filter</button>
    </form>
    {a.data && <div className="table-wrap"><table><thead><tr><th>When</th><th>Person</th><th>Capability</th><th>Project</th><th>Outcome</th><th>Reason</th><th>ms</th></tr></thead>
      <tbody>{a.data.calls.slice(0, 200).map((c, i) => <tr key={i}><td>{new Date(c.at).toLocaleString()}</td><td>{c.user}</td><td>{c.capability}</td><td>{c.project}</td>
        <td>{c.outcome}</td><td className="small">{c.reason}</td><td>{c.ms}</td></tr>)}</tbody></table></div>}
  </section>;
}

function Catalogue() {
  const cat = useLoad(as.catalogue, []);
  return <section>
    <p className="muted small">Each part of the platform registers what the assistant may use. A new module adds its own; the assistant does not change.</p>
    {cat.data && <div className="table-wrap"><table><thead><tr><th>Key</th><th>Title</th><th>Area</th><th>Module</th><th>Permission</th><th>Data</th><th>Kind</th></tr></thead>
      <tbody>{cat.data.capabilities.map((c) => <tr key={c.key}><td><code>{c.key}</code></td><td>{c.title}</td><td>{c.area}</td><td>{c.module ?? "–"}</td>
        <td>{c.permission ?? "–"}</td><td>{c.classification}</td><td>{c.kind}{c.visitor ? " · visitors" : ""}</td></tr>)}</tbody></table></div>}
  </section>;
}
