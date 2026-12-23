import type { ReactNode } from "react";
import { api } from "../api";
import type { Me, Workspace } from "../types";

/** Another organisation of the same person. Everything on the screen belongs to the old one, so the page starts again. */
export async function lookAt(id: string, then = "projects") {
  await api.lookAt(id);
  window.location.hash = then;
  window.location.reload();
}

/** The logo of the organisation that is looked at, or the mark of the app. */
export function Brand({ title = "Documentation Pipeline" }: { me?: Me; title?: string }) {
  return <div className="brand"><span className={`brand__mark ${title.startsWith("Delivery") ? "brand__mark--delivery" : ""}`} aria-hidden="true" /><span>{title}</span></div>;
}

/** The organisation's own logo, first in the top bar; its initials until an administrator adds one (Organisation, General). */
export function OrgLogo({ me }: { me: Me }) {
  const o = me.organisation;
  if (!o) return null;
  if (o.logo) return <img className="org-logo" src={o.logo} alt={o.name} title={o.name} />;
  const initials = o.name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
  return <span className="org-logo org-logo--initials" title={o.name} aria-label={o.name}>{initials.length === 1 ? o.name.slice(0, 2).toUpperCase() : initials}</span>;
}

export type Level = "platform" | "organisation" | "project";

/** Platform, organisation, project: where somebody is, and the way to the levels above. What the menu below offers follows from the level. */
export function Where({ me, level, projects, project, onPlatform, onOrganisation, onProject }: {
  me: Me; level: Level; projects: Workspace[]; project: string | null; onPlatform?: () => void; onOrganisation?: () => void; onProject?: (id: string | null) => void;
}) {
  const o = me.organisation;
  return (
    <nav className="where" aria-label="Where you are"><ol>
      {me.is_platform_admin && onPlatform && <li className={level === "platform" ? "is-here" : ""}><span className="where__level" aria-hidden="true">Platform</span>
        <button type="button" aria-label="Platform: all organisations" aria-current={level === "platform" ? "location" : undefined} onClick={onPlatform}>All organisations</button></li>}
      {o && <li className={level === "organisation" ? "is-here" : ""}><span className="where__level" aria-hidden="true">Organisation</span><span className="where__box">
        <button type="button" aria-current={level === "organisation" ? "location" : undefined} aria-label={`Organisation ${o.name}`} title={`Open ${o.name}: its projects, people and settings`} disabled={!onOrganisation} onClick={onOrganisation}>{o.name}</button>
        {me.organisations.length > 1 && <select className="where__other" aria-label="Change the organisation" title="Change the organisation" value={o.id} onChange={(e) => void lookAt(e.target.value)}>
          {me.organisations.map((x) => <option key={x.id} value={x.id}>{x.name}{x.active ? "" : " (paused)"}</option>)}</select>}
      </span></li>}
      {level !== "platform" && onProject && projects.length > 0 && <li className={level === "project" ? "is-here" : project ? "" : "is-open"}>
        <label htmlFor="ws-switch" className="where__level">Project</label>
        <select id="ws-switch" value={project ?? ""} onChange={(e) => onProject(e.target.value || null)}>
          <option value="">{project ? "All projects" : "Choose a project"}</option>
          {projects.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
        </select></li>}
    </ol></nav>
  );
}

/** Something an administrator switched off for this project. */
export function SwitchedOff({ title, project, admin, children }: { title: string; project: string; admin: boolean; children?: ReactNode }) {
  return <main className="main"><h1>{title} is switched off</h1>
    <p>An administrator of your organisation switched this page off for {project}. Nothing was deleted.{admin && <> You can switch it on again under <a href="#organisation/menu">Organisation, Menu</a>.</>}</p>{children}</main>;
}
