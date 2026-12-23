import { useEffect, useId, useMemo, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { DocumentEditor } from "./components/DocumentEditor";
import { saveAsHtml } from "./components/DocumentPreview";
import { MarkdownView } from "./components/MarkdownView";
import { KINDS } from "./components/RepoCatalog";
import { AddRepo, RepoRow } from "./components/RepoChoice";
import { useLoad } from "./components/useLoad";
import type { DocType, LibraryDoc, QuickRequest, QuickRun, Repo, Workspace } from "./types";

/** What each document is for, in the order people without a Jira issue usually want them. */
const MAIN: [string, string, string][] = [
  ["E", "System diagram", "All repositories, databases and queues in one picture, and how they connect. Listed as Context diagrams."],
  ["F", "Architecture description", "The same system in words: parts, data flow and integrations. Listed as HLD."],
  ["D", "API list", "Every endpoint found in the code, with an OpenAPI file."],
  ["A", "Overview", "One page for someone new to the topic."],
];
const NEEDS_TEXT = ["C", "I"];

interface Props {
  workspaces: Workspace[]; workspaceId: string | null;
  /** Topic to start with, or the run to show. */
  name: string; runId: string | null;
  onOpen: (runId: string | null, name?: string) => void;
  onReview: (wsId: string, runId: string) => Promise<void>;
  onClose: () => void;
}

/** Documents without a Jira issue: one form, then the finished drafts. */
export function QuickCreate(props: Props) {
  const [ws, setWs] = useState(props.workspaceId ?? props.workspaces[0]?.id ?? "");
  useEffect(() => { if (!ws && props.workspaces[0]) setWs(props.workspaceId ?? props.workspaces[0].id); }, [props.workspaces]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <main className="main quick">
      <button type="button" className="link" onClick={props.onClose}>Back to features and documents</button>
      {props.runId ? <Result key={props.runId} {...props} runId={props.runId} />
        : !props.workspaces.length ? <><h1>Create documents without Jira</h1><p className="lede">Create a project first, on the Projects page.</p></>
        : ws && <Form key={ws} {...props} ws={ws} setWs={setWs} />}
    </main>
  );
}

/* ================================================================ form */

function Form({ ws, setWs, workspaces, name: startName, onOpen }: Props & { ws: string; setWs: (id: string) => void }) {
  const repos = useLoad(() => api.repositories(ws), [ws]);
  const masters = useLoad(() => api.masterFeatures(ws), [ws]);
  const topics = (masters.data?.features ?? []).filter((f) => f.category === "other").map((f) => f.name);
  const earlier = useLoad(() => api.quickRuns(ws), [ws]);
  const [name, setName] = useState(startName);
  const [docs, setDocs] = useState<string[]>(["E"]);
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const [branch, setBranch] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState("");
  const [links, setLinks] = useState("");
  const [example, setExample] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);
  const errorRef = useRef<HTMLDivElement>(null);
  const id = useId();

  const list = KINDS.flatMap(([k]) => (repos.data ?? []).filter((r) => r.kind === k));
  const items = earlier.data?.items ?? [];
  const same = items.find((q) => q.request.name.toLowerCase() === name.trim().toLowerCase());
  const lastBranch = (r: Repo) => items.flatMap((q) => q.request.repositories).find((x) => x.id === r.id)?.branch;
  const isOn = (r: Repo) => picked[r.id] ?? r.status === "ok";
  const branchOf = (r: Repo) => branch[r.id] ?? lastBranch(r) ?? r.branch ?? r.default_branch ?? "";
  const chosen = list.filter(isOn);
  const linkList = links.split(/\s+/).filter(Boolean);
  const hasText = !!notes.trim() || linkList.length > 0;
  const exampleRepos = earlier.data?.example_needs_consent ? chosen.filter((r) => r.mock) : [];

  function reuse(q: QuickRun) {
    const ids = q.request.repositories.map((r) => r.id);
    setDocs(q.request.documents);
    setPicked(Object.fromEntries(list.map((r) => [r.id, ids.includes(r.id)])));
    setBranch(Object.fromEntries(q.request.repositories.map((r) => [r.id, r.branch])));
    setNotes(q.request.notes);
    setLinks(q.request.links.join("\n"));
  }
  // opened for a topic that was created before: start from the same choices
  const [filled, setFilled] = useState(!startName);
  useEffect(() => {
    if (filled || !repos.data || !earlier.data) return;
    setFilled(true);
    if (same) reuse(same);
  }, [repos.data, earlier.data]); // eslint-disable-line react-hooks/exhaustive-deps

  const todo = [
    name.trim().length < 2 && "name the topic",
    !chosen.length && !hasText && "choose a repository or write notes",
    chosen.some((r) => !branchOf(r).trim()) && "set the branch of every ticked repository",
    !docs.length && "choose a document",
    exampleRepos.length > 0 && !example && "confirm the use of example code",
  ].filter(Boolean) as string[];

  async function submit() {
    setBusy(true);
    setProblems([]);
    try {
      const r = await api.createWithoutJira({
        workspace_id: ws, name: name.trim(), documents: docs, notes, links: linkList, allow_example: example,
        repositories: chosen.map((r) => ({ id: r.id, branch: branchOf(r).trim() })),
      });
      onOpen(r.run_id);
    } catch (e) {
      setProblems(e instanceof ApiError && e.problems.length ? e.problems : [(e as Error).message]);
      setBusy(false);
      window.setTimeout(() => errorRef.current?.focus(), 0);
    }
  }

  return (
    <form onSubmit={(e) => { e.preventDefault(); if (!todo.length) void submit(); }}>
      <header className="hero hero--library panel__head">
        <h1>Create documents without Jira</h1>
        <p className="lede">Name the topic, choose the code and branches, and get finished drafts. There are no other steps until you review them.</p>
      </header>
      {(repos.error || earlier.error) && <div className="notice notice--error" role="alert">{repos.error ?? earlier.error}</div>}

      <section className="block">
        <h2>What is it about?</h2>
        <div className="quick__row">
          <div className="field">
            <label htmlFor={`${id}-name`}>Topic</label>
            <input id={`${id}-name`} type="text" list={`${id}-topics`} autoFocus={!startName} maxLength={200} autoComplete="off" value={name}
              placeholder="System Diagram" onChange={(e) => setName(e.target.value)} />
            <datalist id={`${id}-topics`}>{[...new Set(["System Diagram", ...topics])].map((t) => <option key={t} value={t} />)}</datalist>
          </div>
          {workspaces.length > 1 && (
            <div className="field">
              <label htmlFor={`${id}-ws`}>Project</label>
              <select id={`${id}-ws`} value={ws} onChange={(e) => setWs(e.target.value)}>{workspaces.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select>
            </div>
          )}
        </div>
        {same && <p className="small muted">Last created on {new Date(same.created_at).toLocaleDateString()}. The new documents get the next version number.{" "}
          <button type="button" className="link" onClick={() => reuse(same)}>Use the same choices</button></p>}
      </section>

      <section className="block">
        <h2>Code and branches</h2>
        <p className="muted small">Tick the repositories that belong to the topic. Each one is read at the newest commit of its branch.</p>
        {repos.data && list.length > 0 && (
          <ul className="quick__repos">
            {list.map((r) => (
              <RepoRow key={r.id} r={r} ws={ws} on={isOn(r)} branch={branchOf(r)} onToggle={(v) => setPicked((p) => ({ ...p, [r.id]: v }))}
                onBranch={(b) => setBranch((p) => ({ ...p, [r.id]: b }))} />
            ))}
          </ul>
        )}
        {repos.data && <AddRepo ws={ws} open={list.length === 0} onAdded={async (added) => {
          await repos.reload();
          setPicked((p) => ({ ...p, ...Object.fromEntries(added.map((r) => [r.id, r.status === "ok"])) }));
        }} />}
        {exampleRepos.length > 0 && (
          <div className="notice notice--warn small">
            <p>GitHub is not connected, so the code and branches of {exampleRepos.map((r) => r.full_name).join(", ")} are made up. For your real
              system, an administrator connects it under <a href="#organisation/connections">Organisation, Connections</a>. Documents from notes and links alone work without it.</p>
            <label className="check"><input type="checkbox" checked={example} onChange={(e) => setExample(e.target.checked)} />
              <span>Try it with made-up example code. The documents will say so.</span></label>
          </div>
        )}
      </section>

      <section className="block">
        <h2>Notes and links <span className="muted small">optional</span></h2>
        <p className="muted small">Write what the code cannot show, such as a gateway in between or an external system. Connections you describe are added to the
          diagram as dotted lines.</p>
        <div className="field">
          <label htmlFor={`${id}-notes`}>Notes</label>
          <textarea id={`${id}-notes`} rows={5} maxLength={60000} value={notes} onChange={(e) => setNotes(e.target.value)}
            placeholder={"The portal sends API requests to Kong.\nKong forwards them to the user service."} />
        </div>
        <div className="field">
          <label htmlFor={`${id}-links`}>Confluence or Jira links, one per line</label>
          <textarea id={`${id}-links`} rows={2} spellCheck={false} value={links} onChange={(e) => setLinks(e.target.value)} />
        </div>
      </section>

      <section className="block">
        <h2>Documents to create</h2>
        <DocChoice types={earlier.data?.document_types ?? []} docs={docs} setDocs={setDocs} hasText={hasText} />
      </section>

      {problems.length > 0 && (
        <div className="notice notice--error" role="alert" tabIndex={-1} ref={errorRef}>
          {problems.length === 1 ? <p>{problems[0]}</p> : <ul>{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
        </div>
      )}
      <div className="actions quick__actions">
        <button type="submit" className="primary" disabled={busy || todo.length > 0}>{busy ? "Checking…" : docs.length > 1 ? `Create ${docs.length} documents` : "Create document"}</button>
        {todo.length > 0 && <span className="small muted">Still to do: {todo.join(", ")}.</span>}
      </div>
    </form>
  );
}

function DocChoice({ types, docs, setDocs, hasText }: { types: DocType[]; docs: string[]; setDocs: (d: string[]) => void; hasText: boolean }) {
  const more = types.filter((t) => !MAIN.some(([c]) => c === t.code));
  const toggle = (c: string, on: boolean) => setDocs(on ? [...docs, c] : docs.filter((x) => x !== c));
  return (
    <>
      <ul className="quick__docs">
        {MAIN.map(([c, title, why]) => (
          <li key={c}><label className="check"><input type="checkbox" checked={docs.includes(c)} onChange={(e) => toggle(c, e.target.checked)} />
            <span><strong>{title}</strong><span className="muted small">{why}</span></span></label></li>
        ))}
      </ul>
      {more.length > 0 && (
        <details className="quick__more" open={more.some((t) => docs.includes(t.code)) || undefined}>
          <summary>More document types</summary>
          <ul className="quick__docs">
            {more.map((t) => {
              const blocked = NEEDS_TEXT.includes(t.code) && !hasText && !docs.includes(t.code);
              return (
                <li key={t.code}><label className="check"><input type="checkbox" disabled={blocked} checked={docs.includes(t.code)} onChange={(e) => toggle(t.code, e.target.checked)} />
                  <span>{t.title}{blocked && <span className="muted small">Needs notes or a link.</span>}</span></label></li>
              );
            })}
          </ul>
        </details>
      )}
    </>
  );
}

/* ================================================================ progress and result */

const PHASES: [string, number][] = [   // title, last pipeline step it covers
  ["Read the notes and links", 10], ["Read the code and find the connections", 12], ["Write the documents", 13], ["Draw the diagrams and check the result", 15],
];

function Result({ runId, onOpen, onReview }: Props & { runId: string }) {
  const { data, error, reload, setError } = useLoad(() => api.quickRun(runId), [runId]);
  const [busy, setBusy] = useState(false);
  const working = data?.status === "working";
  useEffect(() => {
    if (!working) return;
    const t = window.setInterval(reload, 1500);
    return () => window.clearInterval(t);
  }, [working, reload]);
  if (!data) return error ? <div className="notice notice--error" role="alert">{error}</div> : <p className="muted">Loading…</p>;
  const q: QuickRequest = data.request;
  return (
    <>
      <header className="panel__head">
        <h1>{q.name}</h1>
        <p className="lede">{q.repositories.length ? q.repositories.map((r) => `${(r.full_name ?? "").split("/").pop()} (${r.branch})`).join(", ") : "From notes and links only"}</p>
      </header>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {data.status !== "ready" && (
        <section className="block" aria-label="Progress">
          <ol className="quick__phases">
            {PHASES.map(([title, last], i) => {
              const done = data.stage_no > last;
              const now = !done && (i === 0 || data.stage_no > PHASES[i - 1][1]);
              return (
                <li key={title} className={done ? "is-done" : now ? "is-now" : ""}>
                  <span aria-hidden="true" className="quick__mark">{done ? "✓" : now && working ? <span className="spinner" /> : now ? "×" : "·"}</span>
                  <span>{title}{now && working && data.progress?.message && <span className="muted small">{data.progress.message}</span>}</span>
                </li>
              );
            })}
          </ol>
          {working && <p className="small muted">You can leave this page. The documents will be listed under {q.name}.</p>}
          {data.status === "stopped" && (
            <div className="notice notice--error" role="alert">
              <p>{data.error}</p>
              <div className="row-actions">
                <button type="button" className="secondary" disabled={busy} onClick={async () => {
                  setBusy(true);
                  try { await api.resumeQuick(runId); await reload(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
                }}>Try again</button>
                <button type="button" className="link" onClick={() => onOpen(null, q.name)}>Change the choices</button>
              </div>
            </div>
          )}
        </section>
      )}
      {data.status !== "working" && data.documents.length > 0 && <Documents docs={data.documents} onEdited={reload} />}
      {data.status === "ready" && data.warnings.length > 0 && (
        <details className="notice notice--warn small" open={data.warnings.length < 3 || undefined}><summary>Good to know ({data.warnings.length})</summary>
          <ul>{data.warnings.map((w) => <li key={w}>{w}</li>)}</ul></details>
      )}
      {data.status === "ready" && (
        <div className="actions">
          <button type="button" className="secondary" onClick={() => onOpen(null, q.name)}>Change and create again</button>
          <button type="button" className="link" onClick={() => void onReview(data.workspace_id, runId)}>Review for publishing</button>
        </div>
      )}
    </>
  );
}

function Documents({ docs, onEdited }: { docs: LibraryDoc[]; onEdited: () => Promise<void> }) {
  const [editing, setEditing] = useState<LibraryDoc | null>(null);
  const order = useMemo(() => [...MAIN.map(([c]) => c), ...docs.map((d) => d.code)], [docs]);
  const sorted = useMemo(() => [...docs].sort((a, b) => order.indexOf(a.code) - order.indexOf(b.code)), [docs, order]);
  const [open, setOpen] = useState(sorted[0].id);
  const doc = sorted.find((d) => d.id === open) ?? sorted[0];
  const full = useLoad(() => api.document(doc.run_id, doc.id), [doc.id]);
  const title = (d: LibraryDoc) => MAIN.find(([c]) => c === d.code)?.[1] ?? d.doc_title;
  return (
    <section className="block" aria-label="Documents">
      <div className="quick__docbar">
        {sorted.length > 1 ? (
          <div className="seg" role="tablist">{sorted.map((d) => (
            <button key={d.id} type="button" role="tab" aria-selected={d.id === doc.id} className={d.id === doc.id ? "is-on" : ""} onClick={() => setOpen(d.id)}>{title(d)}</button>
          ))}</div>
        ) : <h2>{title(doc)}</h2>}
        <span className="muted small">Draft, version {doc.version}</span>
        <span className="library__tools">
          {full.data?.id === doc.id && full.data.can_edit && <button type="button" className="secondary" onClick={() => setEditing(doc)}>Edit</button>}
          <button type="button" className="secondary" onClick={() => saveAsHtml(doc).catch((e) => full.setError((e as Error).message))}>Download HTML</button>
          <a className="secondary btn-link" href={api.documentUrl(doc.run_id, doc.id)} download>Download Markdown</a>
        </span>
      </div>
      {full.error && <div className="notice notice--error" role="alert">{full.error}</div>}
      {full.data?.id === doc.id ? <MarkdownView markdown={full.data.markdown} diagramBase={`/api/runs/${doc.run_id}/diagrams/`} /> : <p className="muted">Loading…</p>}
      {editing && <DocumentEditor doc={editing} onClose={() => setEditing(null)} onSaved={onEdited} />}
    </section>
  );
}
