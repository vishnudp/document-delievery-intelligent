import { useState, type ComponentType, type FormEvent } from "react";
import { request, send } from "../../api";
import { useLoad } from "../../components/useLoad";
import { di, type Item, type Person } from "../client";
import { useAct } from "../common";

/** Record forms of the planning insights (backend/app/delivery/intel/planning.py), shown under the insight they feed. Key: the insight key.
 *  They use the existing routes: items (PATCH …/items/{id}), dependencies (POST …/items/{id}/dependencies) and people (PUT …/people/{id}). */

type Props = { ws: string; can: Set<string>; onChanged: () => void };

/** The work item with exactly this key, or an error that says so. */
async function byKey(ws: string, key: string): Promise<Item & { custom?: Record<string, unknown> }> {
  const k = key.trim().toUpperCase();
  if (!k) throw new Error("Give an item key, for example DDMD-12.");
  const r = await di.items(ws, { q: k, limit: "20" });
  const hit = r.items.find((i) => i.key.toUpperCase() === k);
  if (!hit) throw new Error(`There is no work item ${k}.`);
  return hit as Item & { custom?: Record<string, unknown> };
}

function AcceptanceCriteria({ ws, can, onChanged }: Props) {
  const [key, setKey] = useState("");
  const [text, setText] = useState("");
  const { act, busy, banner } = useAct(onChanged);
  if (!can.has("delivery_work")) return null;
  const save = (e: FormEvent) => {
    e.preventDefault();
    act(async () => {
      const i = await byKey(ws, key);
      await request(`/api/projects/${ws}/delivery/items/${i.id}`,
        send("PATCH", { custom: { ...(i.custom ?? {}), acceptance_criteria: text.trim() }, revision: i.revision }));
      setText("");
      return i.key;
    }, (k) => `Acceptance criteria saved on ${k}.`);
  };
  return (
    <section className="ins-records">
      <h3>Add acceptance criteria</h3>
      <p className="muted small">An item counts as having acceptance criteria when they are set here, or when its description has a heading
        "Acceptance criteria", Given … When … Then, or a checklist ("[ ] …").</p>
      {banner}
      <form className="ins-form" onSubmit={save}>
        <label>Item key<input value={key} onChange={(e) => setKey(e.target.value)} placeholder="DDMD-12" required /></label>
        <label>Acceptance criteria<textarea rows={4} value={text} onChange={(e) => setText(e.target.value)} required
          placeholder={"Given a signed-in customer\nWhen they pay an open invoice\nThen a receipt is sent"} /></label>
        <button className="btn" disabled={busy || !key.trim() || !text.trim()}>Save</button>
      </form>
    </section>
  );
}

function AddDependency({ ws, can, onChanged }: Props) {
  const [from, setFrom] = useState("");
  const [kind, setKind] = useState("depends_on");
  const [to, setTo] = useState("");
  const [note, setNote] = useState("");
  const { act, busy, banner } = useAct(onChanged);
  if (!can.has("delivery_work")) return null;
  const save = (e: FormEvent) => {
    e.preventDefault();
    act(async () => {
      const [a, b] = await Promise.all([byKey(ws, from), byKey(ws, to)]);
      if (a.id === b.id) throw new Error("An item cannot depend on itself.");
      await request(`/api/projects/${ws}/delivery/items/${a.id}/dependencies`, send("POST", { to_item_id: b.id, kind, note: note.trim() }));
      setFrom(""); setTo(""); setNote("");
      return `${a.key} ${kind.replace("_", " ")} ${b.key}`;
    }, (t) => `Recorded: ${t}.`);
  };
  return (
    <section className="ins-records">
      <h3>Record a dependency</h3>
      {banner}
      <form className="ins-form" onSubmit={save}>
        <label>Item<input value={from} onChange={(e) => setFrom(e.target.value)} placeholder="DDMD-12" required /></label>
        <label>Link
          <select value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="depends_on">depends on</option>
            <option value="blocks">blocks</option>
            <option value="relates">relates to</option>
          </select>
        </label>
        <label>Other item<input value={to} onChange={(e) => setTo(e.target.value)} placeholder="DDMD-40" required /></label>
        <label>Note<input value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} /></label>
        <button className="btn" disabled={busy || !from.trim() || !to.trim()}>Add</button>
      </form>
    </section>
  );
}

function SkillRow({ ws, p, onSaved }: { ws: string; p: Person; onSaved: () => void }) {
  const [text, setText] = useState(p.skills.join(", "));
  const [team, setTeam] = useState(p.team);
  const { act, busy, banner } = useAct(onSaved);
  const changed = text !== p.skills.join(", ") || team !== p.team;
  const save = () => act(async () => {
    const skills = text.split(",").map((s) => s.trim()).filter(Boolean);
    if (skills.length > 30) throw new Error("Give at most 30 skills.");
    return di.changePerson(ws, p.id, { ...p, skills, team: team.trim() });
  }, `Saved ${p.display_name || p.person}.`);
  return (
    <tr>
      <td>{p.display_name || p.person}{!p.active && <span className="muted small"> (inactive)</span>}</td>
      <td><input aria-label={`Team of ${p.person}`} value={team} maxLength={60} onChange={(e) => setTeam(e.target.value)} /></td>
      <td><input aria-label={`Skills of ${p.person}`} value={text} onChange={(e) => setText(e.target.value)} placeholder="java:4, spring, sql:2" /></td>
      <td><button className="btn btn--ghost" disabled={busy || !changed} onClick={save}>Save</button>{banner}</td>
    </tr>
  );
}

function Skills({ ws, can, onChanged }: Props) {
  const { data, error, reload } = useLoad(() => di.people(ws), [ws], can.has("delivery_work"));
  if (!can.has("delivery_work")) return null;
  const done = () => { reload(); onChanged(); };
  return (
    <section className="ins-records">
      <h3>Skills of the team</h3>
      <p className="muted small">Skills separated by commas, each with a level from 1 to 5 if you like ("python:4"; 3 when not given).
        Add people on Team → people.</p>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {data && (data.people.length ? (
        <table className="table">
          <thead><tr><th>Person</th><th>Team</th><th>Skills</th><th></th></tr></thead>
          <tbody>{data.people.map((p) => <SkillRow key={`${p.id}:${p.skills.join(",")}:${p.team}`} ws={ws} p={p} onSaved={done} />)}</tbody>
        </table>
      ) : <p className="muted">Nobody is on the team list yet.</p>)}
    </section>
  );
}

export const EXTRAS: Record<string, ComponentType<Props>> = {
  requirement_readiness: AcceptanceCriteria,
  dependency_intelligence: AddDependency,
  resource_skills: Skills,
};
