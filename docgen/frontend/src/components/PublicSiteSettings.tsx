import { useEffect, useState } from "react";
import { api } from "../api";
import { may, useMe } from "../me";
import type { PublicSite, Workspace } from "../types";
import { SiteVersions } from "./SiteVersions";
import { useLoad } from "./useLoad";

/** The docs site: which versions it shows, and what of it everybody may read. */
export function DocsSiteSettings({ project }: { project: Workspace }) {
  const [changes, setChanges] = useState(0);
  return (
    <>
      <div className="settings__form settings__form--wide"><SiteVersions projectId={project.id} onChanged={() => setChanges((n) => n + 1)} /></div>
      <PublicSiteSettings project={project} changes={changes} />
    </>
  );
}

/** What everybody may read without logging in. Nothing goes there until somebody presses the button. */
function PublicSiteSettings({ project, changes }: { project: Workspace; /** Counts changes of the versions. */ changes: number }) {
  const { me } = useMe();
  const { data, error } = useLoad(() => api.publicSite(project.id), [project.id, changes]);
  const [state, setState] = useState<PublicSite | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => { if (data) { setState(data); setPicked(data.documents); setAddress(data.address); } }, [data]);
  if (error) return <div className="notice notice--error" role="alert">{error}</div>;
  if (!state) return <p className="muted">Loading…</p>;
  const allowed = me.mode === "local" || may(me, project.id, "site");
  const live = state.on && !!state.published_at;
  const same = [...picked].sort().join() === [...state.documents].sort().join() && address === state.address;
  const base = new URL(state.base, window.location.origin).href;
  const url = state.url && new URL(state.url, window.location.origin).href;
  const ready = state.types.filter((t) => t.approved);
  const pages = state.types.filter((t) => picked.includes(t.key)).reduce((n, t) => n + t.approved, 0);
  async function save(on: boolean) {
    setBusy(true);
    setNote(null);
    setProblem(null);
    try {
      const s = await api.savePublicSite(project.id, on, picked, address);
      setState(s);
      setPicked(s.documents);
      setAddress(s.address);
      setNote(on ? `The public site now has ${s.pages.length} page${s.pages.length === 1 ? "" : "s"} of this project.` : "This project is no longer on the public site.");
    } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <div className="settings__form">
      <h2 className="settings__h">The public docs site</h2>
      <p>The public site is separate from this app: plain files without login, database or drafts. It shows only approved documents of the types you release here. Lists of sources, Jira facts, open questions and links to internal tools are taken out.</p>
      <p className={`notice small ${state.changed ? "notice--warn" : ""}`} role="status">
        {!live ? "This project is not on the public site." : <>On the public site since {new Date(state.published_at!).toLocaleString()}, with {state.pages.length} page{state.pages.length === 1 ? "" : "s"}.
          {state.changed && " The approved documents or the chosen versions changed since then, so it is not up to date."} <br /><a href={url!} target="_blank" rel="noreferrer">{url}</a></>}
      </p>
      {!state.ready && <p className="notice notice--warn small">The reading part of the site is not built yet. Run <code>npm run build:docs</code> in the frontend folder once.</p>}
      <div className="field">
        <label htmlFor="public-address">Public address of this project</label>
        <span className="public-address"><span className="muted">{base}</span><input id="public-address" type="text" maxLength={60} spellCheck={false} autoCapitalize="none" disabled={!allowed || busy} value={address}
          onChange={(e) => setAddress(e.target.value.toLowerCase().replace(/[\s_]+/g, "-"))} /></span>
        <p className="field__hint">This address shows only this project. Other projects have their own.{live && address !== state.address && " Links to the present address lead to the new one after the next update."}</p>
      </div>
      <h2 className="settings__h">Documents that everybody may read</h2>
      {allowed && ready.length > 0 && <p className="small"><button type="button" className="link" disabled={busy} onClick={() => setPicked(state.types.map((t) => t.key))}>Select all</button></p>}
      <fieldset className="bare" disabled={!allowed || busy}>
        <div className="checks checks--list">
          {state.types.map((t) => (
            <label key={t.key} className="check"><input type="checkbox" checked={picked.includes(t.key)} onChange={() => setPicked((p) => (p.includes(t.key) ? p.filter((k) => k !== t.key) : [...p, t.key]))} />
              <span>{t.title} <span className="small muted">{t.approved ? `${t.approved} approved` : "none approved yet"}</span></span></label>))}
        </div>
      </fieldset>
      <p className="small muted">Only approved documents appear. Key links is never public, because it only lists internal tools. Technical documents, such as the architecture, describe your internal systems to everybody.</p>
      {allowed && (
        <div className="actions actions--wrap">
          <button type="button" className="primary" disabled={busy || !state.ready || !pages || !address} onClick={() => save(true)}>
            {busy ? "Writing…" : live ? "Update the public site" : `Put ${pages} page${pages === 1 ? "" : "s"} on the public site`}</button>
          {live && <button type="button" className="secondary danger" disabled={busy} onClick={() => save(false)}>Take this project off</button>}
          {live && <a className="secondary btn-link" href={api.publicSiteZip(project.id)} download>Download the site (.zip)</a>}
        </div>
      )}
      <p className="small muted" role="status">{note ?? (!pages ? "No approved document of the chosen types. Approve documents in step 15 first." : live && !same ? "The new choice is used when you update the site." : "")}</p>
      {problem && <p className="field__error" role="alert">{problem}</p>}
      {state.pages.length > 0 && same && (
        <details className="small"><summary>{state.pages.length} page{state.pages.length === 1 ? "" : "s"} {state.changed || !live ? "after the next update" : "on the site"}</summary>
          <ul>{state.pages.map((p, i) => <li key={i}>{p.feature}: {p.title}, version {p.version}</li>)}</ul></details>
      )}
      <h2 className="settings__h">Where it runs</h2>
      <p className="small">Any web server can show the folder <code>{state.folder}</code>. It holds only this project, so it can have its own domain. The README says how to run it on its own address, under “Deploy”.</p>
    </div>
  );
}
