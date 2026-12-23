import { useState } from "react";
import { api } from "../api";
import type { MenuKey } from "../projectMenu";
import { useLoad } from "./useLoad";

/** Which items the menu of each project has. */
export function ProjectMenus({ onChanged }: { onChanged: () => Promise<unknown> }) {
  const { data, error, reload } = useLoad(api.projectMenus, []);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [note, setNote] = useState("");
  async function put(ids: string[] | null, item: MenuKey, on: boolean, text: string) {
    setBusy(true);
    setProblem(null);
    try { await api.switchMenu(ids, item, on); setNote(text); await Promise.all([reload(), onChanged()]); } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }
  if (error || problem) return <div className="notice notice--error" role="alert">{problem ?? error}</div>;
  if (!data) return null;
  if (!data.projects.length) return <p className="muted">There is no project yet. A new project starts with the whole menu.</p>;
  return (
    <>
      <p className="small muted">Untick what a project does not need. It disappears from the menu for everybody in that project, also for administrators, and nothing is deleted. A new project starts with everything.</p>
      <p className="small muted">This decides what people see. What they may do is set under <a href="#organisation/roles">Roles and permissions</a>.</p>
      <p className="small" role="status">{note}</p>
      <div className="table-wrap"><table className="role-table--edit menu-table">
        <thead><tr><th scope="col">Project</th>{data.items.map((i) => <th key={i.key} scope="col">{i.title}<span className="role-table__about">{i.about}</span></th>)}</tr></thead>
        <tbody>
          {data.projects.length > 1 && <tr className="menu-table__all"><th scope="row">All projects</th>{data.items.map((i) => {
            const on = data.projects.filter((p) => !p.off.includes(i.key)).length;
            return <td key={i.key}><input type="checkbox" aria-label={`${i.title} in all projects`} disabled={busy} checked={on === data.projects.length} ref={(x) => { if (x) x.indeterminate = on > 0 && on < data.projects.length; }}
              onChange={() => put(null, i.key, on < data.projects.length, `${i.title} is ${on < data.projects.length ? "on" : "off"} in all projects.`)} /></td>;
          })}</tr>}
          {data.projects.map((p) => <tr key={p.id}><th scope="row">{p.name}{p.archived && <span className="small muted"> (archived)</span>}</th>{data.items.map((i) => {
            const above = !!i.inside && p.off.includes(i.inside), on = !p.off.includes(i.key);
            return <td key={i.key}><input type="checkbox" aria-label={`${i.title} in ${p.name}`} title={above ? "The pipeline is off, so this cannot be opened." : undefined} disabled={busy || above} checked={on && !above}
              onChange={() => put([p.id], i.key, !on, `${i.title} is ${on ? "off" : "on"} in ${p.name}.`)} /></td>;
          })}</tr>)}
        </tbody>
      </table></div>
    </>
  );
}
