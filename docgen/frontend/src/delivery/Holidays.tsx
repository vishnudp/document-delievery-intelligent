import { useState, type ChangeEvent, type FormEvent } from "react";
import { useLoad } from "../components/useLoad";
import { di, type Holiday } from "./client";
import { confirmThen, useAct } from "./common";

/** Public holidays per location. In a project: the organisation's calendar (read only here) and the project's own days.
 *  In the organisation: its calendar for every project. Capacity leaves a holiday out for the people of its location. */
export function Holidays({ ws, canEdit }: { ws?: string; canEdit: boolean }) {
  const [year, setYear] = useState(new Date().getFullYear());
  const list = useLoad(() => (ws ? di.holidays(ws, year) : di.orgHolidays(year)), [ws, year]);
  const [f, setF] = useState({ on_date: "", name: "", location: "" });
  const [csv, setCsv] = useState("");
  const { act, banner, busy } = useAct(async () => { await list.reload(); });
  const add = (e: FormEvent) => {
    e.preventDefault();
    void act(() => (ws ? di.addHoliday(ws, f) : di.addOrgHoliday(f)), `${f.on_date} added.`).then((r) => { if (r) setF({ on_date: "", name: "", location: f.location }); });
  };
  const load = async (e: ChangeEvent<HTMLInputElement>) => { const file = e.target.files?.[0]; if (file) setCsv(await file.text()); };
  const upload = () => void act(async () => {
    const r = await (ws ? di.importHolidays(ws, csv) : di.importOrgHolidays(csv));
    setCsv("");
    return r;
  }, "Calendar imported.").then((r) => r && alertImport(r as { added: number; skipped: number; errors: { row: number; problem: string }[] }));
  const remove = (h: Holiday) => confirmThen(`Remove ${h.name} on ${h.on_date}?`, () => void act(() => (ws ? di.deleteHoliday(ws, h.id) : di.deleteOrgHoliday(h.id)), "Removed."));
  const rows = list.data?.holidays ?? [];
  const locations = [...new Set(rows.map((h) => h.location || "everybody"))];
  return (
    <div>
      {banner}
      <p className="muted small">Holidays are left out of each person's capacity for the people of their location (set on the person). A holiday without a location applies to everybody.
        {ws ? " The organisation's calendar applies to every project; add the project's own days here." : " This calendar applies to every project of the organisation."}</p>
      <div className="di-filters">
        <label className="small">Year <input className="di-num" type="number" min="2000" max="2100" value={year} onChange={(e) => setYear(Number(e.target.value) || year)} /></label>
        <span className="muted small">{rows.length} holiday(s){locations.length ? `: ${locations.join(", ")}` : ""}</span>
      </div>
      <div className="table-wrap"><table>
        <thead><tr><th>Date</th><th>Day</th><th>Holiday</th><th>Location</th><th>Calendar</th>{canEdit && <th />}</tr></thead>
        <tbody>{rows.map((h) => <tr key={h.id}><td>{h.on_date}</td><td>{new Date(`${h.on_date}T00:00:00`).toLocaleDateString(undefined, { weekday: "short" })}</td>
          <td>{h.name}</td><td>{h.location || <span className="muted">everybody</span>}</td><td>{h.scope}</td>
          {canEdit && <td>{(!ws || h.scope === "project") && <button type="button" className="link bad" onClick={() => remove(h)}>Remove</button>}</td>}</tr>)}</tbody>
      </table></div>
      {rows.length === 0 && <p className="muted">No holidays in {year}.</p>}
      {canEdit && <>
        <form className="di-inline" onSubmit={add}>
          <input aria-label="Date" type="date" required value={f.on_date} onChange={(e) => setF({ ...f, on_date: e.target.value })} />
          <input aria-label="Holiday name" placeholder="Name, e.g. Diwali" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <input aria-label="Location" placeholder="Location (empty: everybody)" value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} />
          <button type="submit" disabled={busy}>Add holiday</button>
        </form>
        <details><summary className="small">Import a calendar (CSV: date, name, location)</summary>
          <p className="muted small">One holiday per line, e.g. <code>2027-01-26, Republic Day, India</code>. A date that is there already is skipped.</p>
          <input aria-label="Calendar file" type="file" accept=".csv,.txt" onChange={(e) => void load(e)} />
          <textarea aria-label="Calendar as CSV" rows={4} value={csv} onChange={(e) => setCsv(e.target.value)} placeholder="date, name, location" style={{ width: "100%" }} />
          <p><button type="button" disabled={busy || !csv.trim()} onClick={upload}>Import</button></p>
        </details>
      </>}
    </div>
  );
}

function alertImport(r: { added: number; skipped: number; errors: { row: number; problem: string }[] }) {
  if (r.errors.length || r.skipped) window.alert(`${r.added} added, ${r.skipped} already there, ${r.errors.length} not read${r.errors.length ? `: ${r.errors.slice(0, 5).map((e) => `row ${e.row}: ${e.problem}`).join("; ")}` : ""}.`);
}
