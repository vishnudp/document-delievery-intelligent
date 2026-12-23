import { useState, type FormEvent } from "react";
import { useLoad } from "../components/useLoad";
import { di, pct, type EstimateSuggestion, type Item } from "./client";

/** Which kinds may contain which (backend/app/delivery/hierarchy.py). */
export const PARENTS: Record<string, string[]> = {
  epic: [], story: ["epic"], requirement: ["epic"], spike: ["epic"], support: ["epic"], bug: ["epic", "story", "requirement"],
  task: ["story", "requirement", "bug", "spike", "support"], subtask: ["task", "story", "bug"],
};
const HINT: Record<string, string> = {
  epic: "Quarter planning: give the epic a T-shirt size. Its stories' estimates add up below it.",
  story: "Refinement: story points and a T-shirt size or hours. When its tasks have hours, their sum is the story's estimate.",
  task: "Sprint planning: hours. A task is in the sprint of its story.",
  subtask: "Hours. A sub-task is in the sprint of its parent.",
};

const num = (s: string) => (s.trim() === "" ? null : Number(s));
const str = (v: number | null | undefined) => (v === null || v === undefined ? "" : String(v));

/** Change the estimate and the place in the plan of one work item. Saves only what changed, with the revision that was read,
 *  so a change by somebody else in between is refused instead of overwritten. */
