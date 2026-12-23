import { useCallback, useEffect, useId, useState } from "react";
import { api } from "./api";
import { DocumentPreview } from "./components/DocumentPreview";
import { RoleSignIn } from "./components/PortalSignIn";
import { useLoad } from "./components/useLoad";
import { STATUS_TEXT } from "./status";
import type { UiConfig, UiFeature, UiLive, UiOverview, UiStep } from "./types";

export const PURPOSES: [keyof UiConfig & ("userManual" | "gapAnalysis" | "uiValidation" | "screenshotCapture" | "networkCapture"), string, string][] = [
  ["userManual", "User Manual", "Make the document “User Manual/Gap Analysis with Playwright”."],
  ["gapAnalysis", "GAP analysis", "Offer “With Playwright” when a GAP analysis is started."],
  ["uiValidation", "Screen check", "Report pages that do not open, failed requests and browser errors."],
  ["screenshotCapture", "Pictures of the screens", "Use a test account: a picture shows everything that is on the screen."],
  ["networkCapture", "API calls of the screens", "List the calls the browser makes and compare them with the code."],
];
const on = (c: UiConfig) => PURPOSES.filter(([k]) => c[k]).map(([, t]) => t);

/** The user manual of each feature: the one of the pipeline, and the one with the screens of the running portal. No step runs here. */
export function UserManual({ runId, workspaceId, onSettings }: { runId: string; workspaceId: string; onSettings: () => void }) {
  const { data, error, reload } = useLoad(() => api.playwright(runId), [runId]);
  const [live, setLive] = useState<Record<string, UiLive>>({});
  const [open, setOpen] = useState<string | null | undefined>(undefined);      // undefined: the first one
  const feats = (data?.features ?? []).map((f) => ({ ...f, ...(live[f.feature_id] ?? {}) }));
  const running = feats.some((f) => f.status === "running");
  const changed = useCallback(async () => { setLive({}); await reload(); }, [reload]);
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(async () => {
      try {
        const { features } = await api.playwrightProgress(runId);
        if (Object.values(features).some((v) => v.status === "running")) setLive(features); else await changed();
      } catch { /* the next look tries again */ }
    }, 2000);
    return () => window.clearInterval(id);
  }, [running, runId, changed]);
  const shown = open === undefined ? feats[0]?.feature_id : open;
  return (
    <section className="panel">
      <header className="panel__head">
        <p className="panel__step">Optional, beside the steps</p>
        <h1>User Manual and Gap Analysis with Playwright</h1>
        <p className="lede">The User Manual of each feature, and a second document with the screens of the running portal and the GAP analysis with Playwright. You add the second one yourself with a button. No step of the pipeline runs again, no model is asked, and the other documents stay as they are.</p>
      </header>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {data?.not_installed && <div className="notice notice--warn small"><p>{data.not_installed} Everything else in the app works without it.</p></div>}
      {data && !data.not_installed && !data.portals.length && (
        <div className="notice notice--warn small"><p>Playwright needs the address of a portal. It is set once for the project.</p>
          <button type="button" className="secondary" onClick={onSettings}>Add a portal</button></div>
      )}
      {data && !feats.length && <p className="muted">This run has no features yet. Finish step 3 first.</p>}
      {feats.map((f) => (
        <details key={f.feature_id} className="accordion" open={shown === f.feature_id}>
          <summary onClick={(e) => { e.preventDefault(); setOpen(shown === f.feature_id ? null : f.feature_id); }}>
            <span className="accordion__title">{f.label}</span>
            <span className="muted small">{f.status === "running" ? "The portal is being opened" : f.config.enabled ? `Playwright on: ${on(f.config).join(", ") || "nothing chosen"}` : "Playwright off"}</span>
          </summary>
          {shown === f.feature_id && <Feature f={f} data={data!} runId={runId} workspaceId={workspaceId} changed={changed} />}
        </details>
      ))}
    </section>
  );
}

