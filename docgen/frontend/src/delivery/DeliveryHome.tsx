import { useEffect, useState } from "react";
import { inApp } from "../projectMenu";
import { matches, SearchBox, usePaged } from "../components/Listing";
import type { Workspace } from "../types";
import { di, type Overview } from "./client";
import "./delivery.css";


/**
 * The first page of Delivery Intelligence: its projects, with a way to create one or to set it up for a project that has none yet.
 */
export function DeliveryHome({ projects, canCreate, onOpen, onCreate }: {
  projects: Workspace[]; canCreate: boolean; onOpen: (id: string) => void;
  /** One project serves both parts: it is created on the shared form. */
  onCreate: () => void;
}) {
  const [figures, setFigures] = useState<Record<string, Overview | null>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const load = (ids: string[]) => {
    let live = true;
    for (const id of ids) di.overview(id).then((o) => { if (live) setFigures((f) => ({ ...f, [id]: o })); }).catch(() => { if (live) setFigures((f) => ({ ...f, [id]: null })); });
    return () => { live = false; };
  };
  useEffect(() => load(projects.map((p) => p.id)), [projects.map((p) => p.id).join()]); // eslint-disable-line react-hooks/exhaustive-deps

  /** Switch Delivery Intelligence on for a project that has it off. */
  async function setUp(id: string) {
    setBusy(id); setProblem(null);
    try { await di.setConfig(id, "module.delivery.enabled", true); onOpen(id); }
    catch (err) { setProblem((err as Error).message); } finally { setBusy(null); }
  }

  const [q, setQ] = useState("");
  const found = projects.filter((p) => matches(q, p.name, p.platform, p.description, figures[p.id]?.profile?.client, figures[p.id]?.profile?.methodology));
  const on = usePaged(found.filter((p) => figures[p.id]?.on !== false), "delivery-projects");
  const off = usePaged(found.filter((p) => figures[p.id]?.on === false), "delivery-projects-off");
  return (
    <main className="main di">
      <header className="hero hero--delivery panel__head library-page__head">
        <div>
          <h1>Delivery Intelligence</h1>
          {projects.length > 0 && <SearchBox value={q} onChange={setQ} label="Search projects" placeholder="Search by name, product, client or way of working" found={found.length} total={projects.length} />}
        </div>
        {canCreate && <button type="button" className="primary" onClick={onCreate}>Create project</button>}
      </header>
      {problem && <div className="notice notice--error" role="alert">{problem}</div>}

      {projects.length === 0 && <p className="muted">No projects yet.{canCreate ? " Create the first one." : " Ask an administrator of your organisation to create one."}</p>}
      <ul className="projects">
        {on.rows.map((p) => {
          const o = figures[p.id];
          const items = o ? Object.values(o.items).reduce((a, b) => a + b, 0) : null;
          return (
            <li key={p.id} className="project project--delivery">
              <div className="project__main">
                <h2><a className="project__name" href={`#ws-${p.id}/delivery/overview`} onClick={inApp(() => onOpen(p.id))}>{p.name}</a></h2>
                <p className="small muted">{p.platform}{p.description && `. ${p.description}`}</p>
                {o?.profile && <p className="small muted">{o.profile.methodology} · {o.profile.operating_model}{o.profile.client ? ` · ${o.profile.client}` : ""}</p>}
              </div>
              <dl className="project__facts">
                <div><dt>Work items</dt><dd>{items ?? "–"}</dd></div>
                <div><dt>Done</dt><dd>{o ? o.items.done ?? 0 : "–"}</dd></div>
                <div><dt>Decisions waiting</dt><dd>{o ? o.decisions.open : "–"}</dd></div>
              </dl>
              <div className="project__links">
                <a className="btn btn--delivery" href={`#ws-${p.id}/delivery/overview`} onClick={inApp(() => onOpen(p.id))}>Open</a>
                <a className="btn" href={`#ws-${p.id}/delivery/plan`}>Plan</a>
                <a className="btn" href={`#ws-${p.id}/delivery/work`}>Work</a>
                <a className="btn" href={`#ws-${p.id}/delivery/decisions`}>Decisions</a>
              </div>
            </li>
          );
        })}
      </ul>
      {on.pager}
      {q.trim() && found.length === 0 && <p className="muted">No project matches “{q.trim()}”.</p>}
      {off.total > 0 && <>
        <h2 className="di-home__sub">Not set up yet</h2>
        <p className="muted small">These projects use the Documentation Pipeline only. Setting up Delivery Intelligence does not change their documents.</p>
        <ul className="projects">
          {off.rows.map((p) => (
            <li key={p.id} className="project project--off">
              <div className="project__main">
                <h2><span className="project__name">{p.name}</span></h2>
                <p className="small muted">{p.platform}{p.description && `. ${p.description}`}</p>
              </div>
              <div className="project__links">
                <button type="button" disabled={busy === p.id} onClick={() => void setUp(p.id)}>{busy === p.id ? "Setting up…" : "Set up Delivery Intelligence"}</button>
              </div>
            </li>
          ))}
        </ul>
        {off.pager}
      </>}
    </main>
  );
}
