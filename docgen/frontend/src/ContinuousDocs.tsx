import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { currentUser, docops } from "./api";
import { useLoad } from "./components/useLoad";
import { download } from "./delivery/common";
import type { DocCheck, DocCheckFull, DocFinding, DocGraph, DocImpact, DocopsOverview, DocProposal, DocTarget, EngTemplate, GraphNode, ProposalStatus, Traceability } from "./types";
import "./continuous.css";

/*
 * Continuous documentation (backend/app/docops): what changed in the code or the deployed API, which published documents it makes
 * out of date, and proposals to update them. Nothing changes until a person approves a proposal; the update run then goes through
 * steps 13 to 17 like any other run.
 */

type Tab = "proposals" | "impact" | "drift" | "contract" | "debt" | "templates" | "graph";
const TABS: [Tab, string][] = [
  ["proposals", "Update proposals"], ["impact", "Change impact"], ["drift", "Architecture drift"], ["contract", "API contracts"],
  ["debt", "Technical debt"], ["templates", "Engineering documents"], ["graph", "Knowledge graph"],
];
const SEVERITIES = ["critical", "high", "medium", "low"];
const SEV_TEXT: Record<string, string> = { critical: "Critical", high: "High", medium: "Medium", low: "Low" };
const sevClass = (s: string) => (s === "critical" || s === "high" ? "pill--bad" : s === "medium" ? "pill--warn" : "");
const Sev = ({ s }: { s: string }) => <span className={`pill dop-sev ${sevClass(s)}`}>{SEV_TEXT[s] ?? s}</span>;
const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString() : "");
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

interface Props { workspaceId: string; runId: string | null; /** Show another run in the pipeline, at a step. */ onOpenRun: (runId: string, step?: number) => void }

/** The page beside the pipeline steps. */
export function ContinuousDocs({ workspaceId, runId, onOpenRun }: Props) {
  const ov = useLoad(() => docops.overview(workspaceId), [workspaceId, runId]);
  const [tab, setTab] = useState<Tab>("proposals");
  const o = ov.data;
  const tabs = o && !o.run ? TABS.filter(([k]) => k === "templates") : TABS;
  const shown = tabs.some(([k]) => k === tab) ? tab : tabs[0][0];

  return (
    <section className="panel panel--wide dop">
      <header className="panel__head">
        <p className="panel__step">Optional, after the documents are published</p>
        <h1>Continuous documentation</h1>
        <p className="lede">Keeps the published documents in step with the code. Merged pull requests, drift from the approved design, changes of the deployed API
          and technical debt become update proposals. A person approves each one; only then are the affected documents regenerated.</p>
        <p className="small muted">Every check here follows rules; no model is used. The findings list what to look at, they do not prove a document wrong.</p>
      </header>
      {ov.error && <div className="notice notice--error" role="alert">{ov.error}</div>}
      {!o ? !ov.error && <p className="muted">Reading…</p> : <>
        {!o.run && (
          <div className="notice notice--warn small">
            <p>This needs a run whose documents are published, or at least whose code was analysed at step 11. Take a run that far first; the engineering document types below can be added at any time.</p>
          </div>
        )}
        {o.run && <p className="small muted">Based on the run <strong>{o.run.name}</strong> ({when(o.run.created_at)}).
          {o.schedule_minutes ? ` Merged pull requests are checked every ${o.schedule_minutes} minutes.` : " Automatic checks are off."}</p>}
        <Tabs tabs={tabs} value={shown} onChange={setTab} label="Continuous documentation" />
        <div role="tabpanel" id={`dop-panel-${shown}`} aria-labelledby={`dop-tab-${shown}`} className="dop-panel">
          {shown === "proposals" && <Proposals ws={workspaceId} o={o} onOpenRun={onOpenRun} onChanged={ov.reload} />}
          {shown === "impact" && <ImpactTab ws={workspaceId} o={o} onProposals={() => setTab("proposals")} onChanged={ov.reload} />}
          {(shown === "drift" || shown === "contract" || shown === "debt") && <CheckTab key={shown} kind={shown} ws={workspaceId} o={o} onProposals={() => setTab("proposals")} onChanged={ov.reload} />}
          {shown === "templates" && <Templates ws={workspaceId} o={o} />}
          {shown === "graph" && <Graph ws={workspaceId} />}
        </div>
      </>}
    </section>
  );
}

/** Tabs that the arrow keys, Home and End move between. */
function Tabs<T extends string>({ tabs, value, onChange, label }: { tabs: [T, string][]; value: T; onChange: (t: T) => void; label: string }) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const key = (e: KeyboardEvent) => {
    const i = tabs.findIndex(([k]) => k === value);
    const n = e.key === "ArrowRight" ? (i + 1) % tabs.length : e.key === "ArrowLeft" ? (i - 1 + tabs.length) % tabs.length : e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : -1;
    if (n < 0) return;
    e.preventDefault();
    onChange(tabs[n][0]);
    refs.current[tabs[n][0]]?.focus();
  };
  return (
    <div className="tabs dop-tabs" role="tablist" aria-label={label} onKeyDown={key}>
      {tabs.map(([k, t]) => (
        <button key={k} ref={(el) => { refs.current[k] = el; }} type="button" role="tab" id={`dop-tab-${k}`} aria-controls={`dop-panel-${k}`}
          aria-selected={value === k} tabIndex={value === k ? 0 : -1} onClick={() => onChange(k)}>{t}</button>
      ))}
    </div>
  );
}

