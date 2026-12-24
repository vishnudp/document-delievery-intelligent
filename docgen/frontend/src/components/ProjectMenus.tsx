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
  const [tabsOf, setTabsOf] = useState<string>("");
  async function put(ids: string[] | null, item: MenuKey | `delivery.${string}`, on: boolean, text: string) {
    setBusy(true);
    setProblem(null);
    try { await api.switchMenu(ids, item, on); setNote(text); await Promise.all([reload(), onChanged()]); } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }
  if (error || problem) return <div className="notice notice--error" role="alert">{problem ?? error}</div>;
  if (!data) return null;
  const chosen = data.projects.find((p) => p.id === tabsOf) ?? data.projects.find((p) => !p.archived) ?? data.projects[0];

  /** The tabs of Delivery Intelligence, one project at a time: fewer tabs for a project that does not use them, such as for a demo. */
  const deliveryTabs = () => {
    if (!chosen) return null;
    const partOff = chosen.off.includes("delivery");
    const shown = data.tabs.filter((t) => !chosen.off.includes(t.key)).length;
    return (
      <section className="menu-tabs" aria-labelledby="menu-tabs-title">
        <h3 id="menu-tabs-title">Delivery tabs</h3>
        <p className="small muted">Hide the Delivery Intelligence tabs a project does not use. Overview and Settings always stay. Nothing is deleted: tick a tab again to bring it back.</p>
        <div className="menu-tabs__bar">
          <label className="small">Project{" "}
            <select value={chosen.id} onChange={(e) => setTabsOf(e.target.value)} disabled={busy}>
              {data.projects.map((p) => <option key={p.id} value={p.id}>{p.name}{p.archived ? " (archived)" : ""}</option>)}
            </select>
          </label>
          <span className="small muted">{shown} of {data.tabs.length} shown</span>
          {data.projects.length > 1 && <button type="button" className="link small" disabled={busy}
            onClick={async () => {
              setBusy(true); setProblem(null);
              try {
                for (const t of data.tabs) await api.switchMenu(null, t.key, !chosen.off.includes(t.key));
                setNote(`The Delivery tabs of all projects are now as in ${chosen.name}.`); await Promise.all([reload(), onChanged()]);
              } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
            }}>
            Use these tabs in all projects</button>}
        </div>
        {partOff ? <p className="small muted">Delivery is off in {chosen.name}, so none of its tabs are shown.</p> : (
          <ul className="menu-tabs__list">
            {data.tabs.map((t) => {
              const on = !chosen.off.includes(t.key);
              return <li key={t.key}><label><input type="checkbox" checked={on} disabled={busy}
                onChange={() => put([chosen.id], t.key, !on, `${t.title} is ${on ? "hidden" : "shown"} in ${chosen.name}.`)} /> {t.title}</label></li>;
            })}
          </ul>
        )}
      </section>
    );
  };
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
      {deliveryTabs()}
    </>
  );
}
