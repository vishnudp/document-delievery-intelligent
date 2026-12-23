/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState, type FormEvent } from "react";
import { useLoad } from "../components/useLoad";
import { day, di, pct, type WorkflowTemplate } from "./client";
import { HEALTH, confirmThen, useAct } from "./common";

const AGENTS = ["data_health", "plan_check", "delivery_review", "estimation_review", "delivery_forecast", "release_readiness"];
const ACTIONS = ["period.close", "work.scope_change", "baseline.freeze", "estimation.calibrate", "release.approve", "report.approve", "sizing.restore", "advice"];
const MODULES = ["delivery", "estimation", "forecasting", "qa", "release", "meetings", "documents"];

/** Across projects: the portfolio by business unit, client and vendor. */
export function Portfolio() {
  const { data, error } = useLoad(di.portfolio, []);
  if (error) return <div className="notice notice--error" role="alert">{error}</div>;
  if (!data) return null;
  const group = (title: string, rows: any[]) => <div><h3 className="settings__h">{title}</h3><div className="table-wrap"><table className="small"><thead><tr><th /><th>Projects</th><th>Items done</th><th>Decisions waiting</th><th>Forecast red</th></tr></thead>
    <tbody>{rows.map((g) => <tr key={g.name}><td>{g.name}</td><td>{g.projects}</td><td>{g.done} of {g.items}</td><td>{g.open_decisions}</td><td>{g.red ? <span className="pill pill--bad">{g.red}</span> : 0}</td></tr>)}</tbody></table></div></div>;
  return (
    <section>
      <p className="muted small">Projects with delivery switched on that you may work in. The figures are the latest checks of each project, with their date.</p>
      <div className="table-wrap"><table>
        <thead><tr><th>Project</th><th>Business unit</th><th>Client</th><th>Vendor</th><th>Done</th><th>Waiting decisions</th><th>Data health</th><th>Forecast</th></tr></thead>
        <tbody>{data.projects.map((p) => <tr key={p.id}><td>{p.name}<div className="muted small">{p.methodology}</div></td><td>{p.business_unit ?? "–"}</td><td>{p.client || "–"}</td><td>{p.vendor || "–"}</td>
          <td>{pct(p.done_share)} <span className="muted small">{p.done}/{p.items}</span></td><td>{p.open_decisions}</td>
          <td>{p.data_health === null ? "–" : pct(p.data_health)}{p.data_health_at && <div className="muted small">{day(p.data_health_at)}</div>}</td>
          <td>{p.forecast ? <span className={`pill ${HEALTH[p.forecast]}`}>{p.forecast}</span> : "–"}{p.forecast_likely && <div className="muted small">likely {day(p.forecast_likely)}</div>}</td></tr>)}</tbody>
      </table></div>
      <div className="di-grid di-grid--tables">{group("By business unit", data.by_business_unit)}{group("By client", data.by_client)}{group("By vendor", data.by_vendor)}</div>
    </section>
  );
}

/** Maturity of the projects side by side: the last assessment (or, without one, the level the records suggest) and the gap to the average. */
export function MaturityCompare() {
  const { data, error } = useLoad(di.orgMaturity, []);
  if (error) return <div className="notice notice--error" role="alert">{error}</div>;
  if (!data || data.projects.length === 0) return null;
  const cell = (v: number | null | undefined) => (v === null || v === undefined ? "–" : v.toFixed(1));
  const gap = (v: number | null | undefined) => (v === null || v === undefined ? null : <span className={`small ${v < -0.4 ? "warn-text" : "muted"}`}> {v > 0 ? "+" : ""}{v.toFixed(1)}</span>);
  return (
    <section>
      <p className="muted small">Levels 1 (initial) to 5 (optimising). {data.formula}. A project without an assessment is shown by what its records suggest, marked “measured only”.
        A gap of more than 0.4 below the average is marked.</p>
      <div className="table-wrap"><table className="small">
        <thead><tr><th>#</th><th>Project</th><th>Overall</th>{data.dimensions.map((d) => <th key={d}>{d}</th>)}<th>Basis</th></tr></thead>
        <tbody>{[...data.projects].sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99)).map((p) => { const own = p.assessed?.scores ?? p.measured.scores;
          return <tr key={p.id}><td>{p.rank ?? "–"}</td><td>{p.name}</td><td><strong>{cell(p.overall)}</strong></td>
            {data.dimensions.map((d) => <td key={d}>{cell(own[d])}{gap(p.gap[d])}</td>)}
            <td>{p.basis === "assessment" ? <>assessed {day(p.assessed!.at)}</> : <span className="muted">measured only</span>}</td></tr>; })}
          <tr className="muted"><td /><td>Average</td><td>{cell(data.average_overall)}</td>{data.dimensions.map((d) => <td key={d}>{cell(data.average[d])}</td>)}<td /></tr></tbody>
      </table></div>
    </section>
  );
}

