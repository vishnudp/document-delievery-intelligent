import { Dashboard } from "./Dashboard";
import { Term } from "../glossary";
import { showsTab } from "../projectMenu";
import { CompactToggle, useCompact } from "../compact";
import { TestProgressCard } from "./TestProgress";
import { InsightTab } from "./Insight";
import { extrasFor } from "./intel";
import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { useLoad } from "../components/useLoad";
import type { Workspace } from "../types";
import { Off as ModuleOff } from "./common";
import { Decisions } from "./Decisions";
import { Finance } from "./Finance";
import { Meetings } from "./Meetings";
import { Quality } from "./Quality";
import { Maturity, Reports } from "./Reports";
import { RequirementsTab } from "./Requirements";
import { Team } from "./Team";
import { Forecast } from "./Forecast";
import { Burndown } from "./Burndown";
import { Import } from "./Import";
import { di, pct, STATUS_TITLE, type Overview, type Profile } from "./client";
import { Plan } from "./Plan";
import { SettingsTable } from "./SettingsTable";
import { Work } from "./Work";
import { Workflows } from "./Workflows";
import "./delivery.css";

/** In the order of the agile cycle (Help → "Agile process intelligence: the complete cycle"): requirements, then delivery (work, plan, team),
 * engineering, quality and testing, DevOps and release, production, and the agile process that feeds back; then the supporting pages. */
export const DELIVERY_TABS: [string, string][] = [["overview", "Overview"], ["requirements", "Requirements"], ["work", "Work"], ["plan", "Plan"], ["team", "Team"],
  ["engineering", "Engineering Intelligence"], ["quality", "Quality and testing"], ["devops", "DevOps and release"], ["operations", "Production and incidents"], ["agile", "Agile process"],
  ["reports", "Reports"], ["meetings", "Meetings"], ["decisions", "Decisions"], ["workflows", "Workflows"], ["finance", "Finance"], ["import", "Import"], ["settings", "Settings"]];

/** The tabs for the menu: Finance only with the right to see it; with Delivery Intelligence off only Overview (which says it is off) and Settings.
 * `on` not known yet (still loading) counts as on, so a project where it is on never loses its tabs. */
export function deliveryMenuTabs(m: { finance: boolean; on?: boolean }, project?: Pick<Workspace, "menu_off"> | null): [string, string][] {
  return DELIVERY_TABS.filter(([k]) => (k !== "finance" || m.finance) && (m.on !== false || k === "overview" || k === "settings") && showsTab(project, k));
}

