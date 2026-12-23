import { useMemo, useState } from "react";
import { api } from "../api";
import { may, useMe } from "../me";
import type { Account, Member, RoleName, Workspace } from "../types";
import { ConfirmDialog } from "./ConfirmDialog";
import { RolesTable } from "./RolesTable";
import { useLoad } from "./useLoad";

/** The people of a project with their roles, and what every role may do in it. Accounts and the roles for all projects: OrganisationPage. */
export function PeopleSettings({ project }: { project: Workspace }) {
  const { me, reload: reloadMe } = useMe();
  const members = useLoad(() => api.members(project.id), [project.id]);
  const using = useMemo(() => api.roles(project.id), [project.id]);
  const accountsOn = me.mode === "password" && me.is_admin;
  const accounts = useLoad(api.accounts, [], accountsOn);
  const [removing, setRemoving] = useState<Member | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const manage = may(me, project.id, "people");
  const roles = members.data?.roles ?? [];
  const list = members.data?.members ?? [];
  const above = members.data?.everywhere ?? [];
  const after = async () => { await Promise.all([members.reload(), reloadMe()]); };
  const save = async (m: Member) => {
    setBusy(true);
    setError(null);
    try { await api.saveMember(project.id, m); await after(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const flip = (m: Member, role: string) => save({ ...m, roles: m.roles.includes(role) ? m.roles.filter((r) => r !== role) : [...m.roles, role] });
  return (
    <div className="settings__people">
      {me.mode === "local" && <p className="notice small">This app runs without sign-in, for one person on their own computer. Anybody who can open it can act as anybody. On a server that others reach, set <code>AUTH_MODE=password</code>: everybody then signs in, and the roles below decide what they see and do.</p>}
      <h2 className="settings__h">People in {project.name}</h2>
      {(error || members.error) && <div className="notice notice--error" role="alert">{error ?? members.error}</div>}
      <div className="table-wrap"><table>
        <thead><tr><th>Person</th>{roles.map((r) => <th key={r.key}>{r.title}</th>)}{manage && <th />}</tr></thead>
        <tbody>{list.map((m) => (
          <tr key={m.user}><td>{m.display_name}{m.display_name !== m.user && <span className="small muted"> {m.user}</span>}</td>
            {roles.map((r) => <td key={r.key}><input type="checkbox" aria-label={`${m.display_name}: ${r.title}`} checked={m.roles.includes(r.key)}
              disabled={busy || !manage || (m.roles.length === 1 && m.roles[0] === r.key)} onChange={() => flip(m, r.key)} /></td>)}
            {manage && <td><button type="button" className="link bad" disabled={busy} aria-label={`Remove ${m.display_name}`} onClick={() => setRemoving(m)}>Remove</button></td>}</tr>))}</tbody>
      </table></div>
      <p className="small muted">{manage ? "A tick is saved at once. A person needs at least one role." : "Your role in this project does not allow changing this."}</p>
      {above.length > 0 && <p className="small">Also here, through the organisation: {above.map((m) => `${m.display_name} (${m.is_admin ? "administrator of the organisation" : roles.filter((r) => m.roles.includes(r.key)).map((r) => r.title).join(", ")})`).join(", ")}.{me.is_admin && <> <a href="#organisation/people">Change it there</a></>}</p>}
      {manage && <AddPerson members={list} roles={roles} accounts={accountsOn ? accounts.data?.accounts ?? [] : null} signIn={me.mode === "password"} onAdd={save} busy={busy} />}

      <h2 className="settings__h">Roles and permissions in {project.name}</h2>
      <p className="small muted">This project follows the {me.is_admin ? <a href="#organisation/roles">roles of the organisation</a> : "roles of the organisation"}. What you change here counts for this project only.</p>
      <RolesTable using={using} onChanged={members.reload} />

      {removing && (
        <ConfirmDialog title={`Remove ${removing.display_name} from ${project.name}?`} confirm="Remove" working="Removing…" onClose={() => setRemoving(null)}
          onConfirm={async () => { await api.removeMember(project.id, removing.user); await after(); }}>
          <p className="small">{me.mode === "password" ? (above.some((m) => m.user === removing.user) ? "They lose their roles in this project, and can still open it through the organisation." : "They can no longer open this project. Their account stays.") : "They are taken off the list."} What they approved stays recorded under their name.</p>
        </ConfirmDialog>
      )}
    </div>
  );
}

function AddPerson({ members, roles, accounts, signIn, onAdd, busy }: {
  members: Member[]; roles: RoleName[]; /** null: they cannot be listed, so the user name is typed. */ accounts: Account[] | null; signIn: boolean; onAdd: (m: Member) => Promise<void>; busy: boolean;
}) {
  const [user, setUser] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState("read_only");
  const free = accounts?.filter((a) => a.active && !members.some((m) => m.user === a.user));
  return (
    <form className="settings__check" onSubmit={async (e) => { e.preventDefault(); await onAdd({ user, display_name: name.trim() || user, roles: [role] }); setUser(""); setName(""); }}>
      {free ? (
        <label className="inline-field">Person <select value={user} onChange={(e) => setUser(e.target.value)}>
          <option value="">{free.length ? "Choose an account" : "Every account is in the project"}</option>
          {free.map((a) => <option key={a.user} value={a.user}>{a.display_name} ({a.user})</option>)}</select></label>
      ) : <label className="inline-field">User name <input value={user} onChange={(e) => setUser(e.target.value.trim())} /></label>}
      {!signIn && <label className="inline-field">Display name <input value={name} onChange={(e) => setName(e.target.value)} /></label>}
      <label className="inline-field">Role <select value={role} onChange={(e) => setRole(e.target.value)}>{roles.map((r) => <option key={r.key} value={r.key}>{r.title}</option>)}</select></label>
      <button type="submit" className="secondary" disabled={busy || user.length < 2}>Add to the project</button>
    </form>
  );
}