/** The integrations that exist, what each brings, and whether the organisation allows it. */
export function Integrations() {
  const { data } = useLoad(di.orgIntegrations, []);
  const [off, setOff] = useState<string[] | null>(null);
  const cfg = useLoad(() => di.orgConfig("tenant"), []);
  const current = off ?? ((cfg.data?.settings.find((s) => s.key === "integrations.disabled")?.value as string[]) ?? []);
  const { act, banner } = useAct(async () => { await cfg.reload(); setOff(null); });
  const toggle = (k: string) => { const next = current.includes(k) ? current.filter((x) => x !== k) : [...current, k]; void act(() => di.setOrgConfig("integrations.disabled", next, false, "tenant"), "Saved."); };
  return (
    <section>
      {banner}
      <div className="table-wrap"><table>
        <thead><tr><th>Integration</th><th>Brings</th><th>Module</th><th>How it connects</th><th>Status</th><th>Allowed</th></tr></thead>
        <tbody>{(data?.integrations ?? []).map((i) => <tr key={i.key}><td>{i.title}</td><td className="small">{i.what}</td><td>{i.module}</td><td className="small">{i.how}</td>
          <td><span className={`pill ${i.status === "built" ? "pill--ok" : ""}`}>{i.status}</span></td>
          <td><input type="checkbox" aria-label={`Allow ${i.title}`} checked={!current.includes(i.key)} onChange={() => toggle(i.key)} /></td></tr>)}</tbody>
      </table></div>
    </section>
  );
}

/** Cost and bill rates that hold for every project unless a project sets its own. */
export function OrgRates() {
  const { data, error, reload } = useLoad(di.orgRates, []);
  const [f, setF] = useState({ role: "", person: "", rate: "", bill_rate: "", currency: "INR", valid_from: new Date().toISOString().slice(0, 10) });
  const { act, banner } = useAct(reload);
  if (error) return null;
  const add = (e: FormEvent) => { e.preventDefault(); void act(() => di.addOrgRate({ ...f, rate: Number(f.rate), bill_rate: f.bill_rate ? Number(f.bill_rate) : null }), "Rate added."); };
  return (
    <section>
      {banner}
      <table className="small"><thead><tr><th>For</th><th>Cost rate</th><th>Bill rate</th><th>From</th><th /></tr></thead>
        <tbody>{(data?.rates ?? []).map((r) => <tr key={r.id}><td>{r.person ? `person ${r.person}` : r.role ? `role ${r.role}` : "default"}</td><td>{r.currency} {r.rate}</td><td>{r.bill_rate ?? "–"}</td><td>{day(r.valid_from)}</td>
          <td><button type="button" className="link bad" onClick={() => confirmThen("Remove this rate?", () => void act(() => di.deleteOrgRate(r.id), "Removed."))}>remove</button></td></tr>)}</tbody></table>
      <form className="di-inline" onSubmit={add}>
        <input aria-label="Role" placeholder="Role" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} />
        <input aria-label="Person" placeholder="or person" value={f.person} onChange={(e) => setF({ ...f, person: e.target.value })} />
        <input aria-label="Cost rate" className="di-rate" type="number" min="0" step="any" required placeholder="Cost per hour" value={f.rate} onChange={(e) => setF({ ...f, rate: e.target.value })} />
        <input aria-label="Bill rate" className="di-rate" type="number" min="0" step="any" placeholder="Bill per hour" value={f.bill_rate} onChange={(e) => setF({ ...f, bill_rate: e.target.value })} />
        <input aria-label="Currency" className="di-num" maxLength={3} value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase() })} />
        <input aria-label="Valid from" type="date" value={f.valid_from} onChange={(e) => setF({ ...f, valid_from: e.target.value })} />
        <button type="submit">Add</button>
      </form>
    </section>
  );
}

type Step = Record<string, any>;