/** Delivery Intelligence of one project (backend/app/delivery). */
export function DeliveryPage({ project, tab, onTab, onMeta }: { project: Workspace; tab: string; onTab: (t: string) => void; /** What the menu above needs: the Finance tab, waiting decisions, and whether Delivery Intelligence is on (off: only Overview and Settings are useful). */ onMeta?: (m: { finance: boolean; open: number; on: boolean }) => void }) {
  const { data, error, reload } = useLoad(() => di.overview(project.id), [project.id]);
  const can = useMemo(() => new Set(data?.can ?? []), [data]);
  const open = data?.decisions.open ?? 0;
  const mods = useMemo(() => new Set((data?.modules ?? []).filter((m) => m.on).map((m) => m.key)), [data]);
  const tabs = DELIVERY_TABS.filter(([k]) => (k !== "finance" || can.has("finance_view")) && showsTab(project, k));
  // a tab hidden for this project (Organisation → Menu) opens the overview instead
  useEffect(() => { if (!showsTab(project, tab)) onTab("overview"); }, [project, tab]); // eslint-disable-line react-hooks/exhaustive-deps
  const toSettings = () => onTab("settings");
  useEffect(() => { if (data) onMeta?.({ finance: can.has("finance_view"), open, on: data.on }); }, [data, can, open]); // eslint-disable-line react-hooks/exhaustive-deps
  const title = tabs.find(([k]) => k === tab)?.[1];
  return (
    <main className="main settings di">
      <header className="hero hero--delivery panel__head">
        <h1>{title && title !== "Overview" ? title : "Delivery Intelligence"}</h1>
        <p className="lede">{project.name}{data?.profile ? ` · ${data.profile.operating_model} · ${data.profile.methodology}` : ""}</p>
      </header>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {data && !data.on && tab !== "settings" ? <Off data={data} can={can} onSettings={() => onTab("settings")} />
        : data && tab === "overview" ? <OverviewTab ws={project.id} data={data} can={can} reload={reload} onTab={onTab} />
        : data && tab === "plan" ? <PlanTab>{<><Plan ws={project.id} can={can} /><div className="compact-hide"><Insights ws={project.id} tab="plan" can={can} title="Before and during the sprint: dependencies" closed /></div></>}</PlanTab>
        : data && tab === "work" ? <Work ws={project.id} can={can} onChanged={reload} onDecisions={() => onTab("decisions")} />
        : data && tab === "import" ? <Import ws={project.id} can={can} on={!!data.modules.find((m) => m.key === "spreadsheets")?.on} jira={mods.has("ticketing")} onDecisions={() => onTab("decisions")} onSettings={() => onTab("settings")} />
        : data && tab === "team" ? <><Team ws={project.id} can={can} /><Insights ws={project.id} tab="team" can={can} title="Skills and capacity" /></>
        : data && tab === "engineering" ? <Insights ws={project.id} tab="engineering" can={can} />
        : data && tab === "requirements" ? <RequirementsTab ws={project.id} project={project} can={can} insights={<Insights ws={project.id} tab="requirements" can={can} title="Ready for development" />} />
        : data && tab === "devops" ? (mods.has("release") || mods.has("cicd")
          ? <><Quality ws={project.id} can={can} mods={mods} part="release" onDecisions={() => onTab("decisions")} onConnectors={() => onTab("import")} /><Insights ws={project.id} tab="devops" can={can} title="Build, deployment, release and environment intelligence" /></>
          : <Insights ws={project.id} tab="devops" can={can} />)
        : data && tab === "agile" ? <><Insights ws={project.id} tab="agile" can={can} /><Maturity ws={project.id} can={can} /><ProcessMeasures onTab={onTab} /></>
        : data && tab === "operations" ? <Insights ws={project.id} tab="operations" can={can} />
        : data && tab === "quality" ? (mods.has("qa") || mods.has("release") || mods.has("sonarqube") ? <Quality ws={project.id} can={can} mods={mods} onDecisions={() => onTab("decisions")} onConnectors={() => onTab("import")} /> : <ModuleOff title="Quality and testing" module="qa" can={can} onSettings={toSettings} />)
        : data && tab === "meetings" ? (mods.has("meetings") ? <Meetings ws={project.id} can={can} onDecisions={() => onTab("decisions")} /> : <ModuleOff title="Meeting intelligence" module="meetings" can={can} onSettings={toSettings} />)
        : data && tab === "reports" ? <><Reports ws={project.id} can={can} mods={mods} onDecisions={() => onTab("decisions")} /></>
        : data && tab === "finance" ? (mods.has("financial") ? <Finance ws={project.id} can={can} onSettings={toSettings} /> : <ModuleOff title="Financial intelligence" module="financial" can={can} onSettings={toSettings} />)
        : data && tab === "decisions" ? <Decisions ws={project.id} can={can} onChanged={reload} />
        : data && tab === "workflows" ? <Workflows ws={project.id} can={can} onDecisions={() => onTab("decisions")} />
        : data && tab === "settings" ? <SettingsTab ws={project.id} data={data} can={can} reload={reload} /> : null}
    </main>
  );
}

