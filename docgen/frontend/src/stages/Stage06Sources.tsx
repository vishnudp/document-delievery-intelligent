import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { BranchPicker } from "../components/BranchPicker";
import { ExpandAll } from "../components/ExpandAll";
import { OcrNote } from "../components/OcrNote";
import { ReadFrom, ReadFromAll, toolsOf } from "../components/ReadFrom";
import { KINDS, RepoCatalog } from "../components/RepoCatalog";
import { StageShell, type StepProps } from "../components/StageShell";
import { MeetingSourcesPanel } from "./MeetingSourcesPanel";
import type { Expectation, FeatureRepo, FeatureSources, Postman, Repo, SourceRow } from "../types";

const CATEGORY_TEXT: Record<string, string> = {
  jira_issue: "Jira", confluence_page: "Confluence", attachment: "Attachment", postman: "Swagger or Postman", link: "Other sites",
};
const CATEGORY_ORDER = ["confluence_page", "attachment", "link", "jira_issue"];

const DOC_TYPES: [string, string][] = [
  ["prd", "PRD"], ["brd", "BRD"], ["frs", "FRS"], ["srs", "SRS"], ["hld", "HLD"], ["lld", "LLD"], ["sdd", "SDD"],
  ["api_spec", "API spec"], ["design", "Design"], ["test", "Test"], ["other", "Other"],
];

const needsAttention = (f: FeatureSources) => f.expectations.some((e) => e.status !== "met" && !e.can_continue);

