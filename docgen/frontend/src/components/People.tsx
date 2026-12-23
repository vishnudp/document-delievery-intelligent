import { useEffect, useRef, useState, type FormEvent } from "react";
import { setThemeMode, themeMode, type ThemeMode } from "../themeMode";
import { api, setCurrentUser } from "../api";
import { rolesIn, useMe } from "../me";
import type { Member, RoleName } from "../types";

/** Who is using the app. With sign-in: the account. Without it: "Acting as", which is a name for the record and no protection. */
export function People({ workspaceId }: { workspaceId: string | null }) {
  const { me } = useMe();
  return me.mode === "password" ? <AccountMenu workspaceId={workspaceId} /> : <>{workspaceId && <ActingAs workspaceId={workspaceId} />}</>;
}

function ActingAs({ workspaceId }: { workspaceId: string }) {
  const { me, reload } = useMe();
  const [members, setMembers] = useState<Member[]>([]);
  const [roles, setRoles] = useState<RoleName[]>([]);
  const load = () => { api.members(workspaceId).then((r) => { setMembers(r.members); setRoles(r.roles); }).catch(() => undefined); };
  useEffect(load, [workspaceId]);
  const choose = async (u: string) => { setCurrentUser(u); await reload(); };
  const known = members.some((m) => m.user === me.user);
  return (
    <details className="people" onToggle={(e) => { if (e.currentTarget.open) load(); }}>
      <summary>Acting as {members.find((m) => m.user === me.user)?.display_name ?? me.user}</summary>
      <div className="people__panel">
        <p className="muted small">Choose who you are acting as. Approvals are recorded under this name. There is no sign-in on this computer.</p>
        <ul className="plain-list">
          {members.map((m) => (
            <li key={m.user}>
              <label className="check">
                <input type="radio" name="acting-as" checked={me.user === m.user} onChange={() => choose(m.user)} />
                <span><strong>{m.display_name}</strong> <span className="muted small">{roles.filter((r) => m.roles.includes(r.key)).map((r) => r.title).join(", ")}</span></span>
              </label>
            </li>
          ))}
          {!known && <li className="bad small">{me.user} is not a member of this project.</li>}
        </ul>
        <a className="small" href={`#ws-${workspaceId}/settings/people`}>People and roles</a>
      </div>
    </details>
  );
}

function AccountMenu({ workspaceId }: { workspaceId: string | null }) {
  const { me, reload } = useMe();
  const [changing, setChanging] = useState(false);
  const [form, setForm] = useState({ old: "", next: "" });
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  async function change(e: FormEvent) {
    e.preventDefault();
    try {
      await api.changePassword(form.old, form.next);
      setForm({ old: "", next: "" });
      setChanging(false);
      setNote({ ok: true, text: "Password changed. You were logged out everywhere else." });
    } catch (err) { setNote({ ok: false, text: (err as Error).message }); }
  }
  const roles = rolesIn(me, workspaceId);
  const name = me.display_name || me.user || "";
  const initials = name.split(/[\s._-]+/).filter((w) => /^[\p{L}\p{N}]/u.test(w)).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("") || "?";
  const menu = useRef<HTMLDetailsElement>(null);
  // a click outside, or Escape, closes the menu
  useEffect(() => {
    const out = (e: MouseEvent) => { if (menu.current?.open && !menu.current.contains(e.target as Node)) menu.current.open = false; };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape" && menu.current?.open) menu.current.open = false; };
    document.addEventListener("mousedown", out);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", out); document.removeEventListener("keydown", key); };
  }, []);
  return (
    <details className="profile" ref={menu}>
      <summary aria-label={`Profile of ${name}`}><span className="profile__avatar" aria-hidden="true">{initials}</span><span className="profile__name">{name}</span><span className="profile__chev" aria-hidden="true" /></summary>
      <div className="profile__panel" role="menu">
        <div className="profile__who"><span className="profile__avatar profile__avatar--big" aria-hidden="true">{initials}</span>
          <div><strong>{name}</strong><span className="small muted">{me.user}</span></div></div>
        <dl className="profile__roles small">
          {me.is_platform_admin && <><dt>Platform</dt><dd>Administrator</dd></>}
          {me.organisation && <><dt>{me.organisation.name}</dt><dd>{me.is_admin ? "Administrator" : "Member"}</dd></>}
          {workspaceId && <><dt>This project</dt><dd>{roles.length ? roles.join(", ") : "No role"}</dd></>}
        </dl>
        <div className="profile__section">
          {changing ? (
            <form className="people__add" onSubmit={change}>
              <label>Present password<input type="password" autoComplete="current-password" value={form.old} onChange={(e) => setForm({ ...form, old: e.target.value })} /></label>
              <label>New password<input type="password" autoComplete="new-password" minLength={10} value={form.next} onChange={(e) => setForm({ ...form, next: e.target.value })} /></label>
              <p className="small muted">At least 10 characters.</p>
              <div className="row-actions"><button type="submit" className="secondary" disabled={!form.old || form.next.length < 10}>Save password</button>
                <button type="button" className="link" onClick={() => setChanging(false)}>Cancel</button></div>
            </form>
          ) : <button type="button" className="profile__item" onClick={() => { setNote(null); setChanging(true); }}><span className="profile__ic profile__ic--key" />Change password</button>}
          {note && <p className={note.ok ? "small" : "field__error"} role="status">{note.text}</p>}
          <a className="profile__item" href="#help" onClick={() => { if (menu.current) menu.current.open = false; }}><span className="profile__ic profile__ic--help" />Help and guides</a>
        </div>
        <button type="button" className="profile__item profile__item--out" onClick={async () => { try { await api.signOut(); } finally { window.location.hash = "login"; await reload(); } }}><span className="profile__ic profile__ic--out" />Log out</button>
      </div>
    </details>
  );
}

/** Light, dark or as the computer is set. */
export function ThemeChoice() {
  const [mode, setMode] = useState<ThemeMode>(themeMode);
  const pick = (m: ThemeMode) => { setThemeMode(m); setMode(m); };
  return (
    <div className="profile__section">
      <span className="small muted">Theme</span>
      <div className="theme-choice" role="radiogroup" aria-label="Theme">
        {([["light", "Light"], ["dark", "Dark"], ["system", "System"]] as const).map(([k, t]) =>
          <button key={k} type="button" role="radio" aria-checked={mode === k} className={`theme-choice__btn theme-choice__btn--${k}`} onClick={() => pick(k)}>{t}</button>)}
      </div>
    </div>
  );
}