/** Write the organisation's own workflows from steps; the server checks each step before saving. */
export function WorkflowDesigner() {
  const { data, reload } = useLoad(di.orgWorkflows, []);
  const [w, setW] = useState<{ key: string; title: string; description: string; module: string; active: boolean; steps: Step[] } | null>(null);
  const { act, banner } = useAct(reload);
  const edit = (t?: WorkflowTemplate) => setW(t ? { key: t.key, title: t.title, description: t.description, module: t.module, active: t.active, steps: t.steps as Step[] }
    : { key: "", title: "", description: "", module: "delivery", active: true, steps: [{ type: "agent", agent: "data_health", title: "" }] });
  const setStep = (n: number, s: Step) => w && setW({ ...w, steps: w.steps.map((x, i) => (i === n ? s : x)) });
  const move = (n: number, d: number) => { if (!w) return; const s = [...w.steps]; const [x] = s.splice(n, 1); s.splice(n + d, 0, x); setW({ ...w, steps: s }); };
  const blankOf = (type: string): Step => ({ agent: { type, agent: "data_health", title: "" }, condition: { type, metric: "data_health.score", op: ">=", value: 0.7, otherwise: "ask", title: "" },
    approval: { type, title: "A person decides", summary: "", risk: "medium" }, action: { type, action: "period.close", title: "Close the period", payload: { period_id: "$period" } } } as Record<string, Step>)[type];
  return (
    <section>
      {banner}
      <p className="muted small">Standard workflows can be copied and changed; your own ones can be deleted. Placeholders: <code>$sprint</code>, <code>$quarter</code>, <code>$release</code>, <code>$period</code> are filled when a run starts.</p>
      <ul className="plain-list">{(data?.templates ?? []).map((t) => <li key={t.key}><strong>{t.title}</strong> <span className="pill">{t.own ? "own" : "standard"} · v{t.version}</span> <span className="muted small">{t.steps.length} steps</span>{" "}
        <button type="button" className="di-editbtn" onClick={() => edit(t.own ? t : { ...t, key: `${t.key}_own`, title: `${t.title} (own)` })}>{t.own ? "Edit" : "Copy and change"}</button></li>)}</ul>
      <button type="button" onClick={() => edit()}>New workflow</button>
      {w && <form className="panel di-edit" onSubmit={(e) => { e.preventDefault(); void act(() => di.saveOrgWorkflow(w.key, { title: w.title, description: w.description, module: w.module, active: w.active, steps: w.steps }), "Workflow saved.").then((r) => r && setW(null)); }}>
        <div className="di-fields">
          <label className="field"><span>Key</span><input required pattern="[A-Za-z0-9_]+" value={w.key} onChange={(e) => setW({ ...w, key: e.target.value })} /></label>
          <label className="field"><span>Title</span><input required minLength={2} value={w.title} onChange={(e) => setW({ ...w, title: e.target.value })} /></label>
          <label className="field"><span>Module</span><select value={w.module} onChange={(e) => setW({ ...w, module: e.target.value })}>{MODULES.map((m) => <option key={m}>{m}</option>)}</select></label>
          <label className="field"><span>Active</span><input type="checkbox" checked={w.active} onChange={(e) => setW({ ...w, active: e.target.checked })} /></label>
        </div>
        <label className="field"><span>Description</span><input value={w.description} onChange={(e) => setW({ ...w, description: e.target.value })} /></label>
        <ol>{w.steps.map((s, n) => <li key={n} className="di-inline small">
          <select aria-label="Step type" value={s.type} onChange={(e) => setStep(n, blankOf(e.target.value))}>{["agent", "condition", "approval", "action"].map((x) => <option key={x}>{x}</option>)}</select>
          {s.type === "agent" && <select aria-label="Agent" value={s.agent} onChange={(e) => setStep(n, { ...s, agent: e.target.value })}>{AGENTS.map((a) => <option key={a}>{a}</option>)}</select>}
          {s.type === "condition" && <><input aria-label="Metric" value={s.metric} onChange={(e) => setStep(n, { ...s, metric: e.target.value })} />
            <select aria-label="Operator" value={s.op} onChange={(e) => setStep(n, { ...s, op: e.target.value })}>{[">=", ">", "<=", "<", "==", "exists"].map((o) => <option key={o}>{o}</option>)}</select>
            <input aria-label="Value" className="di-num" type="number" step="any" value={s.value ?? ""} onChange={(e) => setStep(n, { ...s, value: e.target.value === "" ? null : Number(e.target.value) })} />
            <select aria-label="Otherwise" value={s.otherwise} onChange={(e) => setStep(n, { ...s, otherwise: e.target.value })}><option value="ask">otherwise a person decides</option><option value="stop">otherwise stop</option></select></>}
          {s.type === "action" && <><select aria-label="Action" value={s.action} onChange={(e) => setStep(n, { ...s, action: e.target.value })}>{ACTIONS.map((a) => <option key={a}>{a}</option>)}</select>
            <input aria-label="Payload" placeholder='{"period_id": "$period"}' defaultValue={JSON.stringify(s.payload ?? {})} onBlur={(e) => { try { setStep(n, { ...s, payload: JSON.parse(e.target.value || "{}") }); } catch { /* left as it was */ } }} /></>}
          {s.type === "approval" && <select aria-label="Risk" value={s.risk} onChange={(e) => setStep(n, { ...s, risk: e.target.value })}>{["low", "medium", "high", "critical"].map((r) => <option key={r}>{r}</option>)}</select>}
          <input aria-label="Title of the step" placeholder="Title" value={s.title ?? ""} onChange={(e) => setStep(n, { ...s, title: e.target.value })} className="di-grow" />
          <button type="button" className="link" disabled={n === 0} onClick={() => move(n, -1)}>↑</button><button type="button" className="link" disabled={n === w.steps.length - 1} onClick={() => move(n, 1)}>↓</button>
          <button type="button" className="link bad" onClick={() => setW({ ...w, steps: w.steps.filter((_, i) => i !== n) })}>remove</button></li>)}</ol>
        <div className="di-inline"><button type="button" onClick={() => setW({ ...w, steps: [...w.steps, blankOf("approval")] })}>Add a step</button>
          <button type="submit" className="primary">Save the workflow</button><button type="button" className="link" onClick={() => setW(null)}>Cancel</button>
          <span className="muted small">Saving makes a new version; runs that are going keep theirs.</span></div>
      </form>}
    </section>
  );
}
