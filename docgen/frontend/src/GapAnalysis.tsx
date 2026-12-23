import { useCallback, useEffect, useId, useRef, useState } from "react";
import { api } from "./api";
import { DocumentPreview } from "./components/DocumentPreview";
import { ExpandAll } from "./components/ExpandAll";
import { AddRepo, RepoRow } from "./components/RepoChoice";
import { GapActions } from "./components/GapActions";
import { SnippetPeek } from "./components/SnippetPeek";
import { useTask } from "./components/useTask";
import { useLoad } from "./components/useLoad";
import type { GapFeature, GapLive, GapOverview, GapResult, ModelInfo, Repo } from "./types";

type Cls = GapResult["classification"];
const CLASS_TEXT: Record<Cls, string> = {
  implemented: "Implemented", partial: "Partly implemented", not_found: "Not found in code", cannot_verify: "Cannot verify", unchecked: "Not checked yet",
};
const effective = (g: GapResult) => (g.override?.classification as Cls | undefined) ?? g.classification;
const PAGE = 100;

/** "about 2 h 10 min"; precise enough for a decision to start or not. */
function duration(s: number): string {
  if (s < 90) return "about a minute";
  const min = Math.round(s / 60);
  return min < 60 ? `about ${min} min` : `about ${Math.floor(min / 60)} h${min % 60 ? ` ${min % 60} min` : ""}`;
}

/** The optional comparison of requirements with code. Each feature is checked only when someone starts it. */
export function GapAnalysis({ runId, workspaceId, onGoto, onChanged, onManual, onTickets }: { /** Where the ticketing tool is chosen. */ onTickets: () => void; runId: string; workspaceId: string; onGoto: (n: number) => void; /** Where Playwright is set up. */ onManual: () => void;
  onChanged: () => Promise<void> }) {
  const { data, error, reload } = useLoad(() => api.gap(runId), [runId]);
  const [live, setLive] = useState<Record<string, GapLive>>({});
  const [open, setOpen] = useState<Set<string>>(new Set());
  const repos = useLoad(() => api.repositories(workspaceId), [workspaceId]);
  const task = useTask(workspaceId, "gap_analysis");
  const [peek, setPeek] = useState<{ id: string; quote?: string } | null>(null);

  const feats = (data?.features ?? []).map((f) => ({ ...f, ...(live[f.feature_id] ?? {}) }));
  const running = feats.some((f) => f.status === "running");
  // results arrive with every answer of the model: look at the progress often, and load the counts when it moved
  const seen = useRef("");
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(async () => {
      try {
        const { features } = await api.gapProgress(runId);
        const key = JSON.stringify(Object.entries(features).map(([k, v]) => [k, v.status, v.progress?.phase, v.progress?.calls_done]));
        if (key !== seen.current) { seen.current = key; await reload(); }
        setLive(features);
      } catch { /* the next look tries again */ }
    }, 3000);
    return () => window.clearInterval(id);
  }, [running, runId, reload]);
  const changed = useCallback(async () => { setLive({}); await reload(); }, [reload]);

  return (
    <section className="panel">
      <header className="panel__head">
        <p className="panel__step">Optional, any time after step 10</p>
        <h1>GAP analysis</h1>
        <p className="lede">Is what the requirements ask for in the code? Choose the repositories and branches of a feature and generate its GAP analysis.
          The result becomes the Implementation column of the feature's SDD, as a new draft, or goes into the SDD when that is written later. No step waits for this. You choose each time whether Playwright also opens the running portal.</p>
        <p className="small muted">The model compares each requirement with the five parts of the code that share the most words with it, not with all the code.
          “Implemented” and “partly implemented” quote a line that exists, but the model can still misread it. Use the results as a list to check, not as proof.</p>
      </header>
      {(error || repos.error) && <div className="notice notice--error" role="alert">{error ?? repos.error}</div>}
      {data && !data.available && (
        <div className="notice notice--warn small">
          <p>The requirements are what the code is compared with, so approve them in step 10 first. No later step is needed.</p>
          <button type="button" className="secondary" onClick={() => onGoto(10)}>Open step 10</button>
        </div>
      )}
      {data && feats.length === 0 && <p className="muted">There are no approved requirements in this run yet.</p>}
      {feats.length > 0 && (
        <div className="list-head">
          <h2>Features <span className="muted small">{feats.length}</span></h2>
          <ExpandAll ids={feats.map((f) => f.feature_id)} isOpen={(id) => open.has(id)} setAll={(v) => setOpen(new Set(v ? feats.map((f) => f.feature_id) : []))} />
        </div>
      )}
      {data && feats.map((f) => (
        <details key={f.feature_id} className="accordion" open={open.has(f.feature_id)}>
          <summary onClick={(e) => { e.preventDefault(); setOpen((s) => { const n = new Set(s); if (!n.delete(f.feature_id)) n.add(f.feature_id); return n; }); }}>
            <span className="accordion__title">{f.label}</span>
            <span className="muted small">{headline(f)}</span>
          </summary>
          {open.has(f.feature_id) && <Feature f={f} data={data} runId={runId} workspaceId={workspaceId} repos={repos.data} reloadRepos={repos.reload} models={task.models} automatic={task.automatic}
            changed={changed} onPeek={setPeek} onGoto={onGoto} onRunChanged={onChanged} onManual={onManual} onTickets={onTickets} />}
        </details>
      ))}
      {peek && <SnippetPeek runId={runId} {...peek} onClose={() => setPeek(null)} />}
    </section>
  );
}

