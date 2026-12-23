import { useState } from "react";
import { api } from "../api";
import type { Repo } from "../types";
import { BranchPicker } from "./BranchPicker";

export const KINDS: [string, string][] = [
  ["frontend", "Frontend"], ["backend", "Backend"], ["mobile", "Mobile app"], ["data", "Data"],
  ["gateway", "API gateway"], ["shared", "Shared libraries"], ["infra", "Infrastructure"], ["other", "Other"],
];
type Act = (fn: () => Promise<unknown>) => Promise<void>;

/** Source repositories of the project, grouped by kind. Each kind takes any number of links. */
export function RepoCatalog({ repos, busy, runId, workspaceId, act, hint, branches }: {
  repos: Repo[]; busy: boolean; runId: string; workspaceId: string; act: Act; hint?: string;
  /** The branch of each repository can be changed now. */
  branches: boolean;
}) {
  const [opened, setOpened] = useState<string[]>([]);
  const visible = (k: string) => k === "frontend" || k === "backend" || opened.includes(k) || repos.some((r) => r.kind === k);
  const hidden = KINDS.filter(([k]) => !visible(k));
  return (
    <section className="block repo-catalog">
      <h2>Source repositories</h2>
      <p className="muted small">{hint ?? "Add every repository that holds code for these features. They are used for branches, API analysis and diagrams."}</p>
      {repos.some((r) => r.mock) && (
        <p className="notice notice--warn small">GitHub is not connected, so the branches and code of repositories marked "example data" are
          made up. Connect it under <a href="#organisation/connections">Organisation, Connections</a> and run discovery again.</p>
      )}
      <div className="repo-kinds">
        {KINDS.filter(([k]) => visible(k)).map(([k, text]) => (
          <RepoKind key={k} kind={k} title={text} repos={repos.filter((r) => r.kind === k)} busy={busy} runId={runId} workspaceId={workspaceId} act={act} branches={branches} />
        ))}
      </div>
      {hidden.length > 0 && (
        <div className="row-actions">
          <span className="muted">Add another kind:</span>
          {hidden.map(([k, text]) => <button key={k} type="button" className="link" onClick={() => setOpened((o) => [...o, k])}>{text}</button>)}
        </div>
      )}
    </section>
  );
}

function RepoKind({ kind, title, repos, busy, runId, workspaceId, act, branches }: {
  kind: string; title: string; repos: Repo[]; busy: boolean; runId: string; workspaceId: string; act: Act; branches: boolean;
}) {
  const [text, setText] = useState("");
  const [skipped, setSkipped] = useState<{ input: string; reason: string }[]>([]);
  const links = text.split(/[\s,;]+/).filter(Boolean);
  const submit = () => act(async () => {
    const r = await api.addRepositories(workspaceId, kind, links);
    setSkipped(r.skipped);
    setText(r.skipped.map((s) => s.input).join("\n"));
  });
  return (
    <div className="repo-kind">
      <h3>{title} <span className="muted small">{repos.length || ""}</span></h3>
      <ul className="plain-list">
        {repos.map((r) => (
          <li key={r.id}>
            <span><strong>{r.full_name}</strong> {r.mock && <span className="muted small">example data</span>}</span>
            {r.status !== "ok" && r.status !== "unchecked" && <span className="bad small">{r.detail || r.status}</span>}
            <button type="button" className="link" disabled={busy} aria-label={`Remove ${r.full_name}`} onClick={() => act(() => api.removeRepository(workspaceId, r.id))}>Remove</button>
            <RepoBranch r={r} runId={runId} workspaceId={workspaceId} busy={busy} act={act} editable={branches} />
          </li>
        ))}
      </ul>
      <form onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <label className="sr-only" htmlFor={`repo-${kind}`}>{title} repository links</label>
        <textarea id={`repo-${kind}`} rows={2} value={text} spellCheck={false} placeholder={"https://github.com/owner/repository\nOne link per line"}
          onChange={(e) => { setText(e.target.value); setSkipped([]); }} />
        <button type="submit" className="secondary" disabled={busy || !links.length}>
          {links.length > 1 ? `Add ${links.length} repositories` : "Add repository"}</button>
      </form>
      {skipped.map((s) => <p key={s.input} className="field__error">{s.input}: {s.reason}</p>)}
    </div>
  );
}

/** The branch used for every feature, unless a feature has its own. */
function RepoBranch({ r, runId, workspaceId, busy, act, editable }: {
  r: Repo; runId: string; workspaceId: string; busy: boolean; act: Act; editable: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const set = async (branch: string | null) => {
    const done = await api.setRepoBranch(runId, r.id, branch);
    setEditing(false);
    setNote([done.applied ? `Applied to ${done.applied} feature${done.applied === 1 ? "" : "s"}.` : "",
      done.kept ? `${done.kept} keep${done.kept === 1 ? "s" : ""} the branch chosen for it below.` : ""].filter(Boolean).join(" ")
      || "Used when discovery runs.");
    await act(async () => undefined);   // reload
  };
  if (editing) return <BranchPicker repo={r} workspaceId={workspaceId} initial={r.branch ?? ""} onPick={set} onCancel={() => setEditing(false)} />;
  return (
    <p className="repo-branch small">
      Branch: {r.branch ? <code>{r.branch}</code> : "latest relevant one per feature"}
      {editable && <> <button type="button" className="link" disabled={busy} aria-label={`Set the branch of ${r.full_name}`} onClick={() => { setNote(null); setEditing(true); }}>{r.branch ? "Change" : "Set branch"}</button></>}
      {editable && r.branch && <> <button type="button" className="link" disabled={busy} aria-label={`Choose the branch of ${r.full_name} automatically`} onClick={() => act(() => set(null))}>Choose automatically</button></>}
      {note && <span className="muted" role="status"> {note}</span>}
    </p>
  );
}