export function Stage06Sources(props: StepProps) {
  const tools = toolsOf(props.integrations);
  const [note, setNote] = useState<string | null>(null);
  const { runId, workspaceId, stage } = props;
  const [data, setData] = useState<{ features: FeatureSources[]; shared_postman: Postman[] } | null>(null);
  const [repos, setRepos] = useState<Repo[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  // open at first when something is missing; after that only the user opens or closes a feature
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const editable = stage?.status === "awaiting_review";

  const reload = useCallback(async () => {
    try {
      const [s, r] = await Promise.all([api.sources(runId), api.repositories(workspaceId)]);
      setData(s);
      setOpen((o) => ({ ...Object.fromEntries(s.features.map((f) => [f.feature.id, needsAttention(f)])), ...o }));
      setRepos(r);
      setVersion((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [runId, workspaceId]);
  useEffect(() => { if (stage?.status !== "running") reload(); }, [reload, stage?.status, stage?.attempt]);

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try { await fn(); await reload(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };

  const readFrom = (ids: string[] | null, filesOnly: boolean) => act(async () => {
    const r = await api.setFilesOnly(runId, ids, filesOnly);
    setNote(filesOnly ? null : `${r.discover_again ? `Press "Discover sources again" below, so that ${tools} can be read.` : ""}${r.undecided.length ? ` No certain match in Jira for ${r.undecided.join(", ")}: choose the issues in step 3.` : ""}`.trim() || null);
  });

  /** A requirement run reads Jira, Confluence, files and meetings: no repositories, Swagger or Postman (the backend skips them too). */
  const req = props.runKind === "requirements";
  return (
    <StageShell {...props} changeKey={version} confirmLabel="Confirm sources" nextTitle="Gate A" hasOutput
      runExtras={stage?.output || req ? undefined : <RepoCatalog repos={repos} busy={busy} runId={runId} workspaceId={workspaceId} act={act} branches />}>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {stage?.output && (
        <>
          {!req && <RepoCatalog repos={repos} busy={busy} runId={runId} workspaceId={workspaceId} act={act}
            branches={stage.status !== "completed" && stage.status !== "running"}
            hint={editable ? "After adding or removing repositories, run discovery again to map them." : undefined} />}
          {data && (
            <>
              <MeetingSourcesPanel key={`${runId}-${stage?.attempt ?? 0}`} workspaceId={workspaceId} runId={runId} requirements={req} onChanged={reload} />
              {!req && <section className="block">
                <h2>Swagger and Postman for every feature</h2>
                <p className="muted small">Used for the API documentation and compared with the code. A Swagger link that every run should read is set once in the project settings, under Sources and code.</p>
                <PostmanList items={data.shared_postman} runId={runId} featureId={null} editable={editable} busy={busy} act={act} />
              </section>}
              <div className="list-head">
                <h2>Features <span className="muted small">{data.features.length}</span></h2>
                <ExpandAll ids={data.features.map((f) => f.feature.id)} isOpen={(id) => !!open[id]}
                  setAll={(v) => setOpen(Object.fromEntries(data.features.map((f) => [f.feature.id, v])))} />
              </div>
              {editable && <ReadFromAll total={data.features.length} files={data.features.filter((f) => f.feature.files_only).length} tools={tools} busy={busy} onAll={(v) => readFrom(null, v)} />}
              {note && <p className="notice small" role="status">{note}</p>}
              {data.features.map((f) => (
                <FeatureBlock key={f.feature.id} f={f} open={!!open[f.feature.id]} setOpen={(v) => setOpen((o) => ({ ...o, [f.feature.id]: v }))}
                  workspaceId={workspaceId} runId={runId} editable={editable} busy={busy} act={act} tools={tools} readFrom={(v) => readFrom([f.feature.id], v)} req={req} />
              ))}
            </>
          )}
        </>
      )}
    </StageShell>
  );
}

type Act = (fn: () => Promise<unknown>) => Promise<void>;

function FeatureBlock({ f, open, setOpen, workspaceId, runId, editable, busy, act, tools, readFrom, req = false }: {
  tools: string; readFrom: (filesOnly: boolean) => void; req?: boolean;
  f: FeatureSources; open: boolean; setOpen: (v: boolean) => void; workspaceId: string; runId: string; editable: boolean; busy: boolean; act: Act;
}) {
  const groups = Object.entries(f.sources.reduce<Record<string, SourceRow[]>>((acc, s) => {
    (acc[s.category] ??= []).push(s);
    return acc;
  }, {})).sort(([a], [b]) => CATEGORY_ORDER.indexOf(a) - CATEGORY_ORDER.indexOf(b));
  return (
    <details className="feature-block" open={open} onToggle={(e) => { if (e.target === e.currentTarget && e.currentTarget.open !== open) setOpen(e.currentTarget.open); }}>
      <summary>
        <span className="card__title">{f.feature.label}</span>
        <span className="muted small"> {f.sources.filter((s) => s.included).length} sources included{f.feature.files_only ? ", uploaded files only" : ""}
          {req ? "" : <>,{" "}{f.repositories.filter((r) => r.included).length} repositories</>}{needsAttention(f)
            ? <span className="bad">, needs attention</span> : ""}</span>
      </summary>

      <h3>What this feature needs</h3>
      <ul className="expect">
        {f.expectations.map((e) => <ExpectationRow key={e.key} e={e} runId={runId} fid={f.feature.id} editable={editable} busy={busy} act={act} />)}
      </ul>

      {editable && <ReadFrom label={f.feature.label} filesOnly={f.feature.files_only} tools={tools} busy={busy} onChange={readFrom} />}
      {editable && <AddDocuments runId={runId} fid={f.feature.id} busy={busy} act={act} filesOnly={f.feature.files_only} />}

      <h3>Sources</h3>
      {groups.map(([cat, rows]) => (
        <div key={cat} className="table-wrap src-table">
          <table>
            <thead><tr><th className="col-check">Use</th><th>{CATEGORY_TEXT[cat] ?? cat}</th><th>Type</th><th>Found because</th><th>Version</th></tr></thead>
            <tbody>
              {rows.map((s) => (
                <tr key={s.id} className={s.included ? "" : "is-excluded"}>
                  <td className="col-check"><input type="checkbox" checked={s.included} disabled={!editable || busy || s.status !== "available"}
                    aria-label={`Use ${s.title}`} onChange={() => act(() => api.toggleSources(runId, [s.id], !s.included))} /></td>
                  <td>{/^https?:/.test(s.ref) ? <a href={s.ref} target="_blank" rel="noreferrer">{s.title}</a> : s.title}
                    {s.status !== "available" && <span className="bad small"> {s.status === "not_readable" ? "cannot be read here: download it and upload the file" : s.status.replace("_", " ")}</span>}
                    {s.mock && <span className="muted small"> mock</span>}</td>
                  <td>{editable && s.category !== "jira_issue" ? (
                    <select className="src-type" value={s.doc_type} disabled={busy} aria-label={`Type of ${s.title}`}
                      onChange={(e) => act(() => api.setSourceType(runId, s.id, e.target.value))}>
                      {DOC_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                    </select>
                  ) : s.doc_type.toUpperCase()}</td>
                  <td><span className={`tag ${s.verification === "verified" ? "tag--live" : "tag--mock"}`}>{s.verification === "verified" ? "Verified" : "Suggested"}</span> <span className="small">{s.relation}</span></td>
                  <td className="small">{s.version ?? "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
      {f.repositories.length > 0 && (
        <>
          <h3>Repositories and branches</h3>
          <p className="small muted">Optional: untick what this feature does not need. The steps after this one read the ticked repositories only. When a document is written later, you can narrow the choice further.</p>
          {KINDS.map(([k, name]) => ({ k, name, rows: f.repositories.filter((r) => r.repo.kind === k) })).filter((g) => g.rows.length > 0).map(({ k, name, rows }) => {
            const all = rows.every((r) => r.included);
            return (
              <div key={k} className="repo-part">
                <div className="repo-part__head"><h4>{name}</h4>
                  {editable && rows.length > 1 && <button type="button" className="link" disabled={busy} aria-label={`${all ? "Untick" : "Tick"} all ${name} repositories`}
                    onClick={() => act(async () => { for (const r of rows.filter((x) => x.included === all)) await api.chooseBranch(runId, r.id, { included: !all }); })}>{all ? "Untick all" : "Tick all"}</button>}</div>
                <ul className="repos">{rows.map((r) => <RepoRow key={r.id} r={r} workspaceId={workspaceId} runId={runId} editable={editable} busy={busy} act={act} />)}</ul>
              </div>
            );
          })}
        </>
      )}

      {!req && <>
        <h3>Swagger and Postman for this feature</h3>
        <PostmanList items={f.postman} runId={runId} featureId={f.feature.id} editable={editable} busy={busy} act={act} />
      </>}
    </details>
  );
}

/** Add any number of documents to a feature, by link or as files. */
function AddDocuments({ runId, fid, busy, act, filesOnly }: { runId: string; fid: string; busy: boolean; act: Act; filesOnly?: boolean }) {
  const [text, setText] = useState("");
  const [type, setType] = useState("");
  const [problems, setProblems] = useState<string[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const links = text.split(/[\s,;]+/).filter(Boolean);
  const done = (n: number) => setNote(n ? `${n} document${n === 1 ? "" : "s"} added.` : null);

  const addLinks = () => act(async () => {
    setNote(null);
    const r = await api.addSources(runId, fid, links, type);
    setProblems(r.skipped.map((s) => `${s.input}: ${s.reason}`));
    setText(r.skipped.map((s) => s.input).join("\n"));
    done(r.added.length);
  });
  const upload = (files: File[]) => act(async () => {
    setNote(null);
    const failed: string[] = [];
    for (const f of files) {
      try { await api.uploadSource(runId, fid, f, type); } catch (e) { failed.push((e as Error).message); }
    }
    setProblems(failed);
    done(files.length - failed.length);
  });

  return (
    <form className="add-docs" onSubmit={(e) => { e.preventDefault(); addLinks(); }}>
      <h3>Add documents</h3>
      <label className="sr-only" htmlFor={`src-${fid}`}>Document links, one per line</label>
      <textarea id={`src-${fid}`} rows={3} spellCheck={false} value={text}
        placeholder={filesOnly ? "This feature reads uploaded files: use Upload files below.\nOr paste links to documents, one per line" : "Confluence page links, or Jira keys or links\nOne per line"}
        onChange={(e) => { setText(e.target.value); setProblems([]); setNote(null); }} />
      <div className="add-docs__row">
        <label className="inline-field">Type
          <select value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">Detect from the title</option>
            {DOC_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <button type="submit" className="secondary" disabled={busy || !links.length}>{links.length > 1 ? `Add ${links.length} links` : "Add link"}</button>
        <label className="file-btn">
          <input type="file" multiple disabled={busy} accept=".pdf,.docx,.txt,.md,.html,.htm,.png,.jpg,.jpeg"
            onChange={(e) => { const fs = [...(e.target.files ?? [])]; e.target.value = ""; if (fs.length) upload(fs); }} />
          Upload files (PDF, Word, text, images)
        </label>
      </div>
      <OcrNote runId={runId} />
      <div aria-live="polite">
        {note && <p className="small">{note}</p>}
        {problems.map((p) => <p key={p} className="field__error">{p}</p>)}
      </div>
    </form>
  );
}

function ExpectationRow({ e, runId, fid, editable, busy, act }: { e: Expectation; runId: string; fid: string; editable: boolean; busy: boolean; act: Act }) {
  const [reason, setReason] = useState("");
  const glyph = e.status === "met" ? "✓" : e.status === "acknowledged" ? "–" : e.mandatory ? "!" : "·";
  return (
    <li className={`expect__row expect__row--${e.status} ${e.mandatory ? "is-mandatory" : ""}`}>
      <span className="expect__g" aria-hidden="true">{glyph}</span>
      <div>
        <p><strong>{e.label}</strong>{e.mandatory ? "" : <span className="muted"> (optional)</span>}: {e.detail}</p>
        {e.status === "acknowledged" && <p className="small muted">Continuing without it: {e.ack_reason}</p>}
        {e.status === "missing" && e.action && <p className="small">{e.action}</p>}
        {editable && e.status === "missing" && e.mandatory && e.ackable && (
          <form className="decide__row" onSubmit={(ev) => { ev.preventDefault(); act(() => api.acknowledge(runId, fid, e.key, reason.trim())); }}>
            <label className="sr-only" htmlFor={`ack-${fid}-${e.key}`}>Reason</label>
            <input id={`ack-${fid}-${e.key}`} placeholder="Why it is fine to continue without it" value={reason} onChange={(ev) => setReason(ev.target.value)} />
            <button type="submit" className="link" disabled={busy || reason.trim().length < 5}>Continue without it</button>
          </form>
        )}
      </div>
    </li>
  );
}

/** Not a valid branch name, so it cannot clash with one. */
const OTHER = "~other";

function RepoRow({ r, workspaceId, runId, editable, busy, act }: {
  r: FeatureRepo; workspaceId: string; runId: string; editable: boolean; busy: boolean; act: Act;
}) {
  const [other, setOther] = useState(false);
  const listed = r.candidates.some((b) => b.name === r.selected_branch);
  const newest = r.candidates.reduce((a, b) => ((b.date ?? "") > a ? b.date! : a), "");
  return (
    <li className={`repo ${r.needs_choice && r.included ? "repo--choose" : ""} ${r.included ? "" : "is-excluded"}`}>
      <div className="repo__head">
        <label className="check">
          <input type="checkbox" checked={r.included} disabled={!editable || busy}
            onChange={() => act(() => api.chooseBranch(runId, r.id, { included: !r.included }))} />
          <span><strong>{r.repo.full_name}</strong> </span>
        </label>
        {r.included && (
          <label className="repo__branch">
            <span className="sr-only">Branch</span>
            <select value={r.selected_branch ?? ""} disabled={!editable || busy}
              onChange={(e) => (e.target.value === OTHER ? setOther(true) : act(() => api.chooseBranch(runId, r.id, { branch: e.target.value })))}>
              {!r.selected_branch && <option value="">Choose a branch</option>}
              {r.selected_branch && !listed && <option value={r.selected_branch}>{r.selected_branch}{r.commit_date ? `, ${r.commit_date.slice(0, 10)}` : ""}</option>}
              {r.candidates.map((b) => (
                <option key={b.name} value={b.name}>{b.name}{b.date ? `, ${b.date.slice(0, 10)}` : ""}{b.date && b.date === newest ? ", newest of these" : ""}{b.category === "feature" ? ", mentions this feature" : ""}</option>
              ))}
              <option value={OTHER}>Type or pick another branch…</option>
            </select>
          </label>
        )}
      </div>
      {r.included && other && editable && (
        <BranchPicker repo={r.repo} workspaceId={workspaceId} initial={r.selected_branch ?? ""} onCancel={() => setOther(false)}
          onPick={async (branch) => { await api.chooseBranch(runId, r.id, { branch }); setOther(false); await act(async () => undefined); }} />
      )}
      {r.included && (
        <p className="small">
          {r.needs_choice ? <strong className="warn-text">Choose: </strong> : null}{r.rationale}
          {r.selected_sha && <> Commit <code>{r.selected_sha.slice(0, 10)}</code>{r.selection_method === "manual" ? ", chosen by hand" : ""}.</>}
        </p>
      )}
      <p className="muted small">{r.mapping_reason}</p>
    </li>
  );
}

function PostmanList({ items, runId, featureId, editable, busy, act }: {
  items: Postman[]; runId: string; featureId: string | null; editable: boolean; busy: boolean; act: Act;
}) {
  const [url, setUrl] = useState("");
  const [fileError, setFileError] = useState<string | null>(null);
  async function upload(file: File | undefined) {
    if (!file) return;
    setFileError(null);
    if (file.size > 8 * 1024 * 1024) return setFileError(`${file.name} is larger than 8 MB.`);
    const text = await file.text();
    await act(() => api.addPostman(runId, { feature_id: featureId, text }));
  }
  return (
    <div className="postman">
      {items.length === 0 && <p className="muted small">None added.</p>}
      <ul className="plain-list">
        {items.map((p) => (
          <li key={p.id}>
            <label className="check">
              <input type="checkbox" checked={p.included} disabled={!editable || busy} onChange={() => act(() => api.togglePostman(runId, p.id, !p.included))} />
              <span><span className="tag">{p.format === "swagger" ? "Swagger" : "Postman"}</span> <strong>{p.name}</strong> <span className="muted small">{p.request_count} {p.format === "swagger" ? "operations" : "requests"}{p.folders.length ? ` in ${p.folders.slice(0, 6).join(", ")}${p.folders.length > 6 ? ` and ${p.folders.length - 6} more` : ""}` : ""}{p.origin === "project" ? ", from the project settings" : ""}
                {p.redactions ? `, ${p.redactions} secret value(s) removed` : ""}{p.mock ? ", mock" : ""}</span></span>
            </label>
          </li>
        ))}
      </ul>
      {editable && (
        <div className="decide__row">
          <label className="sr-only" htmlFor={`pm-${featureId ?? "all"}`}>Swagger or Postman link</label>
          <input id={`pm-${featureId ?? "all"}`} placeholder="Swagger or Postman link" value={url} onChange={(e) => setUrl(e.target.value)} />
          <button type="button" className="secondary" disabled={busy || !url.trim()}
            onClick={() => act(() => api.addPostman(runId, { feature_id: featureId, url: url.trim() })).then(() => setUrl(""))}>{busy ? "Working…" : "Add link"}</button>
          <label className="file-btn">
            <input type="file" accept=".json,.yaml,.yml,application/json" onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
            Upload Swagger or Postman file
          </label>
        </div>
      )}
      {fileError && <p className="field__error">{fileError}</p>}
    </div>
  );
}