/** Agile process: where the other figures of the process are, so that a retrospective can use them. */
function ProcessMeasures({ onTab }: { onTab: (t: string) => void }) {
  return (
    <section className="ins-records" aria-label="Measures of the process">
      <h2>Measures of the process</h2>
      <ul className="plain-list">
        <li><button type="button" className="link" onClick={() => onTab("engineering")}>Engineering productivity</button> <span className="muted small">cycle time, rework, review wait and build failure rate; never per person</span></li>
        <li><button type="button" className="link" onClick={() => onTab("operations")}>Production quality</button> <span className="muted small">issues per release, recurring incidents, effort on production defects, defect leakage, MTTR</span></li>
        <li><button type="button" className="link" onClick={() => onTab("devops")}>CI/CD intelligence</button> <span className="muted small">deployment frequency, lead time, change failure rate, time to restore</span></li>
        <li><button type="button" className="link" onClick={() => onTab("reports")}>Reports and trends</button> <span className="muted small">sprint, quarter and release reports, estimate trends</span></li>
      </ul>
    </section>
  );
}

/** The reusable insights of a tab (Insight.tsx), with the forms that feed them. Under a heading when they follow the tab's own content. */
/** Under a heading, the section folds: closed by default where `closed` says so (the Plan's dependencies), open elsewhere. A closed
 *  section is not drawn, so its figures are only worked out when it is opened. The choice is remembered for each tab. */
function Insights({ ws, tab, can, title, closed = false }: { ws: string; tab: string; can: Set<string>; title?: string; closed?: boolean }) {
  const [n, setN] = useState(0);
  const key = `di.insights.open.${tab}`;
  const [open, setOpen] = useState(() => { try { const v = localStorage.getItem(key); return v === null ? !closed : v === "1"; } catch { return !closed; } });
  const flip = () => setOpen((o) => { try { localStorage.setItem(key, o ? "0" : "1"); } catch { /* private mode */ } return !o; });
  const body = <InsightTab ws={ws} tab={tab} reloadKey={n} extras={extrasFor(ws, can, () => setN((x) => x + 1))} />;
  if (!title) return body;
  return <section className={`ins-records ins-fold${open ? " ins-fold--open" : ""}`} aria-label={title}>
    <h2 className="ins-fold__head"><button type="button" className="di-foldhead__btn" aria-expanded={open} aria-controls={`ins-${tab}`} onClick={flip}>{title}</button>
      {!open && <span className="muted small ins-fold__hint">Closed. Open it to see the figures.</span>}</h2>
    {open && <div id={`ins-${tab}`}>{body}</div>}
  </section>;
}

function Off({ data, can, onSettings }: { data: Overview; can: Set<string>; onSettings: () => void }) {
  const core = data.modules.find((m) => m.key === "delivery");
  return (
    <section className="panel">
      <h2>Delivery intelligence is off for this project</h2>
      <p>{core?.reason}</p>
      <p className="muted">The documentation pipeline works the same with it on or off.</p>
      {can.has("delivery_configure") ? <button type="button" className="primary" onClick={onSettings}>Open the settings to switch it on</button>
        : <p className="muted">A delivery manager or an administrator can switch it on.</p>}
    </section>
  );
}

// ------------------------------------------------------------------ overview

function OverviewTab({ ws, data, can, reload, onTab }: { ws: string; data: Overview; can: Set<string>; reload: () => Promise<unknown>; onTab: (t: string) => void }) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const total = Object.values(data.items).reduce((a, b) => a + b, 0);
  async function check() {
    setBusy(true);
    setProblem(null);
    try { await di.runAgent(ws, "data_health", { propose: true }); await reload(); } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <div className="di-grid">
      <section className="panel">
        <h2>Work</h2>
        <p className="di-big">{total} <span className="muted">items in {data.periods} period(s)</span></p>
        <ul className="plain-list">{Object.entries(data.items).map(([s, n]) => <li key={s}><span className={`di-status di-status--${s}`}>{STATUS_TITLE[s] ?? s}</span> {n}</li>)}</ul>
        <button type="button" className="link" onClick={() => onTab("work")}>Open the work</button>
      </section>
      <section className="panel">
        <h2><Term k="decision">Decisions</Term></h2>
        <p className="di-big">{data.decisions.open} <span className="muted">waiting for a person</span></p>
        <ul className="plain-list">{Object.entries(data.decisions.by_outcome).map(([o, n]) => <li key={o}>{o}: {n}</li>)}</ul>
        <button type="button" className="link" onClick={() => onTab("decisions")}>Open the register</button>
      </section>
      {data.modules.find((m) => m.key === "qa")?.on && <TestProgressCard ws={ws} onOpen={() => onTab("quality")} />}
      <Dashboard ws={ws} />
      <Burndown ws={ws} />
      <Forecast ws={ws} can={can} on={!!data.modules.find((m) => m.key === "forecasting")?.on} onDecisions={() => onTab("decisions")} />
      <section className="panel di-wide">
        <div className="di-row"><h2>Project data health</h2>
          {can.has("delivery_work") && <button type="button" disabled={busy} onClick={() => void check()}>{busy ? "Checking…" : "Check now"}</button>}</div>
        {problem && <div className="notice notice--error" role="alert">{problem}</div>}
        {!data.data_health ? <p className="muted">Not checked yet. The check reads the project's records only and uses no model.</p> : <Health ws={ws} runId={data.data_health.id} />}
      </section>
    </div>
  );
}

