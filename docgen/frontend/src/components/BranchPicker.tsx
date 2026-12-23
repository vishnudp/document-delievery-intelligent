import { useEffect, useId, useState } from "react";
import { api } from "../api";
import type { Repo } from "../types";

/** The date of a branch's latest commit, next to its name in the list. */
export const branchLabel = (name: string, dates: Record<string, string | null>) => (dates[name] ? `${name}, ${dates[name]!.slice(0, 10)}` : name);

/** Pick any branch of a repository: type to filter the list, or type the full name. */
export function BranchPicker({ repo, workspaceId, initial, onPick, onCancel }: {
  repo: Repo; workspaceId: string; initial: string; onPick: (branch: string) => Promise<unknown>; onCancel: () => void;
}) {
  const id = useId();
  const [names, setNames] = useState<string[] | null>(null);
  const [dates, setDates] = useState<Record<string, string | null>>({});
  const [value, setValue] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    api.repoBranches(workspaceId, repo.id)
      .then((r) => { if (live) { setNames(r.branches); setDates(r.dates); if (r.error) setError(`The branch list could not be read: ${r.error}`); } })
      .catch((e) => { if (live) { setNames([]); setError((e as Error).message); } });
    return () => { live = false; };
  }, [workspaceId, repo.id]);

  async function pick() {
    setBusy(true);
    setError(null);
    try { await onPick(value.trim()); } catch (e) { setError((e as Error).message); setBusy(false); }
  }
  const newest = names?.find((n) => dates[n]);
  return (
    <form className="branch-picker" onSubmit={(e) => { e.preventDefault(); pick(); }}>
      <label className="sr-only" htmlFor={id}>Branch of {repo.full_name}</label>
      <input id={id} list={`${id}-l`} autoFocus spellCheck={false} autoComplete="off" value={value} maxLength={200}
        placeholder={names ? "Type or pick a branch" : "Loading branches…"}
        onFocus={(e) => e.target.select()} onChange={(e) => setValue(e.target.value)} />
      <datalist id={`${id}-l`}>{names?.map((n) => <option key={n} value={n} label={branchLabel(n, dates)} />)}</datalist>
      <button type="submit" className="secondary" disabled={busy || !value.trim()}>{busy ? "Checking…" : "Use branch"}</button>
      <button type="button" className="link" disabled={busy} onClick={onCancel}>Cancel</button>
      {newest && newest !== value.trim() && <p className="small muted">Newest: <button type="button" className="link" disabled={busy} onClick={() => setValue(newest)}>{newest}</button>, {dates[newest]!.slice(0, 10)}</p>}
      {error && <p className="field__error" role="alert">{error}</p>}
    </form>
  );
}