function useAct() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await fn(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return { busy, error, act, setError };
}

const Err = ({ e }: { e: string | null }) => (e ? <div className="notice notice--error" role="alert">{e}</div> : null);

// ------------------------------------------------------------------------------------------------ update proposals

const FILTERS: [ProposalStatus, string][] = [["proposed", "Waiting for a decision"], ["approved", "Approved"], ["rejected", "Rejected"]];

function Proposals({ ws, o, onOpenRun, onChanged }: { ws: string; o: DocopsOverview; onOpenRun: Props["onOpenRun"]; onChanged: () => Promise<void> }) {
  const [status, setStatus] = useState<ProposalStatus>("proposed");
  const list = useLoad(() => docops.proposals(ws, status), [ws, status]);
  const { busy, error, act } = useAct();
  const [note, setNote] = useState<string | null>(null);
  const [started, setStarted] = useState<{ runId: string; title: string } | null>(null);
  const changed = async () => { await Promise.all([list.reload(), onChanged()]); };

  return (
    <>
      <p className="small">Approving starts an update run that regenerates only these documents. They are reviewed at step 15 and published at step 17 as usual.</p>
      <div className="dop-bar">
        <div className="dop-filter" role="group" aria-label="Show proposals">
          {FILTERS.map(([k, t]) => <button key={k} type="button" aria-pressed={status === k} onClick={() => setStatus(k)}>{t} <span className="muted">{o.counts[k] ?? 0}</span></button>)}
        </div>
        {o.may.decide && <button type="button" className="secondary" disabled={busy} onClick={() => act(async () => {
          const r = await docops.scan(ws); setNote(r.note || `Checked ${plural(r.checked.length, "item")}; ${plural(r.proposals, "new proposal")}.`); await changed();
        })}>{busy ? "Checking…" : "Check merged pull requests now"}</button>}
      </div>
      {note && <div className="notice small" role="status">{note}</div>}
      {started && <div className="notice notice--ok small" role="status">Approved: {started.title}. The update run regenerates the chosen documents.{" "}
        <button type="button" className="link" onClick={() => onOpenRun(started.runId, 13)}>Open the update run</button></div>}
      <Err e={error ?? list.error} />
      {!list.data ? !list.error && <p className="muted">Reading the proposals…</p>
        : list.data.proposals.length === 0 ? <p className="muted">{status === "proposed" ? "No proposal waits for a decision. Checks and merged pull requests add them here." : `No ${status} proposals.`}</p>
        : <ul className="cards">{list.data.proposals.map((p) => <ProposalCard key={p.id} ws={ws} p={p} may={o.may.decide} onOpenRun={onOpenRun} onChanged={changed}
          onStarted={(runId) => setStarted({ runId, title: p.title })} />)}</ul>}
    </>
  );
}

function ProposalCard({ ws, p, may, onOpenRun, onChanged, onStarted }: { ws: string; p: DocProposal; may: boolean; onOpenRun: Props["onOpenRun"]; onChanged: () => Promise<void>;
  onStarted: (runId: string) => void }) {
  const codes = useMemo(() => [...new Set(p.documents.map((d) => d.code))], [p.documents]);
  const [chosen, setChosen] = useState<Set<string>>(() => new Set(codes));
  const [note, setNote] = useState("");
  const [full, setFull] = useState<DocProposal | null>(null);
  const [open, setOpen] = useState(false);
  const { busy, error, act } = useAct();
  const deciding = p.status === "proposed" && may;
  const shared = codes.length < p.documents.length;
  const toggle = (c: string) => setChosen((s) => { const n = new Set(s); if (!n.delete(c)) n.add(c); return n; });
  const showImpact = () => {
    setOpen((v) => !v);
    if (!full) void act(async () => setFull(await docops.proposal(ws, p.id)));
  };
  const c = p.counts;

  return (
    <li className={`card dop-card dop-card--${p.status}`}>
      <div className="card__head">
        <p className="card__title">{p.title}</p>
        <span><span className="pill">{p.trigger_label}</span><Sev s={p.severity} /></span>
      </div>
      {p.source_ref && <p className="small muted dop-ref">{p.source_ref}</p>}
      {p.detail && <p className="small">{p.detail}</p>}
      <h3 className="dop-h">Documents</h3>
      <ul className="plain-list small dop-docs">{p.documents.map((d, i) => (
        <li key={`${d.feature_id}-${d.code}-${i}`}>
          {deciding ? <label className="check"><input type="checkbox" checked={chosen.has(d.code)} onChange={() => toggle(d.code)} /><DocLine d={d} /></label>
            : <><DocLine d={d} />{p.status === "approved" && d.chosen === false && <span className="pill">not chosen</span>}</>}
        </li>))}</ul>
      {deciding && shared && <p className="small muted">Documents are chosen by type: a type is updated for every feature listed with it.</p>}
      <p className="small muted">{[plural(c.requirements, "requirement"), plural(c.apis, "API"), plural(c.diagrams, "diagram"), plural(c.tests, "test"),
        ...(c.findings ? [plural(c.findings, "finding")] : [])].join(" · ")}</p>
      <div className="card__actions">
        <button type="button" className="link" aria-expanded={open} onClick={showImpact}>{open ? "Hide impact" : "Show impact"}</button>
        {p.update && <span className="small">Update run: {p.update.label}</span>}
        {p.update && <button type="button" className="link" onClick={() => onOpenRun(p.update!.run_id, p.update!.step ?? undefined)}>Open the update run</button>}
      </div>
      {open && (full ? <ImpactDetails impact={full.impact} /> : !error && <p className="muted small">Reading the impact…</p>)}
      {p.status !== "proposed" && (p.decided_by || p.decision_note) && (
        <p className="small muted">{p.status === "approved" ? "Approved" : "Rejected"}{p.decided_by ? ` by ${p.decided_by}` : ""} {when(p.decided_at)}{p.decision_note ? `: ${p.decision_note}` : ""}</p>
      )}
      {deciding && (
        <div className="bulk dop-decide">
          <input aria-label={`Note on ${p.title}`} placeholder="Note (needed to reject)" value={note} onChange={(e) => setNote(e.target.value)} />
          <button type="button" className="primary" disabled={busy || chosen.size === 0} onClick={() => act(async () => {
            const r = await docops.decide(ws, p.id, "approve", note.trim(), codes.filter((x) => chosen.has(x)));
            if (r.run_id) onStarted(r.run_id);
            await onChanged();
          })}>Approve and start the update</button>
          <button type="button" className="secondary" disabled={busy || note.trim().length < 5} title={note.trim().length < 5 ? "Say why, in at least 5 characters" : undefined}
            onClick={() => act(async () => { await docops.decide(ws, p.id, "reject", note.trim()); await onChanged(); })}>Reject</button>
        </div>
      )}
      <Err e={error} />
    </li>
  );
}

