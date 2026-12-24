import { useEffect, useState } from "react";
import { api } from "./api";
import { matches, SearchBox, usePaged } from "./components/Listing";
import { inApp, offers } from "./projectMenu";
import { kindOf, type RunSummary, type Workspace } from "./types";

const day = (s: string) => new Date(s).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

/**
 * The first page of Requirement Intelligence: the projects with their requirement runs (BRD, PRD, FRS written and approved before
 * development) and the way to start a new one. A requirement run opens in the same steps as the Documentation Pipeline, without
 * the analysis of the code (steps 11 and 12).
 */
export function RequirementsHome({ projects, focus, canCreate, onOpen, onCreate, onShowAll }: {
  /** The projects this person works in. */
  projects: Workspace[];
  /** Only this project (from #ws-{id}/requirements when it has no requirement run yet). */
  focus?: string | null;
  canCreate: boolean;
  onOpen: (wsId: string, runId: string) => void;
  /** One project serves every part: it is created on the shared form. */
  onCreate: () => void;
  onShowAll?: () => void;
}) {
  // an administrator of the organisation can switch Requirement Intelligence off in a project's menu (Organisation, Menu)
  const offered = projects.filter((p) => offers(p, "requirements"));
  const shown = focus ? offered.filter((p) => p.id === focus) : offered;
  const [runs, setRuns] = useState<Record<string, RunSummary[] | null>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const ids = shown.map((p) => p.id).join();
  useEffect(() => {
    let live = true;
    for (const p of shown) api.workspaceRuns(p.id, "requirements")
      .then((r) => { if (live) setRuns((x) => ({ ...x, [p.id]: r.runs.filter((y) => kindOf(y) === "requirements") })); })
      .catch(() => { if (live) setRuns((x) => ({ ...x, [p.id]: null })); });
    return () => { live = false; };
  }, [ids]); // eslint-disable-line react-hooks/exhaustive-deps

  async function create(wsId: string) {
    setBusy(wsId); setProblem(null);
    try { const r = await api.createRun(wsId, "requirements"); onOpen(wsId, r.run_id); }
    catch (e) { setProblem(`The requirement run could not be started: ${(e as Error).message}`); } finally { setBusy(null); }
  }

  const [q, setQ] = useState("");
  const found = shown.filter((p) => matches(q, p.name, p.platform, p.description));
  const page = usePaged(found, "requirements-projects");
  const focused = focus ? shown[0] : null;
  return (
    <main className="main">
      <header className="hero hero--projects panel__head library-page__head">
        <div>
          <h1>{focused ? `Requirement Intelligence: ${focused.name}` : "Requirement Intelligence"}</h1>
          <p className="lede">The business, product and functional requirements (BRD, PRD, FRS) of a project, from meetings, Jira, Confluence and files,
            approved before development and then turned into the backlog in Delivery Intelligence. Meeting notes become requirement lines and open questions.</p>
          {!focus && offered.length > 0 && <SearchBox value={q} onChange={setQ} label="Search projects" placeholder="Search by name or product" found={found.length} total={offered.length} />}
        </div>
        {canCreate && !focus && <button type="button" className="primary" onClick={onCreate}>Create project</button>}
      </header>
      {problem && <div className="notice notice--error" role="alert">{problem}</div>}
      {focus && !focused && <p className="muted">This project cannot be opened here.</p>}
      {focus && onShowAll && <p><a href="#requirements" onClick={inApp(onShowAll)}>All projects</a></p>}
      {!focus && projects.length > 0 && offered.length === 0 && <p className="muted">Requirement Intelligence is switched off in the menu of your projects. An administrator of the organisation switches it on under Organisation, Menu.</p>}
      {!focus && projects.length === 0 && <p className="muted">{canCreate ? "No projects yet. Create one to start writing its requirements." : "You are not in a project yet. Ask an administrator of your organisation to add you to one."}</p>}
      {q.trim() && found.length === 0 && <p className="muted">No project matches “{q.trim()}”.</p>}
      <ul className="projects">
        {page.rows.map((p) => {
          const list = runs[p.id];
          return (
            <li key={p.id} className="project project--requirements">
              <div className="project__main">
                <h2>{list?.length ? <a className="project__name" href={`#ws-${p.id}/requirements`} onClick={inApp(() => onOpen(p.id, list[0].id))}>{p.name}</a>
                  : <span className="project__name">{p.name}</span>}</h2>
                <p className="small muted">{p.platform}{p.description && `. ${p.description}`}</p>
                {list === undefined ? <p className="small muted">Loading the requirement runs…</p>
                  : list === null ? <p className="small muted">The runs could not be loaded.</p>
                  : !list.length ? <p className="small muted">No requirement run yet. Press New requirement run to start one: it reads Jira, Confluence, files and meeting notes and writes the BRD, PRD and FRS for approval.</p>
                  : <ul className="req-runs small">{list.slice(0, focus ? 50 : 4).map((r) => (
                    <li key={r.id}><a href={`#ws-${p.id}/requirements/${r.id}`} onClick={inApp(() => onOpen(p.id, r.id))}>Run {r.number}</a>
                      <span className="muted">{day(r.created_at)}{r.first_feature ? ` · ${r.first_feature}${r.features > 1 ? ` and ${r.features - 1} more` : ""}` : ""}{r.status ? ` · ${r.status}` : ""}</span></li>))}
                    {!focus && list.length > 4 && <li className="muted">and {list.length - 4} earlier</li>}
                  </ul>}
              </div>
              <dl className="project__facts">
                <div><dt>Requirement runs</dt><dd>{list ? list.length : "–"}</dd></div>
              </dl>
              <div className="project__links">
                {!!list?.length && <a className="btn btn--primary" href={`#ws-${p.id}/requirements/${list[0].id}`} onClick={inApp(() => onOpen(p.id, list[0].id))}>Open the latest run</a>}
                <button type="button" className={list?.length ? undefined : "primary"} disabled={busy === p.id} onClick={() => void create(p.id)}>{busy === p.id ? "Starting…" : "New requirement run"}</button>
                {offers(p, "delivery") && <a className="btn" href={`#ws-${p.id}/delivery/requirements`}>In Delivery</a>}
                <a className="btn" href={`#ws-${p.id}/requirements/meetings`}>Meetings</a>
              </div>
            </li>
          );
        })}
      </ul>
      {page.pager}
    </main>
  );
}
