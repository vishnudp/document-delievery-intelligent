import { useEffect, useState } from "react";
import { api } from "../api";
import type { TicketProject, TicketSettings as State, Workspace } from "../types";
import { useLoad } from "./useLoad";

/** Where people of this project create tickets from the GAP analysis. Saving asks Jira whether it would work; it creates nothing. */
export function TicketSettings({ project }: { project: Workspace }) {
  const { data, error } = useLoad(() => api.ticketSettings(project.id), [project.id]);
  const [state, setState] = useState<State | null>(null);
  const [on, setOn] = useState(false);
  const [tool, setTool] = useState<"jira" | "other">("jira");
  const [key, setKey] = useState("");
  const [type, setType] = useState("");
  const [labels, setLabels] = useState("");
  const [fields, setFields] = useState<Record<string, string>>({});
  const [under, setUnder] = useState(true);
  const [jira, setJira] = useState<TicketProject | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const show = (s: State) => {
    setState(s); setOn(s.on); setTool(s.tool); setKey(s.project?.key ?? s.suggested_project ?? ""); setType(s.type?.id ?? ""); setLabels((s.on || s.project ? s.labels : ["gap-analysis"]).join(", "));
    setFields(Object.fromEntries(Object.entries(s.fields).map(([k, f]) => [k, f.value]))); setUnder(s.under_feature);
  };
  useEffect(() => { if (data) { show(data); if (data.on && data.tool === "jira" && data.may_change && data.project) void ask(data.project.key, data.type?.id); } }, [data]); // eslint-disable-line react-hooks/exhaustive-deps
  async function ask(k = key, t = type) {
    setProblem(null);
    setBusy(true);
    try { const p = await api.ticketProject(project.id, k.trim().toUpperCase(), t || undefined); setJira(p); setKey(p.key); if (!p.types.some((x) => x.id === t)) setType(""); } catch (e) { setJira(null); setProblem((e as Error).message); } finally { setBusy(false); }
  }
  async function save() {
    setBusy(true);
    setProblem(null);
    setNote("");
    try {
      show(await api.saveTicketSettings(project.id, { on, tool, project: key.trim(), type_id: type, labels: labels.split(/[,\s]+/).filter(Boolean), fields, under_feature: under }));
      setNote(on ? "Saved. Nothing was created: people create tickets in the GAP analysis." : "Saved. This project creates no tickets. Existing tickets stay.");
    } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }
  if (error) return <div className="notice notice--error" role="alert">{error}</div>;
  if (!state) return <p className="muted">Loading…</p>;
  const off = !state.may_change || busy;
  const loaded = jira && jira.key === key.trim().toUpperCase();
  const missing = on && tool === "jira" && (!loaded ? "read the issue types of the project" : !type ? "choose the type of the tickets" : jira.asked.some((f) => !fields[f.id]?.trim()) ? "fill in what Jira needs" : null);
  const touch = () => setNote("");
  return (
    <form className="settings__form" onSubmit={(e) => { e.preventDefault(); if (!missing) void save(); }}>
      <p className="small muted">Used by <strong>Create ticket</strong> in the GAP analysis. The app prepares each ticket; a person reads it, changes it and sends it. It never creates one by itself.</p>
      <label className="check"><input type="checkbox" checked={on} disabled={off} onChange={(e) => { touch(); setOn(e.target.checked); }} /><span>Allow people of this project to create tickets</span></label>
      {on && (
        <>
          <fieldset className="gap-amount" disabled={off}>
            <legend>Ticketing tool</legend>
            <label className="check"><input type="radio" name="tt" checked={tool === "jira"} onChange={() => { touch(); setTool("jira"); }} /><span>Jira <span className="small muted">{state.jira.live ? state.jira.address : "Not connected, so no real ticket is created."}</span></span></label>
            <label className="check"><input type="radio" name="tt" checked={tool === "other"} disabled={!state.other} onChange={() => { touch(); setTool("other"); }} /><span>{state.other?.name ?? "Another tool"} <span className="small muted">{state.other ? (state.other.live ? "Connected." : "Example data.")
              : "For example NetOps or ServiceNow. An administrator connects it under Organisation, Connections."}</span></span></label>
          </fieldset>
          {tool === "jira" && (
            <>
              <div className="field">
                <label htmlFor="tk-p">Jira project</label>
                <div className="decide__row">
                  <input id="tk-p" value={key} disabled={off} maxLength={20} placeholder="Key, for example KB" onChange={(e) => { touch(); setKey(e.target.value.toUpperCase()); }} />
                  <button type="button" className="secondary" disabled={off || !key.trim()} onClick={() => ask()}>{busy ? "Asking Jira…" : "Read issue types"}</button>
                </div>
                {loaded && <p className="field__hint">{jira.name}{!jira.may_create && <strong className="bad">. The Jira account of this app may not create issues here.</strong>}</p>}
              </div>
              {loaded && (
                <div className="field">
                  <label htmlFor="tk-t">Type of the tickets</label>
                  <select id="tk-t" value={type} disabled={off} onChange={(e) => { touch(); setType(e.target.value); void ask(key, e.target.value); }}>
                    <option value="">Choose…</option>{jira.types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                  </select>
                </div>
              )}
              {loaded && type && jira.asked.map((f) => (
                <div key={f.id} className="field">
                  <label htmlFor={`tk-${f.id}`}>{f.name} <span className="small muted">Jira needs it. Used for every ticket</span></label>
                  {f.kind === "unknown" ? <p className="field__error">This app cannot fill in this kind of field. Choose another type.</p>
                    : f.options.length ? <select id={`tk-${f.id}`} value={fields[f.id] ?? ""} disabled={off} onChange={(e) => { touch(); setFields((x) => ({ ...x, [f.id]: e.target.value })); }}>
                      <option value="">Choose…</option>{f.options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select>
                      : <input id={`tk-${f.id}`} value={fields[f.id] ?? ""} disabled={off} onChange={(e) => { touch(); setFields((x) => ({ ...x, [f.id]: e.target.value })); }} />}
                </div>
              ))}
              <div className="field">
                <label htmlFor="tk-l">Labels</label>
                <input id="tk-l" value={labels} disabled={off} onChange={(e) => { touch(); setLabels(e.target.value); }} />
                <p className="field__hint">Separated by commas. They help to find these tickets in Jira.</p>
              </div>
              <label className="check"><input type="checkbox" checked={under} disabled={off} onChange={(e) => { touch(); setUnder(e.target.checked); }} /><span>Put a ticket under the Epic of its feature <span className="small muted">It can be changed in each ticket.</span></span></label>
            </>
          )}
        </>
      )}
      {state.may_change ? (
        <div className="settings__save">
          <button type="submit" className="primary" disabled={busy || !!missing}>{busy ? "Checking…" : "Save"}</button>
          <span className="small muted" role="status">{note || (missing ? `Still to do: ${missing}.` : "")}</span>
          {problem && <p className="field__error" role="alert">{problem}</p>}
        </div>
      ) : <p className="small muted">Your role in this project does not allow changing this.</p>}
    </form>
  );
}