function Health({ ws, runId }: { ws: string; runId: string }) {
  const { data } = useLoad(() => di.agentRun(ws, runId), [runId]);
  const out = data?.output;
  if (!out) return null;
  const score = out.metrics[0];
  return (
    <div>
      <p className="di-big">{score?.value === null || score?.value === undefined ? "Insufficient data" : pct(score.value)}{" "}
        <span className={`pill ${out.data_quality.grade === "good" ? "pill--ok" : out.data_quality.grade === "unknown" ? "" : "pill--warn"}`}>{out.data_quality.grade}</span>
        <span className="pill">confidence: {out.confidence}</span></p>
      <p>{out.summary}</p>
      <p className="muted small">{out.confidence_reason} Checked {new Date(out.data_as_of ?? data!.created_at).toLocaleString()} by {data!.requested_by}.</p>
      <div className="table-wrap"><table>
        <thead><tr><th>Check</th><th>Result</th><th>How it is calculated</th></tr></thead>
        <tbody>{out.metrics.slice(1).map((m) => <tr key={m.key}><td>{m.title}</td><td>{pct(m.value)}</td><td className="muted small">{m.formula}{m.inputs.not_used ? " (no records to check, left out)" : ` · weight ${m.inputs.weight}`}</td></tr>)}</tbody>
      </table></div>
      {out.findings.length > 0 && <><h3 className="settings__h">Findings</h3>
        <ul className="di-findings">{out.findings.map((f, i) => <li key={i} className={`di-finding di-finding--${f.severity}`}>
          {f.statement}
          {f.evidence.length > 0 && <details><summary className="small">{f.evidence.length} record(s)</summary><ul className="small">{f.evidence.map((e) => <li key={e.ref}>{e.text}</li>)}</ul></details>}
        </li>)}</ul></>}
      <Notes title="Assumptions" items={out.assumptions} />
      <Notes title="Limitations" items={out.limitations} />
    </div>
  );
}

export function Notes({ title, items }: { title: string; items: string[] }) {
  return items.length ? <details className="di-notes"><summary>{title}</summary><ul className="small">{items.map((x) => <li key={x}>{x}</li>)}</ul></details> : null;
}

// ------------------------------------------------------------------ settings

const MODELS: [string, string][] = [["native", "Platform-native"], ["spreadsheet", "Spreadsheet-driven"], ["external", "External tools (Jira and others)"], ["hybrid", "Hybrid"]];
const METHODS = ["scrum", "kanban", "waterfall", "hybrid", "custom"];
const PEOPLE: [string, string][] = [["delivery_manager", "Delivery manager"], ["project_owner", "Project owner"], ["technical_lead", "Technical lead"], ["qa_lead", "QA lead"], ["release_manager", "Release manager"], ["resource_manager", "Resource manager"]];