export function ItemEditor({ ws, id, onSaved, onClose }: { ws: string; id: string; onSaved: () => void | Promise<void>; onClose?: () => void }) {
  const it = useLoad(() => di.item(ws, id), [ws, id]);
  const periods = useLoad(() => di.periods(ws), [ws]);
  const all = useLoad(() => di.items(ws, {}), [ws]);
  const cfg = useLoad(() => di.config(ws), [ws]);
  const list = (key: string) => (cfg.data?.settings.find((s) => s.key === key)?.value as string[] | undefined) ?? [];
  const sizes = (cfg.data?.settings.find((s) => s.key === "estimation.tshirt_hours")?.value as Record<string, number> | undefined) ?? {};
  const [f, setF] = useState<Record<string, string> | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [why, setWhy] = useState({ reason: "", note: "" });
  const [sug, setSug] = useState<EstimateSuggestion | null>(null);
  const [scope, setScope] = useState("project");
  const i = it.data;
  if (!i) return <p className="muted small">{it.error ?? "Loading…"}</p>;
  const start: Record<string, string> = {
    title: i.title, kind: i.kind, parent_id: i.parent_id ?? "", tshirt_size: i.tshirt_size ?? "", story_points: str(i.story_points),
    estimate_hours: str(i.estimate_hours), remaining_hours: str(i.remaining_hours), assignee: i.assignee ?? "",
    period_id: i.period_id ?? "", quarter_id: i.quarter_id ?? "", release_id: i.release_id ?? "",
  };
  const v = f ?? start;
  const set = (k: string, x: string) => setF({ ...v, [k]: x });
  const ps = periods.data?.periods ?? [];
  const allowed = PARENTS[v.kind];
  const parents = (all.data?.items ?? []).filter((x) => x.id !== i.id && (!allowed || allowed.includes(x.kind)) && x.status !== "cancelled");
  const follows = (v.kind === "task" || v.kind === "subtask") && !!v.parent_id;
  const changed = Object.keys(start).filter((k) => v[k] !== start[k]);
  const sprintStatus = ps.find((p) => p.id === i.period_id)?.status;
  const estimateChanged = changed.some((k) => ["tshirt_size", "story_points", "estimate_hours"].includes(k));
  const needsWhy = estimateChanged && (sprintStatus === "active" || sprintStatus === "closed");

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!changed.length) { setNote("Nothing changed."); return; }
    const body: Partial<Item> & Record<string, unknown> = { revision: i!.revision };
    for (const k of changed) {
      if (k === "story_points" || k === "estimate_hours" || k === "remaining_hours") body[k] = num(v[k]);
      else if (k === "parent_id" || k === "period_id" || k === "quarter_id" || k === "release_id") body[k] = v[k] || null;
      else body[k] = v[k];
    }
    if (follows) { delete body.period_id; delete body.quarter_id; delete body.release_id; }
    if (estimateChanged && why.reason) { body.estimate_reason = why.reason; body.estimate_note = why.note; }
    setBusy(true);
    setProblem(null);
    setNote(null);
    try {
      await di.changeItem(ws, i!.id, body);
      setF(null);
      setWhy({ reason: "", note: "" });
      await it.reload();
      await onSaved();
      setNote("Saved.");
    } catch (err) { setProblem((err as Error).message); } finally { setBusy(false); }
  }

  const sizeH = v.tshirt_size && sizes[v.tshirt_size] !== undefined ? sizes[v.tshirt_size] : null;
  return (
    <form className="di-edit" onSubmit={(e) => void save(e)}>
      <div className="di-row"><h4>Estimate and plan of {i.key}</h4>{onClose && <button type="button" className="link" onClick={onClose}>Close</button>}</div>
      {HINT[v.kind] && <p className="muted small">{HINT[v.kind]}</p>}
      <div className="di-fields">
        <label className="field"><span>Title</span><input value={v.title} required onChange={(e) => set("title", e.target.value)} /></label>
        <label className="field"><span>Kind</span><select value={v.kind} onChange={(e) => setF({ ...v, kind: e.target.value, ...(e.target.value === "epic" ? { period_id: "", parent_id: "" } : {}) })}>
          {(list("work.kinds").length ? list("work.kinds") : Object.keys(PARENTS)).map((k) => <option key={k}>{k}</option>)}</select></label>
        {(!allowed || allowed.length > 0) && <label className="field"><span>Parent {allowed && <span className="muted small">({allowed.join(" or ")})</span>}</span>
          <select value={v.parent_id} onChange={(e) => set("parent_id", e.target.value)}><option value="">None</option>
            {parents.map((x) => <option key={x.id} value={x.id}>{x.kind}: {x.key} {x.title.slice(0, 50)}</option>)}</select></label>}
        <label className="field"><span>T-shirt size {sizeH !== null && <span className="muted small">= {sizeH} h</span>}</span>
          <select value={v.tshirt_size} onChange={(e) => set("tshirt_size", e.target.value)}><option value="">None</option>
            {(list("work.tshirt_sizes").length ? list("work.tshirt_sizes") : Object.keys(sizes)).map((s) => <option key={s} value={s}>{s}{sizes[s] !== undefined ? ` (${sizes[s]} h)` : ""}</option>)}</select></label>
        <label className="field"><span>Story points</span><input type="number" min="0" step="any" value={v.story_points} onChange={(e) => set("story_points", e.target.value)} /></label>
        <label className="field"><span>Estimate (hours)</span><input type="number" min="0" step="any" value={v.estimate_hours} onChange={(e) => set("estimate_hours", e.target.value)} placeholder={sizeH !== null ? `from size: ${sizeH}` : ""} /></label>
        <label className="field"><span>Remaining (hours)</span><input type="number" min="0" step="any" value={v.remaining_hours} onChange={(e) => set("remaining_hours", e.target.value)} placeholder="estimate − effort" /></label>
        <label className="field"><span>Assignee</span><input value={v.assignee} onChange={(e) => set("assignee", e.target.value)} /></label>
        {follows ? <p className="muted small">Sprint, quarter and release come from its parent; move the parent to move it.</p> : <>
          {v.kind !== "epic" && <label className="field"><span>Sprint or phase</span><select value={v.period_id} onChange={(e) => set("period_id", e.target.value)}><option value="">None (backlog)</option>
            {ps.filter((p) => ["sprint", "phase", "milestone"].includes(p.kind) && (p.status !== "closed" || p.id === start.period_id)).map((p) => <option key={p.id} value={p.id}>{p.name} ({p.status})</option>)}</select></label>}
          <label className="field"><span>Quarter</span><select value={v.quarter_id} onChange={(e) => set("quarter_id", e.target.value)}><option value="">{v.period_id ? "From the sprint" : "None"}</option>
            {ps.filter((p) => p.kind === "quarter" && (p.status !== "closed" || p.id === start.quarter_id)).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
          <label className="field"><span>Release</span><select value={v.release_id} onChange={(e) => set("release_id", e.target.value)}><option value="">None</option>
            {ps.filter((p) => p.kind === "release" && (p.status !== "closed" || p.id === start.release_id)).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        </>}
      </div>
      <div className="di-similar">
        <div className="di-inline small">
          <button type="button" disabled={busy} onClick={() => { setProblem(null); di.suggestEstimate(ws, { title: v.title, description: i.description ?? "", kind: v.kind, item_id: i.id, scope })
            .then(setSug, (e: Error) => setProblem(e.message)); }}>Suggest from similar finished items</button>
          <select aria-label="Compare with" value={scope} onChange={(e) => setScope(e.target.value)}><option value="project">in this project</option><option value="organisation">in the whole organisation</option></select>
        </div>
        {sug && <div className="small">
          {sug.hours === null ? <p className="muted">No similar finished item ({sug.compared_with} compared). {sug.confidence_reason}</p> : <>
            <p>About <strong>{sug.hours} h</strong>{sug.size && <> · size <strong>{sug.size}</strong> <span className="muted">({sug.size_table} table)</span></>} · confidence {sug.confidence}{" "}
              <button type="button" className="link" onClick={() => setF({ ...v, estimate_hours: String(sug.hours), ...(sug.size ? { tshirt_size: sug.size } : {}) })}>Use it in the form</button></p>
            <table className="small"><thead><tr><th>Similar item</th><th>Similarity</th><th>Estimate</th><th>Took</th><th>Difference</th></tr></thead>
              <tbody>{sug.similar.map((x) => <tr key={`${x.project}${x.key}`}><td>{x.key} {x.title.slice(0, 60)}{x.project && scope === "organisation" ? <span className="muted"> · {x.project}</span> : null}</td>
                <td>{pct(x.similarity)}</td><td>{x.estimate_h ?? "–"} h</td><td>{x.spent_h === null ? <span className="muted">no effort</span> : `${x.spent_h} h`}</td>
                <td>{x.variance === null ? "–" : `${x.variance > 0 ? "+" : ""}${Math.round(x.variance * 100)}%`}</td></tr>)}</tbody></table>
            <p className="muted">{sug.formula}. {sug.confidence_reason} Nothing is saved until you press Save.</p></>}
        </div>}
      </div>
      {estimateChanged && <div className="di-fields">
        <label className="field"><span>Why the estimate changes {needsWhy ? <strong>(needed: the sprint is {sprintStatus})</strong> : <span className="muted small">(optional)</span>}</span>
          <select value={why.reason} required={needsWhy} onChange={(e) => setWhy({ ...why, reason: e.target.value })}><option value="">{needsWhy ? "Choose…" : "Refinement"}</option>
            {list("estimation.revision_reasons").map((r) => <option key={r} value={r}>{r.replace(/_/g, " ")}</option>)}</select></label>
        <label className="field"><span>Note</span><input value={why.note} onChange={(e) => setWhy({ ...why, note: e.target.value })} placeholder="What was learnt" /></label>
      </div>}
      <p className="muted small">Moving an item into or out of an active sprint is refused here: propose it with <strong>Change scope</strong> on the Work tab, so that it is decided.</p>
      {problem && <div className="notice notice--error" role="alert">{problem}</div>}
      {note && <div className="notice notice--ok" role="status">{note}</div>}
      <div className="di-inline">
        <button type="submit" className="primary" disabled={busy || !changed.length}>{busy ? "Saving…" : "Save"}</button>
        {changed.length > 0 && <button type="button" className="link" onClick={() => { setF(null); setProblem(null); }}>Undo changes</button>}
        {changed.length > 0 && <span className="muted small">Changed: {changed.map((k) => k.replace(/_id$/, "").replace(/_/g, " ")).join(", ")}</span>}
      </div>
    </form>
  );
}
