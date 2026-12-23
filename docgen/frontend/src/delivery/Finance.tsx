/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState, type FormEvent } from "react";
import { useLoad } from "../components/useLoad";
import { day, di, pct } from "./client";
import { HEALTH, confirmThen, useAct } from "./common";

const today = () => new Date().toISOString().slice(0, 10);
const blank = { role: "", person: "", rate: "", bill_rate: "", currency: "INR", valid_from: today() };

/** Cost, budget and margin of the project; its own rates. Only for people with the finance rights. */
export function Finance({ ws, can, onSettings }: { ws: string; can: Set<string>; onSettings: () => void }) {
  const { data, error, reload } = useLoad(() => di.finance(ws), [ws]);
  const [f, setF] = useState(blank);
  const [edit, setEdit] = useState<string | null>(null);
  const { act, banner } = useAct(reload);
  const manage = can.has("finance_manage");
  if (error) return <div className="notice notice--error" role="alert">{error}</div>;
  if (!data) return null;
  const money = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${data.currency} ${Math.round(v).toLocaleString()}`);
  const save = (e: FormEvent) => {
    e.preventDefault();
    const body = { role: f.role, person: f.person, rate: Number(f.rate), bill_rate: f.bill_rate ? Number(f.bill_rate) : null, currency: f.currency, valid_from: f.valid_from };
    void act(() => (edit ? di.changeRate(ws, edit, body) : di.addRate(ws, body)), "Rate saved.").then((r) => { if (r) { setF(blank); setEdit(null); } });
  };
  return (
    <div>
      {banner}
      <h2 className="settings__h">Cost and budget</h2>
      <p className="di-big di-big--health"><span className={`pill ${HEALTH[data.health]}`}>{String(data.health).toUpperCase()}</span> {money(data.cost)} spent{data.budget ? <> of {money(data.budget)} ({pct(data.burn)})</> : <span className="muted small"> · no budget set</span>}</p>
      <div className="table-wrap"><table className="small"><tbody>
        <tr><td>Hours recorded</td><td>{data.hours} h</td><td className="muted" /></tr>
        <tr><td>Estimate at completion</td><td>{money(data.estimate_at_completion)}</td><td className="muted">{data.formulas.estimate_at_completion} · remaining {data.remaining_h} h at {money(data.avg_rate)}/h</td></tr>
        <tr><td>Revenue</td><td>{money(data.revenue)}</td><td className="muted">Σ hours × bill rate</td></tr>
        <tr><td>Margin</td><td>{pct(data.margin)}</td><td className="muted">{data.formulas.margin}</td></tr>
      </tbody></table></div>
      {Object.keys(data.hours_without_rate).length > 0 && <p className="warn-text small">No rate for: {Object.entries(data.hours_without_rate).map(([k, v]) => `${k} (${v} h)`).join(", ")}. Their hours are not in the cost.</p>}
      {!data.budget && can.has("delivery_configure") && <p className="small">Set the budget in <button type="button" className="link" onClick={onSettings}>Settings → finance.budget</button>.</p>}
      <h3 className="settings__h">Cost per person</h3>
      <table className="small"><thead><tr><th>Person</th><th>Role</th><th>Hours</th><th>Cost</th></tr></thead>
        <tbody>{data.by_person.map((p: any) => <tr key={p.person}><td>{p.person}</td><td>{p.role || "–"}</td><td>{p.hours}</td><td>{money(p.cost)}</td></tr>)}</tbody></table>
      <h3 className="settings__h">Rates</h3>
      <p className="muted small">A person's rate comes before their role's; the project's before the organisation's; the latest valid one on the day counts. {data.formulas.cost}</p>
      <table className="small"><thead><tr><th>For</th><th>Cost rate</th><th>Bill rate</th><th>From</th><th>Set in</th>{manage && <th />}</tr></thead>
        <tbody>{data.rates.map((r: any) => <tr key={r.id}><td>{r.person ? `person ${r.person}` : r.role ? `role ${r.role}` : "default"}</td><td>{r.currency} {r.rate}</td><td>{r.bill_rate ?? "–"}</td><td>{day(r.valid_from)}</td>
          <td>{r.project_id ? "project" : "organisation"}</td>
          {manage && <td>{r.project_id && <><button type="button" className="di-editbtn" onClick={() => { setEdit(r.id); setF({ role: r.role, person: r.person, rate: String(r.rate), bill_rate: r.bill_rate === null ? "" : String(r.bill_rate), currency: r.currency, valid_from: r.valid_from }); }}>Edit</button>{" "}
            <button type="button" className="link bad" onClick={() => confirmThen("Remove this rate?", () => void act(() => di.deleteRate(ws, r.id), "Removed."))}>remove</button></>}</td>}</tr>)}</tbody></table>
      {manage && <form className="di-inline" onSubmit={save}>
        <input aria-label="Role" placeholder="Role (or leave empty)" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value, person: e.target.value ? "" : f.person })} />
        <input aria-label="Person" placeholder="or person" value={f.person} onChange={(e) => setF({ ...f, person: e.target.value, role: e.target.value ? "" : f.role })} />
        <input aria-label="Cost rate" className="di-rate" type="number" min="0" step="any" required placeholder="Cost per hour" value={f.rate} onChange={(e) => setF({ ...f, rate: e.target.value })} />
        <input aria-label="Bill rate" className="di-rate" type="number" min="0" step="any" placeholder="Bill per hour" value={f.bill_rate} onChange={(e) => setF({ ...f, bill_rate: e.target.value })} />
        <input aria-label="Currency" maxLength={3} value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase() })} className="di-num" />
        <input aria-label="Valid from" type="date" value={f.valid_from} onChange={(e) => setF({ ...f, valid_from: e.target.value })} />
        <button type="submit">{edit ? "Save" : "Add"}</button>{edit && <button type="button" className="link" onClick={() => { setEdit(null); setF(blank); }}>Cancel</button>}
      </form>}
    </div>
  );
}
