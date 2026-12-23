import { useLoad } from "../components/useLoad";
import { di, day, STATUS_TITLE } from "./client";

/** A work item, to read: what it is, where it stands, its effort, estimate history and dependencies. Nothing can be changed here
 *  (Edit does that), so it is shown to everybody who may see the plan. */
/** The figures of the plan for the item, so the view says what its row says: an estimate that is the sum of its parts, effort with its parts. */
export interface PlanFigures { estimate_h: number | null; spent_h: number | null; remaining_h?: number | null; basis?: string | null }
const BASIS: Record<string, string> = { hours: "its own", size: "from its T-shirt size", parts: "sum of its parts" };

export function ItemView({ ws, id, plan, onClose }: { ws: string; id: string; plan?: PlanFigures; onClose?: () => void }) {
  const { data: i, error } = useLoad(() => di.item(ws, id), [ws, id]);
  if (!i) return <p className="muted small">{error ?? "Loading…"}</p>;
  const hrs = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${Math.round(v * 10) / 10} h`);
  const facts: [string, string][] = [
    ["Kind", i.kind], ["Status", STATUS_TITLE[i.status] ?? i.status], ["Priority", i.priority || "–"], ["Assignee", i.assignee || "–"],
    ["Size", i.tshirt_size || "–"], ["Points", i.story_points === null ? "–" : String(i.story_points)], ["Estimate", plan ? `${hrs(plan.estimate_h)}${plan.basis && plan.estimate_h !== null ? ` (${BASIS[plan.basis] ?? plan.basis})` : ""}` : hrs(i.estimate_hours)],
    ["Remaining", hrs(plan && plan.remaining_h !== undefined ? plan.remaining_h : i.remaining_hours)],
    ["Spent", plan && plan.spent_h !== i.spent_hours ? `${hrs(plan.spent_h)} (${hrs(i.spent_hours)} on the item itself)` : hrs(i.spent_hours)], ["Starts", i.starts_on ? day(i.starts_on) : "–"], ["Due", i.due_on ? day(i.due_on) : "–"],
    ["Done", i.done_on ? day(i.done_on) : "–"], ["Module", i.module || "–"], ["Requirement type", i.requirement_type || "–"], ["Complexity", i.complexity || "–"],
  ];
  return (
    <div className="di-view" aria-label={`${i.key} ${i.title}`}>
      <div className="di-view__head">
        <h4><code>{i.key}</code> {i.title} {i.unplanned && <span className="pill pill--warn">unplanned</span>}{i.archived && <span className="pill">archived</span>}</h4>
        {onClose && <button type="button" className="di-editbtn" onClick={onClose}>Close</button>}
      </div>
      <dl className="di-view__facts">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      <h5>Description</h5>
      {i.description ? <p className="di-view__text">{i.description}</p> : <p className="muted small">No description.</p>}
      <div className="di-view__cols">
        <section>
          <h5>Effort ({i.worklogs.length})</h5>
          {i.worklogs.length === 0 ? <p className="muted small">No effort recorded.</p>
            : <table className="small"><tbody>{i.worklogs.slice(0, 20).map((w) => <tr key={w.id}><td className="nowrap">{day(w.on_date)}</td><td>{w.person}</td><td>{w.category}</td><td className="num">{w.hours} h</td><td>{w.note}</td></tr>)}</tbody></table>}
          {i.worklogs.length > 20 && <p className="muted small">The 20 latest; all are on the Work tab.</p>}
        </section>
        <section>
          <h5>Estimate history ({i.estimates.length})</h5>
          {i.estimates.length === 0 ? <p className="muted small">No estimate yet.</p>
            : <table className="small"><tbody>{i.estimates.map((e) => <tr key={e.id}><td className="nowrap">{day(e.at)}</td><td>{e.kind}</td>
              <td className="nowrap">{[e.tshirt_size, e.story_points !== null ? `${e.story_points} pt` : null, e.estimate_hours !== null ? `${e.estimate_hours} h` : null].filter(Boolean).join(" · ") || "–"}</td>
              <td>{e.reason.replace(/_/g, " ")}{e.note ? <span className="muted"> · {e.note}</span> : null}</td><td>{e.by}</td></tr>)}</tbody></table>}
        </section>
        <section>
          <h5>Dependencies ({i.dependencies.length})</h5>
          {i.dependencies.length === 0 ? <p className="muted small">None.</p>
            : <ul className="small">{i.dependencies.map((d) => <li key={d.id}>{d.from_key} {d.kind.replace(/_/g, " ")} {d.to_key}{d.note ? <span className="muted"> · {d.note}</span> : null}</li>)}</ul>}
          {i.variance_reasons.length > 0 && <><h5>Why effort differed</h5><ul className="small">{i.variance_reasons.map((v) =>
            <li key={v.id}>{v.category.replace(/_/g, " ")}{v.hours !== null ? ` · ${v.hours} h` : ""}{v.note ? ` · ${v.note}` : ""}</li>)}</ul></>}
        </section>
      </div>
      <p className="small muted">Source: {i.source_system}{i.sources.length ? ` · imported from ${i.sources.map((s) => `${s.file}${s.sheet ? `, sheet ${s.sheet}` : ""}, row ${s.row}`).join("; ")}` : ""} · revision {i.revision}</p>
    </div>
  );
}
