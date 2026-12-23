import { useState, type ChangeEvent } from "react";
import { useLoad } from "../components/useLoad";
import { day, di, type Person } from "./client";
import { confirmThen, fileToText, useAct } from "./common";

const today = () => new Date().toISOString().slice(0, 10);

/** Dated leave of the team: typed in, uploaded as CSV, or pulled from the HR system (Import tab, Connectors). Sprint capacity counts it. */
export function Leave({ ws, people, canEdit, onChange }: { ws: string; people: Person[]; canEdit: boolean; onChange: () => void }) {
  const [year, setYear] = useState(new Date().getFullYear());
  const list = useLoad(() => di.leave(ws, year), [ws, year]);
  const { act, banner, busy } = useAct(async () => { await list.reload(); onChange(); });
  const [f, setF] = useState({ person_id: "", starts_on: today(), ends_on: today(), days: "", kind: "vacation" });
  const [csv, setCsv] = useState("");
  const rows = list.data?.leave ?? [];
  return (
    <section>
      {banner}
      <h2 className="settings__h">Leave</h2>
      <p className="muted small">Leave with dates. Its working days inside a sprint, less weekends and holidays, are taken off that person's capacity there. Leave from the HR system
        (connector “HR system (leave)” on the Import tab) is changed in the HR system only; the next pull follows it.</p>
      <div className="di-inline small"><label>Year <select aria-label="Year" value={year} onChange={(e) => setYear(Number(e.target.value))}>{[-1, 0, 1].map((d) => <option key={d}>{new Date().getFullYear() + d}</option>)}</select></label></div>
      {rows.length === 0 ? <p className="muted small">No leave recorded in {year}.</p> : <div className="table-wrap"><table className="small">
        <thead><tr><th>Person</th><th>From</th><th>To</th><th>Days</th><th>Kind</th><th>From where</th>{canEdit && <th />}</tr></thead>
        <tbody>{rows.map((x) => <tr key={x.id}><td>{x.person}</td><td>{day(x.starts_on)}</td><td>{day(x.ends_on)}</td><td>{x.days ?? <span className="muted">working days</span>}</td><td>{x.kind.toLowerCase()}</td>
          <td>{x.source === "hr" ? <span className="pill">HR system</span> : x.source}</td>
          {canEdit && <td>{x.source !== "hr" && <button type="button" className="link bad" onClick={() => confirmThen(`Remove this leave of ${x.person}?`, () => void act(() => di.deleteLeave(ws, x.id), "Removed."))}>Remove</button>}</td>}</tr>)}</tbody>
      </table></div>}
      {canEdit && <>
        <form className="di-inline" onSubmit={(e) => { e.preventDefault(); void act(() => di.addLeave(ws, { person_id: f.person_id, starts_on: f.starts_on, ends_on: f.ends_on, days: f.days ? Number(f.days) : null, kind: f.kind }), "Leave added.")
          .then((r) => r && setF({ ...f, days: "" })); }}>
          <select aria-label="Person" required value={f.person_id} onChange={(e) => setF({ ...f, person_id: e.target.value })}><option value="">Person…</option>{people.map((p) => <option key={p.id} value={p.id}>{p.display_name || p.person}</option>)}</select>
          <label className="small">from <input type="date" required value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value, ends_on: e.target.value > f.ends_on ? e.target.value : f.ends_on })} /></label>
          <label className="small">to <input type="date" required min={f.starts_on} value={f.ends_on} onChange={(e) => setF({ ...f, ends_on: e.target.value })} /></label>
          <label className="small">days <input className="di-num" type="number" min="0.5" step="0.5" placeholder="all" value={f.days} onChange={(e) => setF({ ...f, days: e.target.value })} /></label>
          <select aria-label="Kind" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>{["vacation", "sick", "training", "parental", "other"].map((k) => <option key={k}>{k}</option>)}</select>
          <button type="submit" disabled={busy}>Add leave</button>
        </form>
        <details className="small"><summary>Upload leave as CSV</summary>
          <p className="muted">Columns: person (user name or name), from, to, days (optional, for half days), kind (optional). A first row with names is skipped.</p>
          <input type="file" accept=".csv,.txt" onChange={async (e: ChangeEvent<HTMLInputElement>) => { const file = e.target.files?.[0]; if (file) setCsv(await fileToText(file)); }} />
          <textarea rows={4} value={csv} placeholder={"person,from,to,days,kind\nanya,2027-01-20,2027-01-22,,vacation"} onChange={(e) => setCsv(e.target.value)} />
          <button type="button" disabled={busy || !csv.trim()} onClick={() => void act(() => di.importLeave(ws, csv), (r) => `${r.added} added${r.errors.length ? `; ${r.errors.length} row(s) not used: ${r.errors.slice(0, 3).map((x) => `row ${x.row} ${x.problem}`).join("; ")}` : ""}.`).then((r) => r && setCsv(""))}>Upload</button>
        </details>
      </>}
    </section>
  );
}