function Feature({ f, data, runId, workspaceId, changed }: { f: UiFeature; data: UiOverview; runId: string; workspaceId: string; changed: () => Promise<void> }) {
  const [tab, setTab] = useState<"plain" | "playwright">("playwright");
  const [view, setView] = useState<{ id: string; run_id: string; title: string; version: number; status: UiDoc["status"]; created_at: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  async function act(fn: () => Promise<unknown>, done?: string) {
    setBusy(true);
    setError(null);
    setNote(null);
    try { await fn(); await changed(); setNote(done ?? null); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  const running = f.status === "running";
  const m = f.manual, old = f.user_manual;
  const used = !f.config.enabled || data.not_installed ? [] : data.sign_ins.filter((s) => !f.config.where.length || f.config.where.some((w) => w.portal === s.portal && (!w.roles.length || w.roles.includes(s.role))));
  return (
    <>
      <div className="tabs" role="tablist" aria-label={`User manuals of ${f.name ?? f.label}`}>
        <button type="button" role="tab" aria-selected={tab === "plain"} onClick={() => setTab("plain")}>User Manual</button>
        <button type="button" role="tab" aria-selected={tab === "playwright"} onClick={() => setTab("playwright")}>User Manual/Gap Analysis with Playwright</button>
      </div>
      {tab === "plain" ? (old ? (
        <div className="manual-doc"><p>Written by the pipeline in step 13 from the requirements and sources. Version {old.version}, {STATUS_TEXT[old.status].toLowerCase()}.</p>
          <button type="button" className="secondary" onClick={() => setView(old)}>Open the User Manual</button></div>
      ) : <p className="muted">The pipeline has not written a User Manual for this feature. The one with Playwright can be added all the same.</p>) : (
        <>
          {m && (
            <div className="manual-doc">
              <p>Version {m.version}, {STATUS_TEXT[m.status].toLowerCase()}, {new Date(m.created_at).toLocaleString()}. {m.on_site ? "This version is in the docs site." : "It is not in the docs site yet."}
                {m.older && " The portal was opened again since then."}</p>
              <div className="actions actions--wrap">
                <button type="button" className="primary" onClick={() => setView({ ...m, run_id: runId })}>Open the document</button>
                {!m.on_site && <button type="button" className="secondary" disabled={busy} onClick={() => act(() => api.showVersions(workspaceId, [m.id]), "Your team sees it in the docs site now. Readers see it when it is approved.")}>Show in the docs site</button>}
                {!running && f.pages > 0 && <button type="button" className="secondary" disabled={busy} onClick={() => act(() => api.playwrightManual(runId, f.feature_id), "A new version was made from the newest screens and the last GAP analysis with Playwright.")}>Make a new version with the newest screens and GAP analysis</button>}
              </div>
            </div>
          )}
          {running ? (
            <div className="gap-ask" aria-live="polite">
              <p><span className="spinner" aria-hidden="true" /> Opening the portal{f.progress.now ? `: ${f.progress.now}` : ""} <span className="muted small">{f.progress.opened ?? 0} page(s) read, at most {f.progress.most ?? "…"}</span></p>
              <progress max={f.progress.most || 1} value={f.progress.opened ?? 0} aria-label="Pages read" />
              <div className="actions"><button type="button" className="secondary" disabled={busy} onClick={() => act(() => api.stopPlaywright(runId, f.feature_id))}>Stop</button>
                <span className="small muted">You can leave this page.</span></div>
            </div>
          ) : (
            <div className="gap-ask">
              <h3>{m ? "Open the portal again" : "Add User Manual/Gap Analysis with Playwright"}</h3>
              <p className="small muted">A browser on the server opens the start pages and the links about this feature, and reads what is there. It takes about 5 seconds for each page. The text of the User Manual and the last GAP analysis with Playwright are taken over when there are any. To add the GAP analysis later, open the page GAP analysis, choose With Playwright, and then make a new version here.</p>
              {f.status === "failed" && <div className="notice notice--error small" role="alert">{f.error}</div>}
              {f.status === "stopped" && <p className="small muted">The last time was stopped.</p>}
              {f.blocked && !data.not_installed && data.portals.length > 0 && (
                <div className="notice notice--warn small" role="status"><p>{f.blocked}</p>
                  {!f.config.enabled && <button type="button" className="secondary" disabled={busy} onClick={() => act(() => api.configurePlaywright(runId, f.feature_id, { ...f.config, enabled: true }))}>Turn it on</button>}</div>
              )}
              {used.length > 0 && (
                <div className="opened-as"><h4>The portal is opened as</h4>
                  {used.map((s) => <div key={`${s.portal}-${s.role}`} className="portal__role"><span>{s.portal_name}, {s.role}</span><RoleSignIn projectId={workspaceId} portal={s.portal} portalName={s.portal_name} role={s.role} state={s} canWindow={data.window} changed={changed} /></div>)}
                </div>
              )}
              <div className="actions actions--wrap">
                <button type="button" className="primary" disabled={busy || !!f.blocked || !f.config.userManual} onClick={() => act(() => api.explorePortal(runId, f.feature_id, true))}>{m ? "Open the portal and make a new version" : "Add User Manual/Gap Analysis"}</button>
                <button type="button" className="secondary" disabled={busy || !!f.blocked} onClick={() => act(() => api.explorePortal(runId, f.feature_id, false))}>Only open and check the screens</button>
              </div>
            </div>
          )}
          {error && <div className="notice notice--error small" role="alert">{error}</div>}
          {note && <p className="small ok" role="status">{note}</p>}
          <Setup key={JSON.stringify(f.config)} f={f} data={data} runId={runId} changed={changed} disabled={running} />
          {f.pages > 0 && <Screens f={f} runId={runId} />}
        </>
      )}
      {view && <DocumentPreview doc={view} onClose={() => setView(null)} onEdited={changed} />}
    </>
  );
}
type UiDoc = NonNullable<UiFeature["manual"]>;

const STEP_TEXT: Record<UiStep["do"], string> = { open: "Open the page", click: "Press", type: "Fill in", choose: "Choose in the list" };

/** The three levels: this feature or not, for what, and which portal and role. */
function Setup({ f, data, runId, changed, disabled }: { f: UiFeature; data: UiOverview; runId: string; changed: () => Promise<void>; disabled: boolean }) {
  const id = useId();
  const [c, setC] = useState<UiConfig>(f.config);
  const [paths, setPaths] = useState(f.config.paths.join("\n"));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (p: Partial<UiConfig>) => setC((x) => ({ ...x, ...p }));
  const now: UiConfig = { ...c, paths: paths.split("\n").map((p) => p.trim()).filter(Boolean), steps: c.steps.filter((s) => s.on.trim()) };
  const dirty = JSON.stringify(now) !== JSON.stringify(f.config);
  const all = c.where.length === 0;
  const uses = (p: string, r: string) => all || c.where.some((w) => w.portal === p && (!w.roles.length || w.roles.includes(r)));
  function toggle(p: string, r: string) {
    const where = data.portals.map((x) => ({ portal: x.id, roles: x.roles.filter((y) => (x.id === p && y === r ? !uses(p, r) : uses(x.id, y))) })).filter((w) => w.roles.length);
    if (where.length) set({ where });
  }
  const step = (i: number, p: Partial<UiStep>) => set({ steps: c.steps.map((s, k) => (k === i ? { ...s, ...p } : s)) });
  async function save() {
    setBusy(true);
    setError(null);
    try { await api.configurePlaywright(runId, f.feature_id, now); await changed(); } catch (e) { setError((e as Error).message); setBusy(false); }
  }
  return (
    <details className="gap-again" open={!f.config.enabled || undefined}>
      <summary>What Playwright does for this feature</summary>
      <form className="gap-ask" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <fieldset className="gap-amount" disabled={disabled || busy}>
          <legend>1. This feature</legend>
          <label className="check"><input type="checkbox" checked={c.enabled} onChange={(e) => set({ enabled: e.target.checked })} /><span>Use Playwright for this feature</span></label>
        </fieldset>
        <fieldset className="gap-amount" disabled={disabled || busy || !c.enabled}>
          <legend>2. What for</legend>
          {PURPOSES.map(([k, t, hint]) => <label key={k} className="check"><input type="checkbox" checked={c[k]} onChange={(e) => set({ [k]: e.target.checked })} /><span>{t} <span className="muted small">{hint}</span></span></label>)}
        </fieldset>
        <fieldset className="gap-amount" disabled={disabled || busy || !c.enabled}>
          <legend>3. Portal and role</legend>
          {!data.portals.length && <p className="small muted">No portal is set for this project yet.</p>}
          {data.portals.map((p) => p.roles.map((r) => <label key={`${p.id}-${r}`} className="check"><input type="checkbox" checked={uses(p.id, r)} onChange={() => toggle(p.id, r)} /><span>{p.name} as {r} <span className="muted small">{p.url}</span></span></label>))}
          <div className="field">
            <label htmlFor={`${id}-p`}>Start pages <span className="muted small">one per line</span></label>
            <textarea id={`${id}-p`} rows={2} spellCheck={false} placeholder="/app/event-hub/home" value={paths} onChange={(e) => setPaths(e.target.value)} />
            <p className="field__hint">The pages of this feature on the portal. Empty: the app starts at the address of the portal and follows links with the feature's name.</p>
          </div>
          <label className="inline-field">At most <input type="number" min={1} max={30} value={c.max_pages} onChange={(e) => set({ max_pages: Math.max(1, Math.min(30, Number(e.target.value) || 1)) })} /> pages for each role</label>
        </fieldset>
        <fieldset className="gap-amount" disabled={disabled || busy || !c.enabled}>
          <legend>Steps to walk through <span className="muted small">optional</span></legend>
          <p className="small muted">Without steps the browser only looks and never presses anything. Steps are done exactly as written, so use a test portal when they change something. Never write a password here.</p>
          {c.steps.map((s, i) => (
            <div key={i} className="decide__row ui-step">
              <span className="small muted">{i + 1}.</span>
              <select aria-label={`Step ${i + 1}: what to do`} value={s.do} onChange={(e) => step(i, { do: e.target.value as UiStep["do"] })}>{Object.entries(STEP_TEXT).map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>
              <input aria-label={`Step ${i + 1}: where`} placeholder={s.do === "open" ? "/app/events" : "Name on the screen, for example Register"} value={s.on} onChange={(e) => step(i, { on: e.target.value })} />
              {(s.do === "type" || s.do === "choose") && <input aria-label={`Step ${i + 1}: value`} placeholder="Value" value={s.value} onChange={(e) => step(i, { value: e.target.value })} />}
              <button type="button" className="link" aria-label={`Remove step ${i + 1}`} onClick={() => set({ steps: c.steps.filter((_, k) => k !== i) })}>Remove</button>
            </div>
          ))}
          <button type="button" className="link" disabled={c.steps.length >= 40} onClick={() => set({ steps: [...c.steps, { do: "click", on: "", value: "" }] })}>Add a step</button>
        </fieldset>
        <div className="actions">
          <button type="submit" className="primary" disabled={disabled || busy}>{busy ? "Saving…" : "Save"}</button>
          <span className="small muted">{dirty ? "Not saved yet." : "Everything is saved. It is kept with the feature, also for later runs."}</span>
        </div>
        {error && <p className="field__error" role="alert">{error}</p>}
      </form>
    </details>
  );
}

/** What was seen the last time. */
function Screens({ f, runId }: { f: UiFeature; runId: string }) {
  const { data, error } = useLoad(() => api.playwrightPages(runId, f.feature_id), [f.feature_id, f.read_at, f.status]);
  if (error) return <div className="notice notice--error small" role="alert">{error}</div>;
  if (!data) return null;
  const good = data.pages.filter((p) => p.ok);
  const calls = data.check?.calls;
  return (
    <>
      <h3>Screens of the portal <span className="muted small">{good.length} read{f.read_at ? `, ${new Date(f.read_at).toLocaleString()}` : ""}</span></h3>
      <ul className="ui-shots">
        {good.filter((p) => p.svg).map((p, i) => (
          <li key={i}><a href={api.diagramUrl(runId, p.svg!)} target="_blank" rel="noreferrer"><img src={api.diagramUrl(runId, p.svg!)} alt={`Screen ${p.title}`} loading="lazy" /></a><span>{p.title}</span><span className="muted small">{p.role}, {p.path}</span></li>
        ))}
      </ul>
      {data.check && (
        <details className="gap-group" open={data.check.good < data.check.total || undefined}>
          <summary>Screen check <span className="muted small">{data.check.good} of {data.check.total} without a problem</span></summary>
          <div className="table-wrap"><table>
            <thead><tr><th>Screen</th><th>Role</th><th>Result</th></tr></thead>
            <tbody>{data.check.rows.map((r, i) => <tr key={i}><td>{r.step && <>{r.step}<br /></>}{r.screen}<br /><code>{r.path}</code></td><td>{r.portal}, {r.role}</td>
              <td>{r.ok ? <span className="ok">No problem found</span> : r.problems.map((x) => <p key={x} className="warn-text">{x}</p>)}</td></tr>)}</tbody>
          </table></div>
        </details>
      )}
      {calls && (
        <details className="gap-group">
          <summary>API calls of these screens <span className="muted small">{calls.length}, {calls.filter((x) => !x.in_code).length} not found in the code that was read</span></summary>
          <div className="table-wrap"><table>
            <thead><tr><th>Call</th><th>Answer</th><th>In the code</th></tr></thead>
            <tbody>{calls.map((x) => <tr key={x.method + x.path}><td><code>{x.method} {x.path}</code></td><td>{x.status ?? "none"}</td><td>{x.in_code ? "Yes" : "Not found"}</td></tr>)}</tbody>
          </table></div>
        </details>
      )}
    </>
  );
}