function DocLine({ d }: { d: DocTarget }) {
  return <span>{d.feature ? `${d.feature}: ` : ""}<strong>{d.code}</strong> {d.title}{d.reason ? <span className="muted"> — {d.reason}</span> : null}
    {d.sections?.length > 0 && <span className="muted small"> (sections: {d.sections.join(", ")})</span>}</span>;
}

// ------------------------------------------------------------------------------------------------ impact

/** Every part of an impact that has entries; a proposal made from a check carries only its findings. */
function ImpactDetails({ impact }: { impact?: Partial<DocImpact> & { findings?: DocFinding[] } }) {
  if (!impact) return <p className="muted small">No impact details were recorded.</p>;
  const i = impact;
  const parts: [string, unknown[] | undefined, (x: never) => ReactNode][] = [
    ["Changed files", i.files, (f: DocImpact["files"][number]) => <><code>{f.path}</code> <span className="pill">{f.status}</span> <span className="pill">{f.kind}</span>
      {f.used ? <span className="pill pill--warn">used by the documents</span> : <span className="muted">not used by the documents</span>}{f.features?.length ? <span className="muted"> · {f.features.join(", ")}</span> : null}</>],
    ["APIs", i.apis, (a: DocImpact["apis"][number]) => <><code>{a.api}</code> <Change c={a.change} /> <span className="muted">{a.file}{a.feature ? ` · ${a.feature}` : ""}</span></>],
    ["Data models", i.data_models, (a: DocImpact["data_models"][number]) => <><code>{a.name}</code> <Change c={a.change} /> <span className="muted">{a.file}{a.feature ? ` · ${a.feature}` : ""}</span></>],
    ["Calls to other services", i.calls, (a: DocImpact["calls"][number]) => <><code>{a.call}</code> <Change c={a.change} /> <span className="muted">{a.file}{a.feature ? ` · ${a.feature}` : ""}</span></>],
    ["Requirements", i.requirements, (r: DocImpact["requirements"][number]) => <><strong>{r.req_id}</strong> {r.statement}{r.feature ? <span className="muted"> · {r.feature}</span> : null}</>],
    ["Diagrams", i.diagrams, (d: DocImpact["diagrams"][number]) => <>{d.feature ? `${d.feature}: ` : ""}<strong>{d.title}</strong> <span className="muted">— {d.why}</span></>],
    ["Tests", i.tests, (t: DocImpact["tests"][number]) => <><strong>{t.key}</strong> {t.title} <span className="muted">— {t.why} ({t.source})</span></>],
    ["Components", i.components, (c: DocImpact["components"][number]) => <><strong>{c.name}</strong> <span className="pill">{c.kind}</span> <span className="muted">— {c.why}</span></>],
    ["Documents", i.documents, (d: DocTarget) => <DocLine d={d} />],
  ];
  const shown = parts.filter(([, l]) => l && l.length > 0);
  return (
    <div className="dop-impact">
      {i.findings && i.findings.length > 0 && <Findings list={i.findings} />}
      {shown.map(([t, l, row]) => (
        <section key={t}><h4>{t} <span className="muted small">{l!.length}</span></h4>
          <ul className="plain-list small">{l!.map((x, n) => <li key={n}>{row(x as never)}</li>)}</ul></section>
      ))}
      {i.untouched && i.untouched.length > 0 && <p className="small muted">Not used by any document: {i.untouched.join(", ")}</p>}
      {shown.length === 0 && !i.findings?.length && <p className="muted small">Nothing in the documents depends on this change.</p>}
    </div>
  );
}

const Change = ({ c }: { c: string }) => <span className={`pill ${c === "removed" ? "pill--bad" : c === "added" ? "pill--ok" : "pill--warn"}`}>{c}</span>;

