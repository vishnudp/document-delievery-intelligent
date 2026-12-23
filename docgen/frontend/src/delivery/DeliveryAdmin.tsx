import { useState, type FormEvent } from "react";
import { useLoad } from "../components/useLoad";
import { Fold, Folds } from "../components/Folds";
import { di, type Unit } from "./client";
import { Holidays } from "./Holidays";
import { Integrations, OrgRates, MaturityCompare, Portfolio, WorkflowDesigner } from "./OrgExtras";
import { SettingsTable } from "./SettingsTable";
import "./delivery.css";

/** For administrators of an organisation: business units, the settings that projects inherit, and the plan. */
export function DeliveryOrganisation() {
  const { data, error, reload } = useLoad(di.org, []);
  const [level, setLevel] = useState<{ level: string; id?: string }>({ level: "tenant" });
  const cfg = useLoad(() => di.orgConfig(level.level, level.id), [level.level, level.id]);
  const [unit, setUnit] = useState({ name: "", parent_id: "", description: "" });
  const [problem, setProblem] = useState<string | null>(null);
  const [edit, setEdit] = useState<Unit | null>(null);
  const run = async (f: () => Promise<unknown>) => { setProblem(null); try { await f(); await reload(); } catch (e) { setProblem((e as Error).message); } };
  async function addUnit(e: FormEvent) {
    e.preventDefault();
    setProblem(null);
    try { await di.addUnit({ ...unit, parent_id: unit.parent_id || null }); setUnit({ name: "", parent_id: "", description: "" }); await reload(); } catch (x) { setProblem((x as Error).message); }
  }
  const units = data?.business_units ?? [];
  return (
    <div className="di">
      {(error || problem) && <div className="notice notice--error" role="alert">{error ?? problem}</div>}
      {data && <p className="muted">Plan: {data.entitlement.restricted ? `${data.entitlement.plan ?? "own selection"}: ${data.entitlement.modules.join(", ")}` : "every module that is built"}.
        The administrator of the platform sets the plan.</p>}
      <Folds label="Sections of the Delivery settings">
        <Fold id="inherit" title="Settings that projects inherit" note="by level, with locks">
      <p className="muted">A value set here holds for every project below, unless a lower level changes it. Lock it to stop lower levels from changing it.</p>
      <select aria-label="Level" value={level.id ?? ""} onChange={(e) => setLevel(e.target.value ? { level: "business_unit", id: e.target.value } : { level: "tenant" })}>
        <option value="">The whole organisation</option>{units.map((u) => <option key={u.id} value={u.id}>Business unit: {u.name}</option>)}</select>
      {cfg.error && <div className="notice notice--error" role="alert">{cfg.error}</div>}
      {cfg.data && <SettingsTable settings={cfg.data.settings} level={level.level} canChange canLock
        onSet={async (k, v, l) => { await di.setOrgConfig(k, v, l, level.level, level.id); await Promise.all([cfg.reload(), reload()]); }} />}
        </Fold>
        <Fold id="units" title="Business units and departments" note={`${units.length}`}>
      {units.length === 0 ? <p className="muted">None yet. Projects can belong to one; settings of a unit hold for its projects.</p> :
        <ul className="plain-list">{units.map((u) => <li key={u.id}>{edit?.id === u.id ? <form className="di-inline" onSubmit={(e) => { e.preventDefault(); void run(() => di.changeUnit(u.id, { name: edit.name, parent_id: edit.parent_id || null, description: edit.description })).then(() => setEdit(null)); }}>
          <input aria-label="Name" required minLength={2} value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} />
          <select aria-label="Inside" value={edit.parent_id ?? ""} onChange={(e) => setEdit({ ...edit, parent_id: e.target.value || null })}><option value="">Top level</option>{units.filter((x) => x.id !== u.id).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
          <input aria-label="Description" value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} className="di-grow" />
          <button type="submit">Save</button><button type="button" className="link" onClick={() => setEdit(null)}>Cancel</button></form>
          : <>{u.name}{u.parent_id && <span className="muted small"> in {units.find((x) => x.id === u.parent_id)?.name}</span>}{u.description && <span className="muted small"> · {u.description}</span>}{" "}
            <button type="button" className="di-editbtn" onClick={() => setEdit(u)}>Edit</button>{" "}
            <button type="button" className="link bad" onClick={() => { if (window.confirm(`Delete the business unit ${u.name} and its settings? Only a unit without sub-units or projects can be deleted.`)) void run(() => di.deleteUnit(u.id)); }}>Delete</button></>}</li>)}</ul>}
      <form className="di-inline" onSubmit={addUnit}>
        <input aria-label="Name" placeholder="Name of the unit" required minLength={2} value={unit.name} onChange={(e) => setUnit({ ...unit, name: e.target.value })} />
        <select aria-label="Inside" value={unit.parent_id} onChange={(e) => setUnit({ ...unit, parent_id: e.target.value })}><option value="">Top level</option>{units.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select>
        <input aria-label="Description" placeholder="Description" value={unit.description} onChange={(e) => setUnit({ ...unit, description: e.target.value })} className="di-grow" />
        <button type="submit">Add</button>
      </form>
        </Fold>
        <Fold id="portfolio" title="Portfolio"><Portfolio /></Fold>
        <Fold id="maturity" title="Maturity across projects"><MaturityCompare /></Fold>
        <Fold id="workflows" title="Workflow designer"><WorkflowDesigner /></Fold>
        <Fold id="integrations" title="Integrations"><Integrations /></Fold>
        <Fold id="rates" title="Rates of the organisation"><OrgRates /></Fold>
        <Fold id="holidays" title="Holiday calendar"><Holidays canEdit /></Fold>
      </Folds>
    </div>
  );
}

