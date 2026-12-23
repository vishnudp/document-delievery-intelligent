import { useState } from "react";
import { api } from "../api";
import type { Account, AccountList, RoleName } from "../types";
import { ConfirmDialog } from "./ConfirmDialog";

const titles = (have: string[], roles: RoleName[]) => roles.filter((r) => have.includes(r.key)).map((r) => r.title).join(", ");

/** The roles of one person, in a cell of the list of people. */
export function RolesOf({ a, list }: { a: Account; list: AccountList }) {
  if (a.is_admin) return <>Every right, in every project</>;
  const single = list.projects.filter((p) => a.projects[p.id]?.length);
  if (!a.roles.length && !single.length) return <span className="muted">None: opens no project</span>;
  return <>{a.roles.length > 0 && <span className="roles-of">Every project: {titles(a.roles, list.roles)}</span>}
    {single.map((p) => <span key={p.id} className="roles-of">{p.name}: {titles(a.projects[p.id], p.roles)}</span>)}</>;
}

/** All roles of one person: in every project of the organisation, and in single ones. */
export function PersonRoles({ a, list, onClose, onDone }: { a: Account; list: AccountList; onClose: () => void; onDone: () => Promise<unknown> }) {
  const [everywhere, setEverywhere] = useState(a.roles);
  const [projects, setProjects] = useState(a.projects);
  const flip = (have: string[], r: string) => (have.includes(r) ? have.filter((x) => x !== r) : [...have, r]);
  const box = (where: string, have: string[], roles: RoleName[], set: (r: string[]) => void) => (
    <fieldset className="person-roles"><legend>{where}</legend>
      {roles.map((r) => <label key={r.key} className="check"><input type="checkbox" checked={have.includes(r.key)} onChange={() => set(flip(have, r.key))} /><span>{r.title}</span></label>)}</fieldset>);
  const shown = list.projects.filter((p) => !p.archived || a.projects[p.id]);
  return (
    <ConfirmDialog title={`Roles of ${a.display_name}`} confirm="Save" working="Saving…" safe wide onClose={onClose}
      onConfirm={async () => { await api.setRoles(a.user, everywhere, Object.fromEntries(shown.map((p) => [p.id, projects[p.id] ?? []]))); await onDone(); }}>
      <p className="small muted">Roles add up: what one of them allows, this person may do. Without any role they cannot open a project.</p>
      {box("In every project, also in new ones", everywhere, list.roles, setEverywhere)}
      {shown.map((p) => <div key={p.id}>{box(p.name, projects[p.id] ?? [], p.roles, (r) => setProjects({ ...projects, [p.id]: r }))}</div>)}
      {shown.length === 0 && <p className="small muted">There is no project yet.</p>}
    </ConfirmDialog>
  );
}