function ImpactTab({ ws, o, onProposals, onChanged }: { ws: string; o: DocopsOverview; onProposals: () => void; onChanged: () => Promise<void> }) {
  const [repo, setRepo] = useState(o.repos[0] ?? "");
  const [pr, setPr] = useState("");
  const [paths, setPaths] = useState("");
  const [ref, setRef] = useState("");
  const [res, setRes] = useState<{ impact: DocImpact; proposal: DocProposal | null } | null>(null);
  const { busy, error, act, setError } = useAct();
  const number = pr.trim() ? Number(pr.trim()) : undefined;
  const files = paths.split("\n").map((l) => l.trim()).filter(Boolean).map((l) =>
    l.startsWith("+") ? { path: l.slice(1).trim(), status: "added" } : l.startsWith("-") ? { path: l.slice(1).trim(), status: "removed" } : { path: l, status: "modified" });
  const ready = !!repo && ((number !== undefined && Number.isInteger(number) && number > 0) || files.length > 0);
  const go = (propose: boolean) => act(async () => {
    if (!ready) return setError("Choose a repository and give a pull request number or at least one file.");
    const r = await docops.impact(ws, { repo, propose, ...(number ? { number } : { files }), ...(ref.trim() ? { ref: ref.trim() } : {}) });
    setRes({ impact: r.impact, proposal: r.proposal });
    if (r.proposal) await onChanged();
  });

  if (o.repos.length === 0) return <p className="muted">No repository was analysed in this run, so there is nothing to compare a change with. Add repositories at step 11.</p>;
  return (
    <>
      <p className="small">Which documents, APIs, diagrams, requirements and tests a change touches. Give a pull request, or list the changed files.</p>
      <div className="dop-form">
        <div className="field"><label htmlFor="dop-repo">Repository</label>
          <select id="dop-repo" value={repo} onChange={(e) => setRepo(e.target.value)}>{o.repos.map((r) => <option key={r}>{r}</option>)}</select></div>
        <div className="field"><label htmlFor="dop-pr">Pull request number</label>
          <input id="dop-pr" type="text" inputMode="numeric" value={pr} onChange={(e) => setPr(e.target.value.replace(/[^0-9]/g, ""))} placeholder="For example 42" /></div>
        <div className="field wide"><label htmlFor="dop-files">Or the changed files, one per line</label>
          <textarea id="dop-files" rows={5} value={paths} disabled={!!pr.trim()} onChange={(e) => setPaths(e.target.value)} placeholder={"src/routes/events.js\n+src/routes/archive.js"} />
          <p className="field__hint">Start a line with + for a new file or - for a removed one.</p></div>
        <div className="field"><label htmlFor="dop-ref">Branch or commit (optional)</label>
          <input id="dop-ref" type="text" value={ref} onChange={(e) => setRef(e.target.value)} placeholder="The branch of the run" /></div>
      </div>
      <div className="actions">
        <button type="button" className="primary" disabled={busy || !ready} onClick={() => go(false)}>{busy ? "Analysing…" : "Analyse"}</button>
        {o.may.check && <button type="button" className="secondary" disabled={busy || !ready} onClick={() => go(true)}>Create a proposal</button>}
      </div>
      <Err e={error} />
      {res && (
        <section className="block">
          <div className="card__head"><h2>Impact</h2><Sev s={res.impact.severity} /></div>
          <p>{res.impact.summary}</p>
          {res.proposal && <p className="notice notice--ok small">A proposal was created: {res.proposal.title}. <button type="button" className="link" onClick={onProposals}>See the update proposals</button></p>}
          {res.impact.features?.length > 0 && <p className="small">Features: {res.impact.features.map((f) => `${f.label}${f.jira_key ? ` (${f.jira_key})` : ""}`).join(", ")}</p>}
          <ImpactDetails impact={res.impact} />
        </section>
      )}
    </>
  );
}

// ------------------------------------------------------------------------------------------------ checks

const CHECK_INTRO: Record<"drift" | "contract" | "debt", string> = {
  drift: "Compares the code of the branch heads with the approved HLD and LLD: new or removed endpoints, data models and calls between services that the design does not show.",
  contract: "Compares a deployed API, or a specification you give, with the approved API documentation: operations added, removed or changed.",
  debt: "Lists deprecated APIs, old libraries and weaknesses of the architecture found in the analysed code. The report is the technical debt register.",
};
const CHECK_NOUN: Record<"drift" | "contract" | "debt", string> = { drift: "Check for drift", contract: "Check the contract", debt: "Find technical debt" };

