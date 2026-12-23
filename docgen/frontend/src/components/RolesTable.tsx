import { Fragment, useEffect, useState, type FormEvent } from "react";
import { useMe } from "../me";
import type { RoleRow, RolesState } from "../types";
import { ConfirmDialog } from "./ConfirmDialog";

export interface RolesApi {
  load: () => Promise<RolesState>;
  add: (title: string, can: string[]) => Promise<RolesState>;
  save: (key: string, can: string[], title?: string) => Promise<RolesState>;
  drop: (key: string) => Promise<RolesState>;
}

const same = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));

/** What every role may do, as ticks. For the organisation, or for one project where it differs. `using` keeps its identity. */
export function RolesTable({ using, onChanged }: { using: RolesApi; onChanged?: () => Promise<unknown> }) {
  const { reload: reloadMe } = useMe();
  const [data, setData] = useState<RolesState | null>(null);
  const [draft, setDraft] = useState<Record<string, string[]>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [dropping, setDropping] = useState<RoleRow | null>(null);
  const [renaming, setRenaming] = useState<{ key: string; title: string } | null>(null);
  const [fresh, setFresh] = useState({ title: "", like: "read_only" });
  useEffect(() => { using.load().then(setData).catch((e: Error) => setError(e.message)); }, [using]);
  if (!data) return error ? <div className="notice notice--error" role="alert">{error}</div> : <p className="muted">Loading…</p>;

  const here = data.level;
  const canOf = (r: RoleRow) => draft[r.key] ?? r.can;
  const dirty = data.roles.filter((r) => draft[r.key] && !same(draft[r.key], r.can));
  const done = async (next: RolesState, text: string) => { setData(next); setNote(text); await Promise.all([reloadMe(), onChanged?.()]); };
  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    setNote(null);
    try { await fn(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  function flip(r: RoleRow, p: string) {
    const now = canOf(r);
    // everything else needs "see", and without it nothing is left
    const next = now.includes(p) ? (p === "see" ? [] : now.filter((x) => x !== p)) : [...new Set([...now, p, "see"])];
    setNote(null);
    setDraft({ ...draft, [r.key]: next });
  }
  const save = () => act(async () => {
    let next = data;
    for (const r of dirty) {
      next = await using.save(r.key, draft[r.key]);
      setDraft(({ [r.key]: _, ...rest }) => rest);
      setData(next);
    }
    await done(next, "Saved. It counts from now on.");
  });
  const add = (e: FormEvent) => {
    e.preventDefault();
    const like = data.roles.find((r) => r.key === fresh.like);
    void act(async () => { await done(await using.add(fresh.title, like ? canOf(like) : []), `Added ${fresh.title.trim()}. Tick below what it may do.`); setFresh({ title: "", like: "read_only" }); });
  };
  const rename = (e: FormEvent) => {
    e.preventDefault();
    const r = data.roles.find((x) => x.key === renaming?.key);
    if (r && renaming) void act(async () => { await done(await using.save(r.key, r.can, renaming.title), "Renamed."); setRenaming(null); });
  };
  const off = busy || !data.may_change;
  return (
    <>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      <div className="table-wrap"><table className="role-table role-table--edit">
        <thead><tr><th>May</th>{data.roles.map((r) => (
          <th key={r.key}>{renaming?.key === r.key ? (
            <form onSubmit={rename}><input aria-label={`New name for ${r.title}`} value={renaming.title} maxLength={60} autoFocus onChange={(e) => setRenaming({ key: r.key, title: e.target.value })} />
              <span className="row-actions"><button type="submit" className="link" disabled={busy || renaming.title.trim().length < 2}>Save</button><button type="button" className="link" onClick={() => setRenaming(null)}>Cancel</button></span></form>
          ) : <>{r.title}
            <span className="role-table__about">{r.locked ? "Always everything" : r.since === here && here === "project" ? "Only in this project" : r.since === "organisation" && here === "project" ? (r.changed ? "Changed in this project" : "Of the organisation") : r.changed ? (here === "project" ? "Changed in this project" : "Changed") : r.since === "organisation" ? "Your own role" : "Standard"}
              {r.used > 0 && <><br />{r.used} {r.used === 1 ? "person" : "people"}</>}</span>
            {data.may_change && !r.locked && <span className="row-actions">
              {r.since === here && <><button type="button" className="link" disabled={busy} aria-label={`Rename ${r.title}`} onClick={() => setRenaming({ key: r.key, title: r.title })}>Rename</button>
                <button type="button" className="link bad" disabled={busy} aria-label={`Delete ${r.title}`} onClick={() => setDropping(r)}>Delete</button></>}
              {r.since !== here && r.changed && <button type="button" className="link" disabled={busy} aria-label={`Reset ${r.title}`} onClick={() => act(async () => {
                const next = await using.drop(r.key); setDraft(({ [r.key]: _, ...rest }) => rest); await done(next, `${r.title} is ${here === "project" ? "as in the organisation" : "as it was at first"} again.`); })}>Reset</button>}
            </span>}</>}</th>))}</tr></thead>
        <tbody>{data.permissions.map((p, i) => (
          <Fragment key={p.key}>
            {p.group !== data.permissions[i - 1]?.group && <tr className="role-table__group"><th colSpan={data.roles.length + 1} scope="colgroup">{p.group}</th></tr>}
            <tr><td>{p.title}</td>{data.roles.map((r) => (
              <td key={r.key}><input type="checkbox" aria-label={`${r.title}: ${p.title}`} checked={canOf(r).includes(p.key)} disabled={off || r.locked} onChange={() => flip(r, p.key)} /></td>))}</tr>
          </Fragment>))}</tbody>
      </table></div>
      <p className="small muted">A role without a tick reads approved documents in the docs site, and nothing else.</p>
      {data.may_change ? <>
        <div className="row-actions role-save">
          <button type="button" className="primary" disabled={busy || !dirty.length} onClick={save}>{busy ? "Saving…" : "Save changes"}</button>
          {dirty.length > 0 && <button type="button" className="link" disabled={busy} onClick={() => setDraft({})}>Discard</button>}
          <span className="small" role="status">{dirty.length ? `Not saved yet: ${dirty.map((r) => r.title).join(", ")}` : note}</span>
        </div>
        <h3 className="settings__h">Add a role{here === "project" ? " for this project only" : ""}</h3>
        <form className="settings__check" onSubmit={add}>
          <label className="inline-field">Name <input value={fresh.title} maxLength={60} autoComplete="off" placeholder="Client reviewer" onChange={(e) => setFresh({ ...fresh, title: e.target.value })} /></label>
          <label className="inline-field">Start with the rights of <select value={fresh.like} onChange={(e) => setFresh({ ...fresh, like: e.target.value })}>
            {data.roles.filter((r) => !r.locked).map((r) => <option key={r.key} value={r.key}>{r.title}</option>)}</select></label>
          <button type="submit" className="secondary" disabled={busy || fresh.title.trim().length < 2}>Add role</button>
        </form>
      </> : <p className="small muted">Only an administrator of the project or of the organisation can change this.</p>}
      {dropping && (
        <ConfirmDialog title={`Delete the role ${dropping.title}?`} confirm="Delete" onClose={() => setDropping(null)} onConfirm={async () => { const next = await using.drop(dropping.key); setDraft(({ [dropping.key]: _, ...rest }) => rest); await done(next, `Deleted ${dropping.title}.`); }}>
          <p className="small">{dropping.used > 0 ? `${dropping.used === 1 ? "One person still has" : `${dropping.used} people still have`} this role. Give them another one first.` : "Nobody has this role. What people approved with it stays recorded."}</p>
        </ConfirmDialog>
      )}
    </>
  );
}