/** For administrators of the platform: plans, what each organisation may use, and settings of the platform. */
export function DeliveryPlatform() {
  const { data, error, reload } = useLoad(di.platform, []);
  const [problem, setProblem] = useState<string | null>(null);
  const run = async (f: () => Promise<unknown>) => { setProblem(null); try { await f(); await reload(); } catch (e) { setProblem((e as Error).message); } };
  if (!data) return error ? <div className="notice notice--error" role="alert">{error}</div> : null;
  const built = data.modules.filter((m) => m.status === "available").map((m) => m.key);
  return (
    <div className="di">
      {problem && <div className="notice notice--error" role="alert">{problem}</div>}
      <h2 className="settings__h">Plans</h2>
      <p className="muted">Plans are data: change them here. Planned modules can be in a plan; they become usable when they are built.</p>
      {/* one row per module and one column per plan: there are a few plans and many modules, so the table fits the page */}
      <div className="table-wrap"><table className="plans-table">
        <thead><tr><th>Module</th>{data.plans.map((p) => <th key={p.key} className="small plans-table__plan">{p.title}</th>)}</tr></thead>
        <tbody>{data.modules.map((m) => <tr key={m.key}><td title={m.status === "planned" ? `Phase ${m.phase}` : "Built"}>{m.title}{m.status === "planned" ? <span className="muted small"> * planned, phase {m.phase}</span> : ""}</td>
          {data.plans.map((p) => <td key={p.key} className="plans-table__tick">
          <input type="checkbox" aria-label={`${m.title} in ${p.title}`} checked={p.modules.includes(m.key)}
            onChange={(e) => void run(() => di.savePlan(p.key, p.title, e.target.checked ? [...p.modules, m.key] : p.modules.filter((x) => x !== m.key)))} /></td>)}</tr>)}</tbody>
      </table></div>
      <p className="muted small">* not built yet. Built now: {built.join(", ")}.</p>
      <h2 className="settings__h">Organisations</h2>
      <div className="table-wrap"><table>
        <thead><tr><th>Organisation</th><th>Plan</th><th>May use</th></tr></thead>
        <tbody>{data.organisations.map((o) => <tr key={o.id}><td>{o.name}</td><td>
          <select aria-label={`Plan of ${o.name}`} value={o.restricted ? o.plan ?? "" : "*"} onChange={(e) => void run(() => di.setEntitlement(o.id,
            e.target.value === "*" ? { plan: null, extra_modules: [], removed_modules: [], unrestricted: true } : { plan: e.target.value || null, extra_modules: o.extra_modules, removed_modules: o.removed_modules, unrestricted: false }))}>
            <option value="*">No restriction</option>{data.plans.map((p) => <option key={p.key} value={p.key}>{p.title}</option>)}</select></td>
          <td className="small">{o.modules.filter((k) => built.includes(k)).join(", ") || "–"}
            {o.modules.some((k) => !built.includes(k)) && <span className="muted"> · planned, not built yet: {o.modules.filter((k) => !built.includes(k)).join(", ")}</span>}</td></tr>)}</tbody>
      </table></div>
      <h2 className="settings__h">Settings of the platform</h2>
      <SettingsTable settings={data.settings} level="platform" canChange canLock onSet={async (k, v, l) => { await di.setPlatformConfig(k, v, l); await reload(); }} />
    </div>
  );
}