function CheckTab({ kind, ws, o, onProposals, onChanged }: { kind: "drift" | "contract" | "debt"; ws: string; o: DocopsOverview; onProposals: () => void; onChanged: () => Promise<void> }) {
  const history = useLoad(() => docops.checks(ws, kind), [ws, kind]);
  const last = o.last_checks[kind] ?? null;
  const [shownId, setShownId] = useState<string | null>(last?.id ?? null);
  const [shown, setShown] = useState<DocCheckFull | null>(null);
  const [made, setMade] = useState<DocProposal | null>(null);
  const [env, setEnv] = useState("");
  const [url, setUrl] = useState("");
  const [spec, setSpec] = useState("");
  const [specName, setSpecName] = useState("");
  const { busy, error, act } = useAct();

  useEffect(() => {
    if (!shownId) return setShown(null);
    if (shown?.id === shownId) return;
    let live = true;
    docops.check(ws, shownId).then((c) => { if (live) setShown(c); }).catch(() => undefined);
    return () => { live = false; };
  }, [ws, shownId]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = () => act(async () => {
    const body = kind === "contract" ? { ...(env ? { environment: env } : {}), ...(url.trim() ? { url: url.trim() } : {}), ...(spec ? { spec } : {}) } : {};
    const r = await docops.runCheck(ws, kind, body);
    setShown(r.check); setShownId(r.check.id); setMade(r.proposal);
    await Promise.all([history.reload(), onChanged()]);
  });
  const readFile = async (f: File | undefined) => { if (!f) return; setSpec(await f.text()); setSpecName(f.name); };

  return (
    <>
      <p className="small">{CHECK_INTRO[kind]} Findings that make a document out of date become one update proposal.</p>
      {kind === "contract" && (
        <div className="dop-form">
          {o.environments.length > 0 && <div className="field"><label htmlFor="dop-env">Environment</label>
            <select id="dop-env" value={env} onChange={(e) => setEnv(e.target.value)}><option value="">None</option>
              {o.environments.map((e) => <option key={e.name} value={e.name}>{e.name} ({e.kind}){e.url ? ` · ${e.url}` : ""}</option>)}</select></div>}
          <div className="field"><label htmlFor="dop-url">Or the address of its OpenAPI or Swagger file</label>
            <input id="dop-url" type="text" inputMode="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…/openapi.json" /></div>
          <div className="field wide"><label htmlFor="dop-spec">Or paste the specification (JSON or YAML)</label>
            <textarea id="dop-spec" rows={5} value={spec} onChange={(e) => { setSpec(e.target.value); setSpecName(""); }} />
            <p className="field__hint"><label className="dop-upload">Upload a file <input type="file" accept=".json,.yaml,.yml,.txt" onChange={(e) => void readFile(e.target.files?.[0])} /></label>
              {specName && <span> {specName}</span>}</p></div>
        </div>
      )}
      <div className="actions">
        {o.may.check ? <button type="button" className="primary" disabled={busy || (kind === "contract" && !env && !url.trim() && !spec.trim())} onClick={run}>{busy ? "Checking…" : CHECK_NOUN[kind]}</button>
          : <p className="small muted">Running a check needs a role that may work on the project.</p>}
      </div>
      <Err e={error ?? history.error} />
      {made && <p className="notice notice--ok small">An update proposal was created: {made.title}. <button type="button" className="link" onClick={onProposals}>See the update proposals</button></p>}
      {shown ? <CheckResult ws={ws} c={shown} onProposals={onProposals} /> : !last && <p className="muted">Not checked yet.</p>}
      {history.data && history.data.checks.length > 0 && (
        <details className="block"><summary>Earlier checks ({history.data.checks.length})</summary>
          <ul className="plain-list small">{history.data.checks.map((c) => (
            <li key={c.id}><button type="button" className="link" aria-current={c.id === shownId ? "true" : undefined} onClick={() => setShownId(c.id)}>{when(c.created_at)}</button>
              <CheckStatus c={c} /> <span className="muted">{c.target}</span> <span>{c.summary}</span></li>))}</ul>
        </details>
      )}
    </>
  );
}

const CheckStatus = ({ c }: { c: Pick<DocCheck, "status"> }) => <span className={`pill ${c.status === "ok" ? "pill--ok" : c.status === "failed" ? "pill--bad" : "pill--warn"}`}>{c.status === "ok" ? "No findings" : c.status === "failed" ? "Failed" : "Findings"}</span>;

function CheckResult({ ws, c, onProposals }: { ws: string; c: DocCheckFull; onProposals: () => void }) {
  const { error, act } = useAct();
  const stats = Object.entries(c.result?.stats ?? {});
  return (
    <section className="block dop-result">
      <div className="card__head"><h2>Check of {when(c.created_at)}</h2><CheckStatus c={c} /></div>
      <p className="small muted">{c.target}{c.created_by ? ` · ${c.created_by}` : ""}</p>
      <p>{c.summary}</p>
      {stats.length > 0 && <div className="dop-stats">{stats.map(([k, v]) => <div key={k} className="dop-stat"><strong>{v}</strong><span>{k.replace(/_/g, " ")}</span></div>)}</div>}
      <p className="small">
        <button type="button" className="link" onClick={() => act(() => download(docops.reportUrl(ws, c.id), `${c.kind}-check-${c.created_at.slice(0, 10)}.md`, currentUser()))}>Download report</button>
        {c.proposal_id && <> · <button type="button" className="link" onClick={onProposals}>See its update proposal</button></>}
      </p>
      <Err e={error} />
      {c.result?.findings && c.result.findings.length > 0 && <Findings list={c.result.findings} />}
    </section>
  );
}

function Findings({ list }: { list: DocFinding[] }) {
  const groups = [...SEVERITIES, ...new Set(list.map((f) => f.severity).filter((s) => !SEVERITIES.includes(s)))].map((s) => [s, list.filter((f) => f.severity === s)] as const).filter(([, l]) => l.length);
  return <>{groups.map(([s, l]) => (
    <section key={s} className="dop-sevgroup">
      <h3 className="dop-h"><Sev s={s} /> {plural(l.length, "finding")}</h3>
      <ul className="cards">{l.map((f) => (
        <li key={f.id} className={`card dop-finding dop-finding--${s}`}>
          <p className="card__title">{f.title}</p>
          {f.feature && <p className="small muted">{f.feature}</p>}
          <p className="small">{f.detail}</p>
          {f.documents.length > 0 && <><p className="small dop-h">Makes out of date:</p><ul className="plain-list small">{f.documents.map((d, i) => <li key={i}><DocLine d={d} /></li>)}</ul></>}
        </li>))}</ul>
    </section>
  ))}</>;
}

// ------------------------------------------------------------------------------------------------ engineering documents

const GROUPS: [string, string][] = [["test", "Test"], ["security", "Security"], ["release", "Release"], ["operations", "Operations"], ["debt", "Technical debt"]];
const PACKS: ["traceability" | "release-notes" | "operations" | "tech-debt", string, string][] = [
  ["traceability", "Traceability matrix", "Requirements, stories, APIs, tests and the documents that describe them."],
  ["release-notes", "Release notes", "Merged pull requests, deployments and the documents they changed."],
  ["operations", "Operations pack", "Environments, deployments, incidents and the services they touch."],
  ["tech-debt", "Technical debt register", "From the latest technical debt check."],
];

function Templates({ ws, o }: { ws: string; o: DocopsOverview }) {
  const t = useLoad(() => docops.templates(ws), [ws]);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [note, setNote] = useState<string | null>(null);
  const { busy, error, act } = useAct();
  const list = t.data?.templates ?? [];
  const toggle = (k: string) => setSel((s) => { const n = new Set(s); if (!n.delete(k)) n.add(k); return n; });
  const groups = [...GROUPS, ...[...new Set(list.map((x) => x.group))].filter((g) => !GROUPS.some(([k]) => k === g)).map((g) => [g, g] as [string, string])];
  const debt = o.last_checks.debt;

  return (
    <>
      <p className="small">Document types for testing, security, release and operations. Adding one makes it a document type of the project; it is then written like the others.</p>
      <Err e={error ?? t.error} />
      {note && <div className="notice notice--ok small" role="status">{note}</div>}
      {!t.data ? !t.error && <p className="muted">Reading the templates…</p> : groups.map(([g, title]) => {
        const items = list.filter((x) => x.group === g);
        return items.length > 0 && (
          <section key={g} className="block dop-tgroup"><h2>{title}</h2>
            <ul className="cards">{items.map((x) => <TemplateCard key={x.key} x={x} may={o.may.templates} checked={sel.has(x.key)} onToggle={() => toggle(x.key)} />)}</ul>
          </section>
        );
      })}
      {o.may.templates && list.some((x) => !x.added) && (
        <div className="bulk block">
          <span className="small">{sel.size} selected</span>
          <button type="button" className="primary" disabled={busy || sel.size === 0} onClick={() => act(async () => {
            const r = await docops.addTemplates(ws, [...sel]);
            setNote(`Added: ${r.added.map((a) => `${a.code} ${a.title}`).join(", ")}.`); setSel(new Set()); await t.reload();
          })}>Add to the project's document types</button>
        </div>
      )}
      <section className="block">
        <h2>Generated from data</h2>
        <p className="small muted">Built from the records of the project and the run without a model. Download them as Markdown.</p>
        <ul className="plain-list">{PACKS.map(([k, title, d]) => (
          <li key={k}><button type="button" className="link" onClick={() => act(() => download(docops.packUrl(ws, k), `${k}.md`, currentUser()))}>{title}</button> <span className="small muted">{d}</span></li>))}
          {debt && <li><button type="button" className="link" onClick={() => act(() => download(docops.reportUrl(ws, debt.id), `tech-debt-check-${debt.created_at.slice(0, 10)}.md`, currentUser()))}>Latest technical debt check</button>
            <span className="small muted">{when(debt.created_at)}: {debt.summary}</span></li>}
        </ul>
      </section>
    </>
  );
}

function TemplateCard({ x, may, checked, onToggle }: { x: EngTemplate; may: boolean; checked: boolean; onToggle: () => void }) {
  return (
    <li className="card">
      <div className="card__head">
        {may && !x.added ? <label className="check card__title"><input type="checkbox" checked={checked} onChange={onToggle} /><span>{x.title}</span></label> : <p className="card__title">{x.title}</p>}
        {x.added && <span className="pill pill--ok">Added as {x.code}</span>}
      </div>
      <p className="small">{x.description}</p>
      {x.needs_code && <p className="small muted">Needs analysed code (step 11).</p>}
      {x.added && <p className="small">Choose it at step 5 of a run or in an update run.</p>}
      {x.sections.length > 0 && <details className="small"><summary>Sections ({x.sections.length})</summary>
        <ol className="dop-sections">{x.sections.map((s) => <li key={s.title}><strong>{s.title}</strong>{s.guidance ? <span className="muted"> — {s.guidance}</span> : null}</li>)}</ol></details>}
    </li>
  );
}

// ------------------------------------------------------------------------------------------------ knowledge graph

const COLUMNS: string[][] = [["story"], ["requirement"], ["feature"], ["api"], ["data_model"], ["repository", "service", "datastore"], ["test"], ["document"], ["pull_request", "proposal"]];
const TYPE_TEXT: Record<string, string> = {
  story: "Story", requirement: "Requirement", feature: "Feature", api: "API", data_model: "Data model", repository: "Repository", service: "Service",
  datastore: "Data store", test: "Test", document: "Document", pull_request: "Pull request", proposal: "Proposal",
};
const TYPE_COLOUR: Record<string, string> = {
  story: "#7c3aed", requirement: "#2563eb", feature: "#0d8f80", api: "#d97706", data_model: "#b45309", repository: "#475569", service: "#0891b2",
  datastore: "#64748b", test: "#16a34a", document: "#1e3a8a", pull_request: "#db2777", proposal: "#dc2626",
};
const typeText = (t: string) => TYPE_TEXT[t] ?? t.replace(/_/g, " ");
const colour = (t: string) => TYPE_COLOUR[t] ?? "#6b7280";
const NODE_W = 168, NODE_H = 26, GAP_X = 56, GAP_Y = 8, TOP = 34, LEFT = 8;
const short = (s: string, n = 22) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);