function headline(f: GapFeature): string {
  if (f.status === "running" && f.progress?.phase === "reading") return "Reading the code";
  if (!f.has_code) return `${f.requirements} requirements. Choose a repository and branch.`;
  if (f.status === "running") return `Checking: ${f.progress?.done ?? 0} of ${f.progress?.total ?? 0} requirements`;
  if (!f.checked_by_model) return `${f.requirements} requirements. ${f.status === "none" ? "Not generated yet." : f.status === "failed" ? "The last attempt failed." : "Compared by words only."}`;
  return (["implemented", "partial", "not_found", "cannot_verify", "unchecked"] as Cls[]).filter((k) => f.counts[k])
    .map((k) => `${f.counts[k]} ${CLASS_TEXT[k].toLowerCase()}`).concat(f.actions.dismissed ? [`${f.actions.dismissed} dismissed`] : []).join(", ");
}

type Start = { playwright?: boolean; repositories?: { id: string; branch: string }[]; words?: string[]; limit?: number; requirements?: string[]; model?: string | null };

function Feature({ f, data, runId, workspaceId, repos, reloadRepos, models, automatic, changed, onPeek, onGoto, onRunChanged, onManual, onTickets }: {
  onTickets: () => void;
  f: GapFeature; data: GapOverview; runId: string; workspaceId: string; repos: Repo[] | null; reloadRepos: () => Promise<unknown>; models: ModelInfo[]; automatic: string | null;
  changed: () => Promise<void>; onPeek: (p: { id: string; quote?: string }) => void; onGoto: (n: number) => void; onRunChanged: () => Promise<void>; onManual: () => void;
}) {
  const [model, setModel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { data: res, reload } = useLoad(() => api.gapResults(runId, f.feature_id), [f.feature_id, f.status, f.progress?.calls_done], f.has_code);
  const running = f.status === "running";
  const generated = f.status !== "none" && f.has_code;
  const canStart = data.available && !running && !busy;

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try { await fn(); await changed(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  const start = (body: Start) => act(() => api.startGap(runId, f.feature_id, { model: model || null, ...body }));
  const form = repos && <Ask f={f} data={data} runId={runId} workspaceId={workspaceId} repos={repos} reloadRepos={reloadRepos} model={model} setModel={setModel}
    models={models} automatic={automatic} disabled={!canStart} generated={generated} start={start} onManual={onManual} />;

  return (
    <>
      {running ? <Running f={f} busy={busy} stop={() => act(() => api.stopGap(runId, f.feature_id))} /> : (
        <>
          {f.status === "failed" && <div className="notice notice--error small" role="alert">{f.error}{f.has_code && " The results so far are kept."}</div>}
          {f.status === "done" && f.error && <div className="notice notice--error small" role="alert">{f.error}</div>}
          {f.status === "stopped" && <p className="small muted">The last check was stopped. The results so far are kept.</p>}
          {error && <div className="notice notice--error small" role="alert">{error}</div>}
          {f.status !== "none" && <Sdd f={f} runId={runId} onGoto={onGoto} onRunChanged={onRunChanged} />}
          {generated && f.status !== "failed"
            ? <details className="gap-again"><summary>Generate again, continue, or change the repository or branch</summary>{form}</details> : form}
        </>
      )}
      {f.code_from.length > 0 && (
        <p className="small">{f.status === "none" ? "Read in the steps so far: " : "Compared with "}{f.code_from.map((r, i) => (
          <span key={r.repo}>{i > 0 && ", "}<strong>{r.repo}</strong>{r.branch && <>, branch <code>{r.branch}</code></>}, commit <code>{r.sha.slice(0, 10)}</code>
            {r.date && ` of ${new Date(r.date).toLocaleDateString()}`}{r.files != null && ` (${r.files} related file${r.files === 1 ? "" : "s"})`}{r.mock && ", example data"}</span>
        ))}.</p>
      )}
      {f.playwright && <p className={`small ${f.playwright.error ? "warn-text" : ""}`}>{f.playwright.note}{f.playwright.looked_up > 0 && ` Found on a screen: ${f.playwright.seen} of ${f.playwright.looked_up} requirements.`}</p>}
      {f.has_code && res && <Results items={res.items} f={f} runId={runId} reload={async () => { await reload(); await changed(); }} canCheck={canStart}
        check={(id) => start({ requirements: [id] })} onPeek={onPeek} onTickets={onTickets} />}
    </>
  );
}

/** Where the result is in the SDD, and how it gets approved. */
function Sdd({ f, runId, onGoto, onRunChanged }: { f: GapFeature; runId: string; onGoto: (n: number) => void; onRunChanged: () => Promise<void> }) {
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const d = f.sdd;
  if (!d) return <p className="small muted">This feature has no SDD yet, so the result is shown here and in the report. An SDD written later contains it.</p>;
  if (!d.implementation) return null;
  async function review() {
    setBusy(true);
    setError(null);
    try {
      const st = (await api.run(runId)).stages.find((s) => s.stage_no === 15)?.status;
      if (st === "locked" || st === "running") return onGoto(st === "locked" ? 13 : 15);      // the steps before it are not finished
      if (st !== "awaiting_review") {
        if (st !== "ready") await api.reopenStage(runId, 15);
        await api.startStage(runId, 15, null);
        await onRunChanged();
      }
      onGoto(15);
    } catch (e) { setError((e as Error).message); setBusy(false); }
  }
  const draft = d.status === "draft" || d.status === "changes_requested";
  return (
    <div className="notice small">
      <p>The SDD has the Implementation column now: version {d.version}, {draft ? "a draft" : d.status}.
        {draft && " The published version stays as it is until you approve this one and publish again (steps 15 to 18)."}</p>
      <div className="actions">
        <button type="button" className="secondary" onClick={() => setShow(true)}>View the SDD</button>
        {draft && <button type="button" className="secondary" disabled={busy} onClick={review}>Review and approve in step 15</button>}
      </div>
      {error && <p className="field__error" role="alert">{error}</p>}
      {show && <DocumentPreview doc={{ ...d, run_id: runId }} onClose={() => setShow(false)} onEdited={onRunChanged} />}
    </div>
  );
}

/** What to compare with, and how much of it the model does. */
function Ask({ f, data, runId, workspaceId, repos, reloadRepos, model, setModel, models, automatic, disabled, generated, start, onManual }: {
  f: GapFeature; data: GapOverview; runId: string; workspaceId: string; repos: Repo[]; reloadRepos: () => Promise<unknown>; model: string; setModel: (m: string) => void;
  models: ModelInfo[]; automatic: string | null; disabled: boolean; generated: boolean; start: (b: Start) => void; onManual: () => void;
}) {
  const id = useId();
  const [playwright, setPlaywright] = useState<boolean | null>(null);      // asked every time: there is no silent default
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const [branch, setBranch] = useState<Record<string, string>>({});
  const [words, setWords] = useState(f.words.join(", "));
  const [amount, setAmount] = useState<"words" | "some" | "all">("some");
  const tips = useLoad(() => api.gapBranches(runId, f.feature_id), [runId, f.feature_id, repos.length], repos.length > 0);
  const looking = !tips.data && !tips.error;
  const before = (r: Repo) => f.repositories.find((x) => x.id === r.id);
  const tip = (r: Repo) => tips.data?.repositories[r.id];
  const isOn = (r: Repo) => picked[r.id] ?? (f.repositories.length ? !!before(r) : r.status === "ok");
  const branchOf = (r: Repo) => branch[r.id] ?? (before(r)?.branch || tip(r)?.branch || (tips.data || tips.error ? r.branch ?? r.default_branch : "") || "");
  const chosen = repos.filter(isOn);
  const same = chosen.length === f.code_from.length && chosen.every((r) => f.code_from.some((x) => x.repo === r.full_name && x.branch === branchOf(r).trim()));
  const known = model ? data.seconds_per_call[model] : Object.values(data.seconds_per_call).pop();
  const cost = (calls: number) => same && f.has_code ? `${calls} request${calls === 1 ? "" : "s"}${known ? `, ${duration(calls * known)}` : ""}` : "";
  const some = !(same && f.has_code) || f.waiting > data.first;
  const missing = !repos.length ? "add a repository" : !chosen.length ? "choose a repository" : chosen.some((r) => !branchOf(r).trim()) ? (looking ? "looking up the branches" : "set the branch") : playwright === null ? "choose with or without Playwright" : null;
  const go = () => start({
    playwright: !!playwright,
    repositories: chosen.map((r) => ({ id: r.id, branch: branchOf(r).trim() })),
    words: words.split(/[,\n]/).map((w) => w.trim()).filter(Boolean),
    ...(amount === "words" ? { limit: 0 } : amount === "some" && some ? { limit: data.first } : {}),
  });
  return (
    <form className="gap-ask" onSubmit={(e) => { e.preventDefault(); if (!missing && !disabled) go(); }}>
      <fieldset className="gap-amount" disabled={disabled}>
        <legend>With or without Playwright?</legend>
        <label className="check"><input type="radio" name={`${id}-pw`} checked={playwright === false} onChange={() => setPlaywright(false)} />
          <span>Without Playwright <span className="muted small">Requirements are compared with the code only. Nothing is said about the screens.</span></span></label>
        <label className="check"><input type="radio" name={`${id}-pw`} checked={playwright === true} disabled={!!f.playwright_blocked} onChange={() => setPlaywright(true)} />
          <span>With Playwright <span className="muted small">The running portal is opened first, about 5 seconds a page. Each requirement is also looked up on its screens.</span></span></label>
        {f.playwright_blocked && <p className="small muted">{f.playwright_blocked} <button type="button" className="link" onClick={onManual}>Set up Playwright</button></p>}
      </fieldset>
      <h3>Repository and branch</h3>
      <p className="small muted">The newest commit of each branch is read. Only files about this feature are compared.</p>
      {repos.length > 0 && (
        <ul className="quick__repos">{repos.map((r) => (
          <RepoRow key={r.id} r={r} ws={workspaceId} on={isOn(r)} branch={branchOf(r)} first={tip(r)?.candidates} disabled={disabled}
            note={branch[r.id] === undefined && !before(r)?.branch ? tip(r)?.why ?? (looking ? "Looking for the branch of this feature…" : undefined) : undefined}
            onToggle={(v) => setPicked((p) => ({ ...p, [r.id]: v }))} onBranch={(b) => setBranch((p) => ({ ...p, [r.id]: b }))} />
        ))}</ul>
      )}
      <div className="gap-add"><AddRepo ws={workspaceId} open={repos.length === 0} onAdded={async (added) => {
        await reloadRepos();
        setPicked((p) => ({ ...p, ...Object.fromEntries(added.map((r) => [r.id, r.status === "ok"])) }));
      }} /></div>
      <div className="field">
        <label htmlFor={`${id}-w`}>Words to look for in the code <span className="muted small">optional, separated by commas</span></label>
        <input id={`${id}-w`} type="text" value={words} disabled={disabled} placeholder="Empty: the words of the feature's name" onChange={(e) => setWords(e.target.value)} />
      </div>
      <fieldset className="gap-amount" disabled={disabled}>
        <legend>How much should the model check?</legend>
        {some && <label className="check"><input type="radio" name={`${id}-a`} checked={amount === "some"} onChange={() => setAmount("some")} />
          <span>The {data.first} most important requirements <span className="muted small">{cost(f.calls_first)}</span></span></label>}
        <label className="check"><input type="radio" name={`${id}-a`} checked={amount === "all" || (amount === "some" && !some)} onChange={() => setAmount("all")} />
          <span>All requirements with matching code <span className="muted small">{same && f.has_code ? `${f.waiting} left${f.waiting ? `, ${cost(f.calls_all)}` : ""}` : ""}</span></span></label>
        <label className="check"><input type="radio" name={`${id}-a`} checked={amount === "words"} onChange={() => setAmount("words")} />
          <span>None, compare words only <span className="muted small">Takes seconds. It finds requirements without any matching code, nothing more.</span></span></label>
      </fieldset>
      {amount !== "words" && !known && <p className="small muted">How long a request takes is shown after the first ones. Without a graphics card it takes minutes.</p>}
      <div className="actions actions--wrap">
        {amount !== "words" && (
          <label className="inline-field">
            <span>Model</span>
            <select value={model} disabled={disabled} onChange={(e) => setModel(e.target.value)}>
              <option value="">Automatic ({automatic ?? "none available"})</option>
              {models.map((m) => <option key={m.alias} value={m.alias}>{m.alias} ({m.model})</option>)}
            </select>
          </label>
        )}
        <button type="submit" className="primary" disabled={disabled || !!missing}>{generated ? "Generate again" : "Generate GAP analysis"}</button>
        {missing && <span className="small muted">Still to do: {missing}.</span>}
      </div>
    </form>
  );
}

function Running({ f, busy, stop }: { f: GapFeature; busy: boolean; stop: () => void }) {
  const p = f.progress ?? {};
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const id = window.setInterval(() => setNow(Date.now()), 1000); return () => window.clearInterval(id); }, []);
  const since = p.asked_at ? Math.max(0, Math.round((now - new Date(p.asked_at).getTime()) / 1000)) : 0;
  const left = p.timed && p.calls ? ((p.seconds ?? 0) / p.timed) * (p.calls - (p.calls_done ?? 0)) : null;
  if (p.phase !== "asking") {
    return (
      <div className="gap-ask" aria-live="polite">
        <p><span className="spinner" aria-hidden="true" /> {p.phase === "portal" ? "Opening the running portal with Playwright" : p.phase === "reading" ? `Reading the code of ${p.reading?.join(", ")}` : "Starting"}</p>
        <div className="actions"><button type="button" className="secondary" disabled={busy} onClick={stop}>Stop</button></div>
      </div>
    );
  }
  return (
    <div className="gap-ask" aria-live="polite">
      <p><span className="spinner" aria-hidden="true" /> {p.done ?? 0} of {p.total ?? 0} requirements checked
        {p.working ? <span className="muted small">. The model has been working on the current request for {Math.floor(since / 60)}:{String(since % 60).padStart(2, "0")}</span>
          : <span className="muted small">. Waiting for the model{p.one_by_one ? ", which answers one request at a time" : ""}</span>}
        {left != null && left > 0 && <span className="muted small">. {duration(left)} left</span>}</p>
      <progress max={p.total || 1} value={p.done ?? 0} aria-label={`${f.label}: ${p.done ?? 0} of ${p.total ?? 0}`} />
      <div className="actions"><button type="button" className="secondary" disabled={busy} onClick={stop}>Stop</button>
        <span className="small muted">You can leave this page. Results are kept after every request.</span></div>
    </div>
  );
}

type Group = { key: string; title: string; items: GapResult[] };

function Results({ items, f, runId, reload, check, canCheck, onPeek, onTickets }: { onTickets: () => void; items: GapResult[]; f: GapFeature; runId: string; reload: () => Promise<void>;
  check: (id: string) => void; canCheck: boolean; onPeek: (p: { id: string; quote?: string }) => void }) {
  const [asking, setAsking] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  const jira = items.some((g) => g.tickets.some((t) => t.tool === "jira"));
  async function refresh() {
    setAsking(true);
    setSaid(null);
    try { const r = await api.refreshTickets(runId, f.feature_id); await reload(); setSaid(r.found < r.asked ? `${r.asked - r.found} of ${r.asked} tickets could not be read.` : "Up to date."); }
    catch (e) { setSaid((e as Error).message); } finally { setAsking(false); }
  }
  const words = (g: GapResult) => g.method === "words" && !g.override;
  const open = items.filter((g) => !g.dismissed);
  const of = (k: Cls) => open.filter((g) => effective(g) === k && !words(g));
  const groups: Group[] = [
    { key: "partial", title: CLASS_TEXT.partial, items: of("partial") },
    { key: "not_found", title: CLASS_TEXT.not_found, items: of("not_found") },
    { key: "cannot_verify", title: CLASS_TEXT.cannot_verify, items: of("cannot_verify") },
    { key: "implemented", title: CLASS_TEXT.implemented, items: of("implemented") },
    { key: "words", title: "No matching code, compared by words only", items: open.filter(words) },
    { key: "unchecked", title: CLASS_TEXT.unchecked, items: of("unchecked") },
    { key: "dismissed", title: "Dismissed, with the reason", items: items.filter((g) => g.dismissed) },
  ].filter((g) => g.items.length);
  return (
    <>
      {f.status !== "none" && <p className="small"><a className="link" href={api.gapReportUrl(runId, f.feature_id)}>Download the report</a></p>}
      {f.actions.gaps + f.actions.dismissed > 0 && f.status !== "none" && (
        <p className="small">Gaps: {f.actions.gaps}. With a ticket: {f.actions.with_ticket}. Dismissed: {f.actions.dismissed}.
          {jira && <> <button type="button" className="link" disabled={asking} onClick={refresh}>{asking ? "Asking Jira…" : "Update the ticket status"}</button></>} <span className="muted" role="status">{said}</span></p>
      )}
      {groups.map((g) => <GroupTable key={g.key} g={g} f={f} runId={runId} reload={reload} check={check} canCheck={canCheck} onPeek={onPeek} onTickets={onTickets} />)}
    </>
  );
}

function GroupTable({ g, ...row }: { g: Group; f: GapFeature; runId: string; reload: () => Promise<void>; check: (id: string) => void; canCheck: boolean; onTickets: () => void;
  onPeek: (p: { id: string; quote?: string }) => void }) {
  const [open, setOpen] = useState(false);
  const [n, setN] = useState(PAGE);
  return (
    <details className="gap-group" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{g.title} <span className="muted small">{g.items.length}</span></summary>
      {open && (
        <>
          <div className="table-wrap"><table className="req-table">
            <thead><tr><th>Requirement</th><th>Result</th>{row.f.playwright?.used && !row.f.playwright.error && <th>On screen</th>}<th>Why</th></tr></thead>
            <tbody>{g.items.slice(0, n).map((x) => <Row key={x.requirement} g={x} {...row} />)}</tbody>
          </table></div>
          {g.items.length > n && <button type="button" className="link" onClick={() => setN(n + PAGE)}>Show {Math.min(PAGE, g.items.length - n)} more</button>}
        </>
      )}
    </details>
  );
}

function Row({ g, f, runId, reload, check, canCheck, onPeek, onTickets }: { onTickets: () => void; g: GapResult; f: GapFeature; runId: string; reload: () => Promise<void>;
  check: (id: string) => void; canCheck: boolean; onPeek: (p: { id: string; quote?: string }) => void }) {
  const id = g.requirement.replace("REQ:", "");
  const now = effective(g);
  const [editing, setEditing] = useState(false);
  const [cls, setCls] = useState<Cls>(now === "unchecked" ? "implemented" : now);
  const [note, setNote] = useState(g.override?.note ?? "");
  const [error, setError] = useState<string | null>(null);
  async function save(clear = false) {
    setError(null);
    try { await api.overrideGapResult(runId, f.feature_id, id, clear ? null : cls, note); setEditing(false); await reload(); }
    catch (e) { setError((e as Error).message); }
  }
  return (
    <tr>
      <td><code>{id}</code><br />{g.text}</td>
      <td className="nowrap">
        <span className={`status gap--${now}`}>{CLASS_TEXT[now]}</span>
        {!g.verified && <p className="entry__note">Lowered: quote not found in code</p>}
        {g.override && <p className="entry__note">Changed by {g.override.by} from “{CLASS_TEXT[g.classification]}”</p>}
      </td>
      {f.playwright?.used && !f.playwright.error && (
        <td>{!g.screen ? <span className="muted small">Not looked up</span> : g.screen.seen
          ? <><span>Its words are on “{g.screen.screen}”</span><p className="small muted">{g.screen.role}, {g.screen.path}{g.screen.svg && <> <a href={api.diagramUrl(runId, g.screen.svg)} target="_blank" rel="noreferrer">Picture</a></>}</p></>
          : <span className="muted">Not on the opened screens</span>}</td>
      )}
      <td>
        {g.override ? g.override.note : g.statement}
        {g.evidence_quote && <p className="gap-quote"><code>{g.evidence_quote}</code></p>}
        <p className="cites">{g.citations.filter((c) => /^[KG]\d+#/.test(c)).map((c) => (
          <button key={c} type="button" className="cite" onClick={() => onPeek({ id: c, quote: g.evidence_quote })}>{c}</button>
        ))}{g.citations.filter((c) => /^(API|MODEL):/.test(c)).map((c) => <code key={c}> {c.replace(/^(API|MODEL):/, "")}</code>)}</p>
        {editing ? (
          <div className="decide__row">
            <select value={cls} onChange={(e) => setCls(e.target.value as Cls)} aria-label={`Result for ${id}`}>
              {Object.entries(CLASS_TEXT).filter(([k]) => k !== "unchecked").map(([k, t]) => <option key={k} value={k}>{t}</option>)}
            </select>
            <input aria-label="Reason" placeholder="Why (shown in the report)" value={note} onChange={(e) => setNote(e.target.value)} />
            <button type="button" className="secondary" disabled={!note.trim()} onClick={() => save()}>Save</button>
            <button type="button" className="link" onClick={() => setEditing(false)}>Cancel</button>
          </div>
        ) : (
          <p className="small">
            <button type="button" className="link" disabled={!canCheck} onClick={() => check(id)}>{g.method === "model" ? "Check again" : "Check with the model"}</button>{" "}
            <button type="button" className="link" onClick={() => setEditing(true)}>Change result</button>{" "}
            {g.override && <button type="button" className="link" onClick={() => save(true)}>Undo change</button>}
          </p>
        )}
        {error && <p className="field__error">{error}</p>}
        <GapActions g={g} runId={runId} fid={f.feature_id} reload={reload} onSettings={onTickets} />
      </td>
    </tr>
  );
}