function SettingsTab({ ws, data, can, reload }: { ws: string; data: Overview; can: Set<string>; reload: () => Promise<unknown> }) {
  const { data: cfg, error, reload: reloadCfg } = useLoad(() => di.config(ws), [ws]);
  const { data: org } = useLoad(() => di.org().catch(() => null), []);
  const change = can.has("delivery_configure");
  const set = async (key: string, value: unknown, locked: boolean) => { await di.setConfig(ws, key, value, locked); await Promise.all([reloadCfg(), reload()]); };
  return (
    <div>
      <ProfileForm ws={ws} profile={data.profile} units={org?.business_units ?? []} change={change} onSaved={reload} />
      <h2 className="settings__h">Modules</h2>
      <p className="muted">Planned modules cannot be switched on until they are built. A module also needs to be in the organisation's plan.</p>
      <ul className="di-modules">{data.modules.map((m) => <li key={m.key} className={m.on ? "on" : ""}><strong>{m.title}</strong> <span className={`pill ${m.on ? "pill--ok" : ""}`}>{m.on ? "On" : m.status === "planned" ? `Phase ${m.phase}` : "Off"}</span>
        <div className="muted small">{m.on ? m.description : m.reason}</div></li>)}</ul>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {cfg && <SettingsTable settings={cfg.settings} level="project" canChange={change} canLock={false} onSet={set} />}
    </div>
  );
}

function ProfileForm({ ws, profile, units, change, onSaved }: { ws: string; profile: Profile | null; units: { id: string; name: string }[]; change: boolean; onSaved: () => Promise<unknown> }) {
  const empty: Profile = { business_unit_id: null, operating_model: "native", methodology: "scrum", client: "", vendor: "", starts_on: null, ends_on: null, people: {} };
  const [p, setP] = useState<Profile>(profile ?? empty);
  const [note, setNote] = useState<ReactNode>(null);
  useEffect(() => { if (profile) setP(profile); }, [profile]);
  async function save(e: FormEvent) {
    e.preventDefault();
    try { await di.saveProfile(ws, p); await onSaved(); setNote("Saved."); } catch (x) { setNote(<span className="warn-text">{(x as Error).message}</span>); }
  }
  const field = (label: string, el: ReactNode) => <label className="field"><span>{label}</span>{el}</label>;
  return (
    <form className="settings__form di-profile" onSubmit={save}>
      <h2 className="settings__h">How the project is run</h2>
      <fieldset disabled={!change} className="bare di-fields">
        {field("Operating model", <select value={p.operating_model} onChange={(e) => setP({ ...p, operating_model: e.target.value })}>{MODELS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>)}
        {field("Methodology", <select value={p.methodology} onChange={(e) => setP({ ...p, methodology: e.target.value })}>{METHODS.map((k) => <option key={k}>{k}</option>)}</select>)}
        {field("Business unit", <select value={p.business_unit_id ?? ""} onChange={(e) => setP({ ...p, business_unit_id: e.target.value || null })}><option value="">None</option>{units.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select>)}
        {field("Client", <input value={p.client} onChange={(e) => setP({ ...p, client: e.target.value })} />)}
        {field("Vendor", <input value={p.vendor} onChange={(e) => setP({ ...p, vendor: e.target.value })} />)}
        {field("Starts", <input type="date" value={p.starts_on ?? ""} onChange={(e) => setP({ ...p, starts_on: e.target.value || null })} />)}
        {field("Ends", <input type="date" value={p.ends_on ?? ""} onChange={(e) => setP({ ...p, ends_on: e.target.value || null })} />)}
        {PEOPLE.map(([k, t]) => <span key={k}>{field(t, <input value={p.people[k] ?? ""} onChange={(e) => setP({ ...p, people: { ...p.people, [k]: e.target.value } })} />)}</span>)}
      </fieldset>
      {change && <div className="settings__save"><button type="submit" className="primary">Save</button> {note}</div>}
    </form>
  );
}

/** The Plan tab, with the compact view of Home (compact.tsx): explanations and the dependencies section hidden, the plan itself stays. */
function PlanTab({ children }: { children: ReactNode }) {
  const [compact, setCompact] = useCompact();
  return (
    <div className={compact ? "is-compact" : undefined}>
      <div className="compact-bar"><CompactToggle on={compact} set={setCompact} /></div>
      {children}
    </div>
  );
}