function Graph({ ws }: { ws: string }) {
  const whole = useLoad(() => docops.graph(ws), [ws]);
  const [focus, setFocus] = useState<string | null>(null);
  const [part, setPart] = useState<DocGraph | null>(null);
  const [off, setOff] = useState<Set<string>>(new Set());
  const [q, setQ] = useState("");
  const { error, act } = useAct();
  const g = focus ? part : whole.data;

  const pick = (id: string | null) => {
    setFocus(id);
    if (!id) return setPart(null);
    void act(async () => setPart(await docops.graph(ws, { focus: id, depth: 2 })));
  };
  const types = useMemo(() => Object.keys(whole.data?.counts ?? {}).sort((a, b) => order(a) - order(b)), [whole.data]);

  return (
    <>
      <p className="small">How requirements, stories, APIs, repositories, services, tests and documents of the run connect. Choose a node to see what it is connected to.</p>
      <Err e={error ?? whole.error} />
      {!whole.data ? !whole.error && <p className="muted">Reading the graph…</p> : whole.data.nodes.length === 0 ? <p className="muted">The graph is empty: the run has no analysed features yet.</p> : <>
        <div className="dop-gtools">
          <input type="search" aria-label="Search the graph" placeholder="Search a node…" value={q} onChange={(e) => setQ(e.target.value)} />
          <fieldset className="dop-types"><legend className="small">Show</legend>
            {types.map((t) => (
              <label key={t} className="check dop-type"><input type="checkbox" checked={!off.has(t)} onChange={() => setOff((s) => { const n = new Set(s); if (!n.delete(t)) n.add(t); return n; })} />
                <span className="dop-swatch" style={{ background: colour(t) }} aria-hidden="true" />{typeText(t)} <span className="muted">{whole.data!.counts[t]}</span></label>))}
          </fieldset>
        </div>
        {focus && <p className="small">Showing what is within two steps of <strong>{whole.data.nodes.find((n) => n.id === focus)?.label ?? part?.nodes.find((n) => n.id === focus)?.label ?? focus}</strong>.{" "}
          <button type="button" className="link" onClick={() => pick(null)}>Show the whole graph</button></p>}
        {g ? <GraphView g={g} off={off} q={q} focus={focus} onPick={pick} /> : <p className="muted">Reading…</p>}
      </>}
      <Matrix ws={ws} />
    </>
  );
}

