import { useEffect, useState } from "react";
import { api } from "../api";
import type { ConfluenceState, Workspace } from "../types";
import { ConfluencePages } from "./ConfluencePages";
import { useLoad } from "./useLoad";

/** May this project write to Confluence, and where; below it, every document with the version to write. */
export function ConfluenceSettings({ project }: { project: Workspace }) {
  const { data, error } = useLoad(() => api.confluence(project.id), [project.id]);
  const [state, setState] = useState<ConfluenceState | null>(null);
  const [spaces, setSpaces] = useState<{ key: string; name: string }[]>([]);
  const [on, setOn] = useState(false);
  const [space, setSpace] = useState("");
  const [parent, setParent] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const show = (s: ConfluenceState) => { setState(s); setOn(s.on); setSpace(s.space?.key ?? ""); setParent(s.parent?.url ?? ""); };
  useEffect(() => { if (data) show(data); }, [data]);
  useEffect(() => { if (on && state?.may_change && !spaces.length) api.confluenceSpaces(project.id).then((r) => setSpaces(r.spaces)).catch(() => undefined); }, [on, state?.may_change]); // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <div className="notice notice--error" role="alert">{error}</div>;
  if (!state) return <p className="muted">Loading…</p>;
  const dirty = on !== state.on || (on && (space.trim() !== (state.space?.key ?? "") || parent.trim() !== (state.parent?.url ?? "")));
  async function save() {
    setBusy(true);
    setProblem(null);
    setNote("");
    try {
      show(await api.allowConfluence(project.id, on, space.trim(), parent.trim()));
      setNote(on ? "Saved. Nothing was written yet: choose the documents below." : "Saved. This project cannot write to Confluence. Existing pages stay.");
    } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <>
      <form className="settings__form" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        {!state.live && <p className="notice notice--warn small">Confluence is not connected, so nothing real is written. An administrator connects it under <a href="#organisation/connections">Organisation, Connections</a>.</p>}
        <label className="check"><input type="checkbox" checked={on} disabled={!state.may_change || busy} onChange={(e) => { setNote(""); setOn(e.target.checked); }} />
          <span>Allow writing documents to Confluence <span className="small muted">Nothing is written by itself. A person chooses each document and its version.</span></span></label>
        {on && <>
          <div className="field">
            <label htmlFor="cf-space">Space</label>
            <input id="cf-space" list="cf-spaces" value={space} disabled={!state.may_change || busy} placeholder="Key of the space, for example KB" onChange={(e) => { setNote(""); setSpace(e.target.value); }} />
            <datalist id="cf-spaces">{spaces.map((s) => <option key={s.key} value={s.key}>{s.name}</option>)}</datalist>
            <p className="field__hint">{spaces.find((s) => s.key === space.trim())?.name ?? (state.space?.key === space.trim() ? state.space.name : `The part after /spaces/ in the address of a page${state.address ? ` on ${new URL(state.address).hostname}` : ""}.`)}</p>
          </div>
          <div className="field">
            <label htmlFor="cf-parent">Parent page (optional)</label>
            <input id="cf-parent" value={parent} disabled={!state.may_change || busy} placeholder="Address of the page in Confluence" onChange={(e) => { setNote(""); setParent(e.target.value); }} />
            <p className="field__hint">{state.parent && parent.trim() === state.parent.url ? state.parent.title : "Every feature gets a page below it, with its documents under that. Empty: at the top of the space."}</p>
          </div>
        </>}
        {state.may_change ? (
          <div className="settings__save">
            <button type="submit" className="primary" disabled={busy || !dirty || (on && !space.trim())}>{busy ? "Checking…" : "Save"}</button>
            <span className="small muted" role="status">{note || (dirty ? "Not saved yet." : "")}</span>
            {problem && <p className="field__error" role="alert">{problem}</p>}
          </div>
        ) : <p className="small muted">Your role in this project does not allow changing this.</p>}
      </form>
      {state.on && <div className="settings__form settings__form--wide"><h2 className="settings__h">Documents in Confluence</h2><ConfluencePages projectId={project.id} state={state} onState={setState} /></div>}
    </>
  );
}
