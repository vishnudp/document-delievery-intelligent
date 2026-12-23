import { useId, useState } from "react";
import { api } from "../api";
import type { Repo } from "../types";
import { branchLabel } from "./BranchPicker";
import { KINDS } from "./RepoCatalog";
import { useLoad } from "./useLoad";

const kindTitle = (k: string) => KINDS.find(([x]) => x === k)?.[1] ?? k;

/** One repository with a tick and the branch to read. `first`: branches that fit best, at the top of the list. */
export function RepoRow({ r, ws, on, branch, onToggle, onBranch, first = [], note, disabled }: {
  r: Repo; ws: string; on: boolean; branch: string; onToggle: (v: boolean) => void; onBranch: (b: string) => void;
  first?: string[]; note?: string; disabled?: boolean;
}) {
  const id = useId();
  const [wanted, setWanted] = useState(false);   // branch names are read when the field is first used
  const { data, error } = useLoad(() => api.repoBranches(ws, r.id), [ws, r.id], wanted);
  const newest = data?.branches.find((b) => data.dates[b]);
  const unknown = data && !data.error && branch.trim() && !data.branches.includes(branch.trim());
  return (
    <li className={on ? "" : "is-off"}>
      <label className="check"><input type="checkbox" checked={on} disabled={disabled} onChange={(e) => onToggle(e.target.checked)} />
        <span><strong>{r.full_name}</strong> <span className="muted small">{kindTitle(r.kind)}{r.mock ? ", example data" : ""}</span></span></label>
      {on && (
        <span className="quick__branch">
          <label htmlFor={id}>Branch</label>
          <input id={id} type="text" list={`${id}-l`} spellCheck={false} autoComplete="off" maxLength={200} value={branch} disabled={disabled} placeholder="Type or pick a branch"
            onFocus={(e) => { setWanted(true); e.target.select(); }} onChange={(e) => onBranch(e.target.value)} />
          <datalist id={`${id}-l`}>{[...new Set([...first, ...(data?.branches ?? [])])].map((b) => <option key={b} value={b} label={branchLabel(b, data?.dates ?? {})} />)}</datalist>
        </span>
      )}
      {on && newest && newest !== branch.trim() && <span className="small muted">Newest branch: <button type="button" className="link" disabled={disabled} onClick={() => onBranch(newest)}>{newest}</button>, {data!.dates[newest]!.slice(0, 10)}</span>}
      {on && note && <span className="small muted">{note}</span>}
      {r.status !== "ok" && <span className="bad small">{r.detail || "Could not be read"}</span>}
      {on && unknown && <span className="warn-text small">Not in the branch list. It is checked when you start.</span>}
      {on && (error || data?.error) && <span className="small muted">The branch list could not be read. You can still type the name.</span>}
    </li>
  );
}

/** Adds repositories to the project. */
export function AddRepo({ ws, open, onAdded }: { ws: string; open: boolean; onAdded: (added: Repo[]) => Promise<void> }) {
  const [show, setShow] = useState(open);
  const [kind, setKind] = useState("frontend");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);
  const links = text.split(/[\s,;]+/).filter(Boolean);
  async function add() {
    setBusy(true);
    setProblems([]);
    try {
      const r = await api.addRepositories(ws, kind, links);
      setProblems(r.skipped.map((s) => `${s.input}: ${s.reason}`));
      setText(r.skipped.map((s) => s.input).join("\n"));
      await onAdded(r.added);
    } catch (e) {
      setProblems([(e as Error).message]);
    } finally {
      setBusy(false);
    }
  }
  if (!show) return <button type="button" className="link" onClick={() => setShow(true)}>Add a repository</button>;
  return (
    <div className="quick__add">
      <label className="inline-field">Part of the system
        <select value={kind} onChange={(e) => setKind(e.target.value)}>{KINDS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
      <label className="inline-field quick__links">GitHub links, one per line
        <textarea rows={2} spellCheck={false} placeholder="https://github.com/owner/repository" value={text} onChange={(e) => setText(e.target.value)} /></label>
      <button type="button" className="secondary" disabled={busy || !links.length} onClick={add}>{busy ? "Adding…" : links.length > 1 ? `Add ${links.length} repositories` : "Add repository"}</button>
      <p className="muted small">They are added to the project, so they can be used again later.</p>
      {problems.map((p) => <p key={p} className="field__error" role="alert">{p}</p>)}
    </div>
  );
}