const order = (t: string) => { const i = COLUMNS.findIndex((c) => c.includes(t)); return i < 0 ? COLUMNS.length : i; };

function GraphView({ g, off, q, focus, onPick }: { g: DocGraph; off: Set<string>; q: string; focus: string | null; onPick: (id: string) => void }) {
  const nodes = g.nodes.filter((n) => !off.has(n.type) || n.id === focus);
  const ids = new Set(nodes.map((n) => n.id));
  const edges = g.edges.filter((e) => ids.has(e.from) && ids.has(e.to));
  const needle = q.trim().toLowerCase();
  const hit = (n: GraphNode) => !needle || n.label.toLowerCase().includes(needle) || n.id.toLowerCase().includes(needle) || (n.ref ?? "").toLowerCase().includes(needle);

  // columns left to right in the order of COLUMNS; types the layout does not know go last
  const cols = new Map<number, GraphNode[]>();
  for (const n of nodes) { const c = order(n.type); cols.set(c, [...(cols.get(c) ?? []), n]); }
  const used = [...cols.keys()].sort((a, b) => a - b);
  const pos = new Map<string, { x: number; y: number }>();
  used.forEach((c, ci) => {
    cols.get(c)!.sort((a, b) => a.type.localeCompare(b.type) || a.label.localeCompare(b.label)).forEach((n, ri) => pos.set(n.id, { x: LEFT + ci * (NODE_W + GAP_X), y: TOP + ri * (NODE_H + GAP_Y) }));
  });
  const width = LEFT * 2 + used.length * NODE_W + Math.max(0, used.length - 1) * GAP_X;
  const height = TOP + Math.max(1, ...used.map((c) => cols.get(c)!.length)) * (NODE_H + GAP_Y) + 8;
  const near = focus ? new Set(edges.filter((e) => e.from === focus || e.to === focus).flatMap((e) => [e.from, e.to])) : null;
  const byId = new Map(g.nodes.map((n) => [n.id, n]));
  const links = focus ? edges.filter((e) => e.from === focus || e.to === focus).map((e) => ({ kind: e.kind, out: e.from === focus, n: byId.get(e.from === focus ? e.to : e.from)! })).filter((l) => l.n) : [];
  const matches = needle ? nodes.filter(hit).slice(0, 30) : [];

  return (
    <div className="dop-graph">
      <div className="dop-graph__box" tabIndex={0} aria-label="Knowledge graph; scroll to see all of it">
        <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="group" aria-label={`Knowledge graph: ${nodes.length} nodes, ${edges.length} connections`}>
          {used.map((c, ci) => <text key={c} x={LEFT + ci * (NODE_W + GAP_X)} y={16} className="dop-g__col">{(COLUMNS[c] ?? [...new Set(cols.get(c)!.map((n) => n.type))]).filter((t) => cols.get(c)!.some((n) => n.type === t)).map(typeText).join(", ")}</text>)}
          <g className="dop-g__edges">{edges.map((e, i) => {
            const a = pos.get(e.from)!, b = pos.get(e.to)!;
            const [l, r] = a.x <= b.x ? [a, b] : [b, a];
            const x1 = l.x + NODE_W, y1 = l.y + NODE_H / 2, x2 = r.x, y2 = r.y + NODE_H / 2;
            const same = l.x === r.x;
            const d = same ? `M${l.x + NODE_W} ${y1} C${l.x + NODE_W + 30} ${y1} ${l.x + NODE_W + 30} ${y2} ${l.x + NODE_W} ${y2}` : `M${x1} ${y1} C${x1 + GAP_X / 2} ${y1} ${x2 - GAP_X / 2} ${y2} ${x2} ${y2}`;
            const lit = focus && (e.from === focus || e.to === focus);
            return <path key={i} d={d} className={lit ? "dop-g__edge dop-g__edge--lit" : "dop-g__edge"}><title>{`${byId.get(e.from)?.label ?? e.from} ${e.kind} ${byId.get(e.to)?.label ?? e.to}`}</title></path>;
          })}</g>
          {nodes.map((n) => {
            const p = pos.get(n.id)!;
            const dim = (needle && !hit(n)) || (near && !near.has(n.id));
            return (
              <g key={n.id} transform={`translate(${p.x} ${p.y})`} className={`dop-g__node${dim ? " dop-g__node--dim" : ""}${n.id === focus ? " dop-g__node--focus" : ""}`}
                role="button" tabIndex={0} aria-label={`${typeText(n.type)}: ${n.label}`} onClick={() => onPick(n.id)}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(n.id); } }}>
                <title>{`${typeText(n.type)}: ${n.label}${n.ref ? ` (${n.ref})` : ""}`}</title>
                <rect width={NODE_W} height={NODE_H} rx={5} className="dop-g__box" style={{ stroke: colour(n.type) }} />
                <rect width={5} height={NODE_H} rx={2} style={{ fill: colour(n.type) }} />
                <text x={11} y={NODE_H / 2 + 4} className="dop-g__label">{short(n.label)}</text>
              </g>
            );
          })}
        </svg>
      </div>
      <aside className="dop-graph__side">
        <h3 className="dop-h">Legend</h3>
        <ul className="dop-legend small">{[...new Set(nodes.map((n) => n.type))].sort((a, b) => order(a) - order(b)).map((t) =>
          <li key={t}><span className="dop-swatch" style={{ background: colour(t) }} aria-hidden="true" />{typeText(t)}</li>)}</ul>
        {needle && <><h3 className="dop-h">Found {matches.length}{matches.length === 30 ? "+" : ""}</h3>
          <ul className="plain-list small">{matches.map((n) => <li key={n.id}><button type="button" className="link" onClick={() => onPick(n.id)}>{n.label}</button> <span className="muted">{typeText(n.type)}</span></li>)}</ul></>}
        {focus && <><h3 className="dop-h">Connections ({links.length})</h3>
          {links.length === 0 ? <p className="small muted">None among the types shown.</p> :
            <ul className="plain-list small">{links.map((l, i) => <li key={i}><span className="muted">{l.out ? l.kind : `${l.kind} (from)`}</span>
              <button type="button" className="link" onClick={() => onPick(l.n.id)}>{l.n.label}</button> <span className="muted">{typeText(l.n.type)}</span></li>)}</ul>}</>}
      </aside>
    </div>
  );
}

