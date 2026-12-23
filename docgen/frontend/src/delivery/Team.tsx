import { useState, type FormEvent } from "react";
import { useLoad } from "../components/useLoad";
import { di, type Person } from "./client";
import { confirmThen, useAct } from "./common";
import { Holidays } from "./Holidays";
import { Leave } from "./Leave";

const blank = { person: "", display_name: "", role: "", hours_per_day: "8", allocation: "1", skills: "", active: true, team: "", location: "" };

/** The team of the project and the capacity of each sprint computed from it. */
export function Team({ ws, can }: { ws: string; can: Set<string> }) {
  const people = useLoad(() => di.people(ws), [ws]);
  const periods = useLoad(() => di.periods(ws), [ws]);
  const [f, setF] = useState(blank);
  const [edit, setEdit] = useState<string | null>(null);
  const [pid, setPid] = useState("");
  const cap = useLoad(() => (pid ? di.capacity(ws, pid) : Promise.resolve(null)), [ws, pid]);
  const { act, banner, busy } = useAct(async () => { await Promise.all([people.reload(), cap.reload(), periods.reload()]); });
  const work = can.has("delivery_work");
  const body = () => ({ person: f.person, display_name: f.display_name, role: f.role, hours_per_day: Number(f.hours_per_day), allocation: Number(f.allocation),
    skills: f.skills.split(",").map((s) => s.trim()).filter(Boolean), active: f.active, team: f.team, location: f.location });
  const save = (e: FormEvent) => {
    e.preventDefault();
    void act(() => (edit ? di.changePerson(ws, edit, body()) : di.addPerson(ws, body())), edit ? "Saved." : "Added.").then((r) => { if (r) { setF(blank); setEdit(null); } });
  };
  const open = (p: Person) => { setEdit(p.id); setF({ person: p.person, display_name: p.display_name, role: p.role, hours_per_day: String(p.hours_per_day), allocation: String(p.allocation), skills: p.skills.join(", "), active: p.active, team: p.team ?? "", location: p.location ?? "" }); };
  const sprints = (periods.data?.periods ?? []).filter((p) => ["sprint", "phase"].includes(p.kind));
  const per = sprints.find((p) => p.id === pid);
  const c = cap.data;
  return (
    <div>
      {banner}
      <h2 className="settings__h">Team</h2>
      <p className="muted small">Hours per day and the share of their time on this project give each person's capacity. Days off are set per sprint below; dated leave is under Leave.</p>
      <div className="table-wrap"><table>
        <thead><tr><th>Person</th><th>Role</th><th>Team</th><th>Location</th><th>Hours per day</th><th>On this project</th><th>Skills</th><th>Active</th>{work && <th />}</tr></thead>
        <tbody>{(people.data?.people ?? []).map((p) => <tr key={p.id}><td>{p.person}{p.display_name && <span className="muted small"> {p.display_name}</span>}</td><td>{p.role || "–"}</td><td>{p.team || "–"}</td><td>{p.location || "–"}</td>
          <td>{p.hours_per_day}</td><td>{Math.round(p.allocation * 100)}%</td><td className="small">{p.skills.join(", ") || "–"}</td><td>{p.active ? "yes" : "no"}</td>
          {work && <td className="nowrap"><button type="button" className="di-editbtn" onClick={() => open(p)}>Edit</button>{" "}
            <button type="button" className="link bad" onClick={() => confirmThen(`Remove ${p.person} from the team? Somebody with recorded effort is made inactive instead.`, () => void act(() => di.deletePerson(ws, p.id), `${p.person} removed.`))}>Remove</button></td>}</tr>)}</tbody>
      </table></div>
      {people.data && people.data.people.length === 0 && <p className="muted">Nobody yet.</p>}
      {work && <form className="di-inline" onSubmit={save}>
        <input aria-label="Person (user name)" placeholder="User name" required value={f.person} onChange={(e) => setF({ ...f, person: e.target.value })} />
        <input aria-label="Name" placeholder="Name" value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} />
        <input aria-label="Role" placeholder="Role, e.g. developer" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} />
        <label className="small">h/day <input className="di-num" aria-label="Hours per day" type="number" min="0.5" max="24" step="0.5" value={f.hours_per_day} onChange={(e) => setF({ ...f, hours_per_day: e.target.value })} /></label>
        <label className="small">share <input className="di-num" aria-label="Share on this project" type="number" min="0" max="1" step="0.05" value={f.allocation} onChange={(e) => setF({ ...f, allocation: e.target.value })} /></label>
        <input aria-label="Team" placeholder="Team (own sizing table)" value={f.team} onChange={(e) => setF({ ...f, team: e.target.value })} />
        <input aria-label="Location" placeholder="Location (holiday calendar)" value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} />
        <input aria-label="Skills" placeholder="Skills, comma separated" value={f.skills} onChange={(e) => setF({ ...f, skills: e.target.value })} />
        <label className="small"><input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} /> active</label>
        <button type="submit" disabled={busy}>{edit ? "Save" : "Add"}</button>{edit && <button type="button" className="link" onClick={() => { setEdit(null); setF(blank); }}>Cancel</button>}
      </form>}
      <h2 className="settings__h">Capacity of a sprint</h2>
      <select aria-label="Sprint" value={pid} onChange={(e) => setPid(e.target.value)}><option value="">Choose a sprint</option>{sprints.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.status})</option>)}</select>
      {c && <>
        <p>{c.workdays} working days · focus factor {c.focus_factor} · <strong>computed {c.computed_h} h</strong> · set on the sprint {c.set_h ?? "–"} h{" "}
          {work && per && per.status !== "closed" && c.computed_h !== c.set_h && <button type="button" onClick={() => void act(() => di.changePeriod(ws, per.id, { capacity_hours: c.computed_h }), `Capacity of ${per.name} set to ${c.computed_h} h.`)}>Use {c.computed_h} h for {per.name}</button>}</p>
        <p className="muted small">{c.formula}</p>
        <div className="table-wrap"><table>
          <thead><tr><th>Person</th><th>Role</th><th>Location</th><th>Holidays</th><th>Leave</th><th>Days off</th><th>Capacity</th><th>Assigned</th><th>Load</th></tr></thead>
          <tbody>{(c.people as Record<string, any>[]).map((r) => <tr key={r.person_id}><td>{r.person}</td><td>{r.role || "–"}</td><td>{r.location || "–"}</td><td title={(r.holiday_dates ?? []).join(", ")}>{r.holidays ?? 0}</td>{/* eslint-disable-line @typescript-eslint/no-explicit-any */}
            <td>{r.leave_days ? `${r.leave_days} d` : "–"}</td>
            <td>{work && per?.status !== "closed" ? <input className="di-num" aria-label={`Days off of ${r.person}`} type="number" min="0" step="0.5" defaultValue={r.days_off}
              onBlur={(e) => { const v = Number(e.target.value); if (v !== r.days_off) void act(() => di.setAway(ws, r.person_id, pid, v), `${r.person}: days off saved.`); }} /> : r.days_off}</td>
            <td>{r.hours} h</td><td>{r.assigned_h} h</td><td><span className={`pill ${r.load > 1 ? "pill--bad" : r.load > 0.85 ? "pill--warn" : ""}`}>{r.load === null ? "–" : `${Math.round(r.load * 100)}%`}</span></td></tr>)}</tbody>
        </table></div>
        {Object.keys(c.assigned_to_others).length > 0 && <p className="small warn-text">Assigned to people not in the team: {Object.entries(c.assigned_to_others).map(([k, v]) => `${k} ${v} h`).join(", ")}</p>}
      </>}
      <Leave ws={ws} people={people.data?.people ?? []} canEdit={work} onChange={() => void cap.reload()} />
      <h2 className="settings__h">Holiday calendar</h2>
      <Holidays ws={ws} canEdit={work} />
    </div>
  );
}