function Matrix({ ws }: { ws: string }) {
  const t = useLoad<Traceability>(() => docops.traceability(ws), [ws]);
  const { error, act } = useAct();
  const cols = (t.data?.columns ?? []).map((c, i) => (typeof c === "string" ? { key: c, title: c, i } : { key: c.key, title: c.title ?? c.label ?? c.key, i }));
  const cell = (row: Traceability["rows"][number], c: { key: string; i: number }) => {
    const v = Array.isArray(row) ? row[c.i] : row[c.key];
    if (v == null || v === "") return <span className="muted">–</span>;
    if (typeof v === "boolean") return v ? "Yes" : <span className="pill pill--warn">No</span>;
    if (Array.isArray(v)) return /flag/i.test(c.key) ? v.map((x) => <span key={String(x)} className="pill pill--warn">{String(x)}</span>) : v.map(String).join(", ");
    if (typeof v === "object") return JSON.stringify(v);
    return String(v);
  };
  return (
    <section className="block">
      <div className="card__head"><h2>Traceability matrix</h2>
        <button type="button" className="link" onClick={() => act(() => download(docops.traceabilityUrl(ws), "traceability.md", currentUser()))}>Download (Markdown)</button></div>
      <Err e={error ?? t.error} />
      {!t.data ? !t.error && <p className="muted">Reading…</p> : t.data.rows.length === 0 ? <p className="muted">No requirement to trace yet.</p> : (
        <div className="table-wrap"><table className="small dop-matrix">
          <thead><tr>{cols.map((c) => <th key={c.key} scope="col">{c.title.replace(/_/g, " ")}</th>)}</tr></thead>
          <tbody>{t.data.rows.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c.key}>{cell(r, c)}</td>)}</tr>)}</tbody>
        </table></div>
      )}
    </section>
  );
}

