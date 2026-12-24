import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, SIGNED_OUT } from "./api";
import { People } from "./components/People";
import { PutBack, StepLine, Steps, Waiting, type StepProps } from "./components/StageShell";
import { CLARIFY_VIEW, CONTINUOUS_VIEW, GAP_VIEW, MANUAL_VIEW, Stepper } from "./components/Stepper";
import { ClarifyQuestions } from "./stages/ClarifyQuestions";
import { readStored, writeStored } from "./draft";
import { DocsSourceContext } from "./docsSource";
import { appSource } from "./docsSourceApp";
import { DocsLink, openDocs } from "./components/DocsLink";
import { DocsSite, DocsSites, type DocsRoute } from "./DocsSite";
import { FeatureLibrary } from "./FeatureLibrary";
import { AboutGuide } from "./AboutGuide";
import { DeploymentGuide } from "./DeploymentGuide";
import { Guide } from "./Guide";
import { AgileCycleGuide, DemoGuide, GlossaryGuide, AssistantAbout, AssistantGuide, DeliveryAbout, DeliveryGuide, PlatformGuide } from "./DeliveryGuide";
import { AgentsGuide, ApiReference, McpGuide } from "./ApiReference";
import { MobileNav, type NavItem } from "./components/MobileNav";
import { canWork, canWorkSomewhere, MeContext, useMe } from "./me";
import { Brand, OrgLogo, SwitchedOff, Where, type Level } from "./components/TopBar";
import { ORG_TABS, OrganisationPage } from "./OrganisationPage";
import { Assistant } from "./assistant/Assistant";
import { PLATFORM_TABS, PlatformPage } from "./PlatformPage";
import { firstPage, inApp, MENU_TITLE, offers, type MenuKey } from "./projectMenu";
import { PublicBar } from "./PublicBar";
import { SignIn } from "./SignIn";
import { UsagePage } from "./UsagePage";
import { GapAnalysis } from "./GapAnalysis";
import { ContinuousDocs } from "./ContinuousDocs";
import { UserManual } from "./UserManual";
import { Projects } from "./Projects";
import { ProjectSettings, TABS } from "./ProjectSettings";
import { DELIVERY_TABS, DeliveryPage, deliveryMenuTabs } from "./delivery/DeliveryPage";
import { DeliveryHome } from "./delivery/DeliveryHome";
import { Dashboard } from "./Dashboard";
import { ThemeFab } from "./components/ThemeFab";
import { CreateProject } from "./CreateProject";
import { HelpCentre } from "./HelpCentre";
import { section, sectionOfHelp, SECTIONS } from "./sections";
import { RequirementsHome } from "./RequirementsHome";
import { RequirementMeetings } from "./RequirementMeetings";
import { QuickCreate } from "./QuickCreate";
import { Stage01Workspace } from "./stages/Stage01Workspace";
import { Stage02Import } from "./stages/Stage02Import";
import { Stage03Resolve } from "./stages/Stage03Resolve";
import { Stage04Actions } from "./stages/Stage04Actions";
import { Stage05Documents } from "./stages/Stage05Documents";
import { Stage06Sources } from "./stages/Stage06Sources";
import { Stage07GateA } from "./stages/Stage07GateA";
import { Stage08Extract } from "./stages/Stage08Extract";
import { Stage09Requirements } from "./stages/Stage09Requirements";
import { Stage10GateB } from "./stages/Stage10GateB";
import { Stage11Analysis } from "./stages/Stage11Analysis";
import { Stage12GateC } from "./stages/Stage12GateC";
import { Stage13Generate } from "./stages/Stage13Generate";
import { Stage14Validate } from "./stages/Stage14Validate";
import { Stage15GateD } from "./stages/Stage15GateD";
import { Stage16Preview } from "./stages/Stage16Preview";
import { Stage17Publish } from "./stages/Stage17Publish";
import { Stage18Complete } from "./stages/Stage18Complete";
import { Stage19Monitor } from "./stages/Stage19Monitor";
import { kindOf, type Me, type RunKind, type RunSummary, type StageDef, type Workspace } from "./types";
import { useRunStream } from "./useRunStream";

type Page = "home" | "create" | "projects" | "requirements-home" | "requirements" | "requirements-meetings" | "delivery-home" | "help" | "pipeline" | "library" | "settings" | "delivery" | "docs" | "usage" | "guide" | "delivery-guide" | "assistant-guide" | "overview" | "agile-cycle" | "glossary" | "demo" | "deployment" | "about" | "delivery-about" | "assistant-about" | "agents" | "api-reference" | "mcp" | "organisation" | "platform";
/** Creating without Jira: the form for a topic, or a run's result. */
type Quick = { name: string; runId: string | null } | null;
/** run: the requirement run in the address (#ws-{id}/requirements/{run}). */
interface Route { wsId: string | null; page: Page; feature: string | null; quick: Quick; tab: string; docs: DocsRoute; run?: string | null }

const ID = "[a-f0-9-]{36}";
const NO_DOCS: DocsRoute = { feature: null, key: null, anchor: null };

/**
 * The address says which project and page are open, so a refresh or a shared link comes back to the same place:
 * #requirements, #ws-{id}/requirements, #ws-{id}/requirements/{run}, #ws-{id}/requirements/meetings, #projects, #new, #features, #docs, #organisation/{tab}, #platform/{tab}, #usage, #guide, #delivery-guide, #assistant-guide, #overview, #deployment, #about, #ws-{id}, #ws-{id}/features/…, #ws-{id}/settings/{tab}, #ws-{id}/docs/{feature}/{document}/{heading}
 */
function readRoute(): Route {
  const [first, page, a, b, c] = window.location.hash.slice(1).split("/");
  const wsId = first.match(new RegExp(`^ws-(${ID})$`))?.[1] ?? null;
  const base: Route = { wsId, page: "pipeline", feature: null, quick: null, tab: "general", docs: NO_DOCS };
  const id = (x?: string) => (x && new RegExp(`^${ID}$`).test(x) ? x : null);
  if (first === "features" || page === "features") {
    const [x, y] = wsId ? [a, b] : [page, a];
    return { ...base, page: "library", feature: id(x), quick: x === "new" ? { name: "", runId: id(y) } : null };
  }
  if (wsId && page === "settings") return { ...base, page: "settings", tab: TABS.some(([k]) => k === a) ? a : "general" };
  if (wsId && page === "requirements" && a === "meetings") return { ...base, page: "requirements-meetings" };
  if (wsId && page === "requirements") return { ...base, page: "requirements", run: id(a) };
  if (first === "requirements") return { ...base, page: "requirements-home" };
  if (wsId && page === "delivery") return { ...base, page: "delivery", tab: DELIVERY_TABS.some(([k]) => k === a) ? a : "overview" };
  if (wsId && page === "docs") return { ...base, page: "docs", docs: { feature: a || null, key: b || null, anchor: c ? decodeURIComponent(c) : null } };
  if (first === "docs") return { ...base, page: "docs" };
  if (first === "home") return { ...base, page: "home" };
  if (first === "create") return { ...base, page: "create" };
  if (first === "delivery") return { ...base, page: "delivery-home" };
  if (first === "help") return { ...base, page: "help" };
  if (first === "organisation") return { ...base, page: "organisation", tab: ORG_TABS.some(([k]) => k === page) ? page : "general" };
  if (first === "platform") return { ...base, page: "platform", tab: PLATFORM_TABS.some(([k]) => k === page) ? page : "organisations" };
  if (first === "usage" || page === "usage") return { ...base, page: "usage" };
  if (first === "about" || page === "about") return { ...base, page: "about" };
  if (first === "deployment" || page === "deployment") return { ...base, page: "deployment" };
  if (first === "guide" || page === "guide") return { ...base, page: "guide" };
  if (first === "delivery-guide" || page === "delivery-guide") return { ...base, page: "delivery-guide" };
  if (first === "assistant-guide" || page === "assistant-guide") return { ...base, page: "assistant-guide" };
  if (first === "overview" || page === "overview") return { ...base, page: "overview" };
  for (const h of ["delivery-about", "assistant-about", "agile-cycle", "glossary", "demo", "agents", "api-reference", "mcp"] as const) if (first === h || page === h) return { ...base, page: h };
  return wsId || first === "new" ? base : { ...base, page: "projects" };
}

/** A new visit, and logging in, start at the dashboard. A refresh in the same tab, and links to features, documents or settings, open where they point. */
function firstRoute(): Route {
  const route = readRoute();
  let visited = true;
  try {
    visited = sessionStorage.getItem("docgen.visited") !== null;
    sessionStorage.setItem("docgen.visited", "1");
  } catch { /* storage is blocked: follow the address */ }
  // the dashboard: the way into each part of the platform
  return (!visited && route.page === "pipeline") || (route.page === "projects" && /^(#login)?$/.test(window.location.hash)) ? { ...route, wsId: null, page: "home" } : route;
}

// read once: React may run an initial state twice
const FIRST_HASH = window.location.hash;
const FIRST = firstRoute();
/** After logging in, the address may have changed on the pages that need no account. */
const openingRoute = (): Route => (window.location.hash === FIRST_HASH ? FIRST
  : /^#?(login|guide|delivery-guide|assistant-guide|overview|about|delivery-about|assistant-about)?$/.test(window.location.hash) ? { ...readRoute(), wsId: null, page: "home" } : readRoute());

function writeRoute({ wsId, page, feature, quick, tab, docs, run }: Route): string {
  const part = page === "library" ? ["features", quick ? "new" : feature, quick?.runId] : page === "requirements" ? ["requirements", run]
    : page === "settings" ? ["settings", tab] : page === "delivery" ? ["delivery", tab] : page === "docs" ? ["docs", docs.feature, docs.key, docs.anchor && encodeURIComponent(docs.anchor)] : [];
  if (page === "home") return "#home";
  if (page === "create") return "#create";
  if (page === "projects") return "#projects";
  if (page === "delivery-home") return "#delivery";
  if (page === "requirements-home" || (!wsId && (page === "requirements" || page === "requirements-meetings"))) return "#requirements";
  if (page === "requirements-meetings") return `#ws-${wsId}/requirements/meetings`;
  if (page === "help") return "#help";
  if (page === "organisation") return `#organisation/${tab}`;
  if (page === "platform") return `#platform/${tab}`;
  if (!wsId && page === "docs") return "#docs";
  if (page === "guide" || page === "delivery-guide" || page === "assistant-guide" || page === "overview" || page === "usage" || page === "deployment" || page === "about" || page === "delivery-about" || page === "assistant-about" || page === "agile-cycle" || page === "glossary" || page === "demo" || page === "agents" || page === "api-reference" || page === "mcp") return wsId ? `#ws-${wsId}/${page}` : `#${page}`;
  if (!wsId && page === "pipeline") return "#new";
  return `#${[wsId && `ws-${wsId}`, ...part].filter(Boolean).join("/")}`;
}

type Vertical = "requirements" | "docs" | "delivery";
const VERTICAL_TITLE: Record<Vertical, string> = { requirements: section("requirements").title, docs: section("docs").title, delivery: section("delivery").title };
function verticalOf(page: Page, last: Vertical): Vertical {
  if (page === "delivery" || page === "delivery-home" || page === "delivery-guide") return "delivery";
  if (page === "requirements" || page === "requirements-home" || page === "requirements-meetings") return "requirements";
  // the settings of a project serve its requirement runs too
  if (page === "settings" && last === "requirements") return "requirements";
  return ["projects", "pipeline", "library", "settings", "docs", "guide", "about"].includes(page) ? "docs" : last;
}

/** Who is asking comes first: with sign-in, nothing is loaded before that is known. */
export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try { setMe(await api.me()); setError(null); } catch (e) { setError((e as Error).message); }
  }, []);
  useEffect(() => {
    void load();
    const out = () => void load();
    window.addEventListener(SIGNED_OUT, out);
    return () => window.removeEventListener(SIGNED_OUT, out);
  }, [load]);
  const context = useMemo(() => me && { me, reload: load }, [me, load]);
  if (!context) return error ? <main className="main"><div className="notice notice--error" role="alert">Cannot reach the pipeline service: {error}. Start the backend on port 8000.</div></main> : null;
  if (!context.me.user) return <><Outside noAccounts={context.me.no_accounts} onDone={load} /><Assistant visitor /></>;
  return <MeContext.Provider value={context}><DocsSourceContext.Provider value={appSource}>
    {context.me.organisation?.active || (context.me.is_platform_admin && context.me.organisations.length === 0)
      ? <Shell key={`${context.me.mode === "password" ? context.me.user : "local"} ${context.me.organisation?.id}`} me={context.me} /> : <Nowhere me={context.me} />}
    {context.me.organisation?.active && <Assistant key={context.me.user ?? "me"} />}
  </DocsSourceContext.Provider></MeContext.Provider>;
}

/** Signed in, but there is nothing to open: no organisation, or a paused one. */
function Nowhere({ me }: { me: Me }) {
  return (
    <div className="shell">
      <header className="topbar topbar--app"><div className="topbar__rest"><Brand me={me} /><Where me={me} level={me.is_platform_admin ? "platform" : "organisation"} projects={[]} project={null} /></div>
        <div className="topbar__account"><People workspaceId={null} /></div></header>
      {me.is_platform_admin ? PLATFORM_TABS.map(([k]) => <PlatformPage key={k} tab={k} />) : <main className="main"><h1>{me.organisation ? `${me.organisation.name} is paused` : "You are not in an organisation"}</h1>
        <p>{me.organisation ? "Nothing is lost. The administrator of the platform can open it again." : "Ask an administrator of your organisation to add you to it."}</p></main>}
    </div>
  );
}

/** What somebody without an account can open. */
function Outside(props: { noAccounts?: boolean; onDone: () => Promise<unknown> }) {
  const read = () => window.location.hash.match(/(?:^#|\/)(guide|delivery-guide|assistant-guide|overview|about|delivery-about|assistant-about)$/)?.[1] as "guide" | "delivery-guide" | "assistant-guide" | "overview" | "about" | "delivery-about" | "assistant-about" | undefined;
  const [guide, setGuide] = useState(read);
  useEffect(() => {
    const follow = () => { setGuide(read()); window.scrollTo({ top: 0 }); };
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);
  return guide ? <><PublicBar page={guide} />{guide === "about" ? <AboutGuide /> : guide === "delivery-about" ? <DeliveryAbout /> : guide === "assistant-about" ? <AssistantAbout /> : guide === "delivery-guide" ? <DeliveryGuide /> : guide === "assistant-guide" ? <AssistantGuide /> : guide === "overview" ? <PlatformGuide /> : <Guide />}</> : <SignIn {...props} />;
}

function Shell({ me }: { me: Me }) {
  const { reload: reloadMe } = useMe();
  const [stages, setStages] = useState<StageDef[]>([]);
  /** The steps of a requirements run (/api/stages?kind=requirements): no analysis of the code (steps 11 and 12). */
  const [reqStages, setReqStages] = useState<StageDef[] | null>(null);
  const [releases, setReleases] = useState<string[]>([]);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [route, setRoute] = useState<Route>(openingRoute);
  const go = useCallback((p: Partial<Route>) => setRoute((r) => ({ ...r, ...p })), []);
  const { wsId, page } = route;
  // two parts of the platform, each with its own name, menu and projects; pages of both (organisation, help) stay in the part they were opened from
  const lastVertical = useRef<Vertical>(readStored<Vertical>("docgen.vertical") ?? "delivery");
  const vertical = verticalOf(page, lastVertical.current);
  if (vertical !== lastVertical.current) { lastVertical.current = vertical; writeStored("docgen.vertical", vertical); }
  const [deliveryMeta, setDeliveryMeta] = useState<{ finance: boolean; open: number; on?: boolean }>({ finance: false, open: 0 });
  const brand = page === "home" ? "Home" : page === "platform" || page === "deployment" ? "Platform" : VERTICAL_TITLE[vertical];
  useEffect(() => { document.title = brand; }, [brand]);
  const [selected, setSelected] = useState(1);
  // the newest run opens by default; an earlier one when the user picks it
  const [runChoice, setRunChoice] = useState<string | null>(null);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [envChanged, setEnvChanged] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  // a project that was created, or that this person was added to, after the app was opened: learn the roles in it
  const unknown = !!wsId && !me.roles[wsId];
  useEffect(() => { if (unknown) void reloadMe(); }, [wsId, unknown, reloadMe]);

  const workspace = useMemo(() => workspaces.find((w) => w.id === wsId) ?? null, [workspaces, wsId]);
  const works = !wsId || canWork(me, wsId);
  // a requirement run (BRD, PRD, FRS) opens in Requirement Intelligence, a documentation run in the Documentation Pipeline
  const runKind: RunKind = page === "requirements" ? "requirements" : "documentation";
  // the runs of the open project, and for which project they were loaded
  const [runsOf, setRunsOf] = useState<string | null>(null);
  const kindRuns = (runsOf === wsId ? runs : []).filter((r) => kindOf(r) === runKind);
  const latest = workspace?.latest_run_id ?? null;
  const defaultRun = runKind === "requirements" ? kindRuns[0]?.id ?? workspace?.latest_requirements_run_id ?? null
    : runs.some((r) => r.id === latest && kindOf(r) === "requirements") ? kindRuns.find((r) => !r.quick)?.id ?? null : latest;
  const runId = (works && (kindRuns.some((r) => r.id === runChoice) ? runChoice : defaultRun)) || null;
  const shownStages = runKind === "requirements" ? reqStages ?? stages.filter((x) => x.no !== 11 && x.no !== 12) : stages;
  /** The step after this one in the run: a requirements run goes from 10 to 13. */
  const nextNo = (n: number) => shownStages.find((s) => s.no > n)?.no ?? n + 1;
  const { run, events, live, error: runError, reload } = useRunStream(runId);
  // requirement runs: the open questions after step 9, for Clarify open questions in the rail
  const [clarify, setClarify] = useState<{ run: string; open: number; answered: number } | null>(null);
  const [clarifyTick, setClarifyTick] = useState(0);
  const step9 = run?.stages.find((s) => s.stage_no === 9)?.status, step10 = run?.stages.find((s) => s.stage_no === 10)?.status;
  useEffect(() => {
    if (!runId || runKind !== "requirements" || step9 !== "completed") return;
    let live = true;
    api.clarifications(runId).then((c) => { if (live) setClarify({ run: runId, open: c.open, answered: c.answered }); }).catch(() => undefined);
    return () => { live = false; };
  }, [runId, runKind, step9, step10, clarifyTick]);

  const loadWorkspaces = useCallback(async () => {
    const list = await api.workspaces();
    setWorkspaces(list);
    return list;
  }, []);

  useEffect(() => {
    Promise.all([api.stages(), loadWorkspaces()])
      .then(([s]) => { setStages(s.stages); setReleases(s.releases); })
      .catch((e) => setLoadError(`Cannot reach the pipeline service: ${(e as Error).message}. Start the backend on port 8000.`));
  }, [loadWorkspaces]);

  // the backend reads .env only when it starts: say so when the file was saved since then
  useEffect(() => {
    const look = () => { api.health().then((h) => setEnvChanged(!!h.env_changed)).catch(() => undefined); };
    look();
    window.addEventListener("focus", look);
    return () => window.removeEventListener("focus", look);
  }, []);

  // each page gets its own entry in the history, so Back and Forward move between pages; the first address is only tidied
  const written = useRef(false);
  useEffect(() => {
    const hash = writeRoute(route);
    if (hash !== window.location.hash) window.history[written.current ? "pushState" : "replaceState"](null, "", hash);
    written.current = true;
  }, [route]);
  // an address this person may not open (an old link, or a page of a higher role) goes to the projects
  const barred = (page === "platform" && !me.is_platform_admin) || (page === "deployment" && !me.is_platform_admin)
    || ((page === "organisation" || page === "usage") && !me.is_admin) || (page === "create" && !(me.is_admin || me.mode === "local"));
  useEffect(() => { if (barred) setRoute((r) => ({ ...r, page: "projects", wsId: null, feature: null, quick: null })); }, [barred]);
  // links to other parts of the app, and Back and Forward
  useEffect(() => {
    const follow = () => {
      // a footnote inside a document is not a place in the app: keep the address of the page
      if (/^#(ws-|organisation|platform|projects|features|new|docs$|home$|create$|requirements$|delivery$|help$|usage$|guide$|delivery-guide$|assistant-guide$|overview$|deployment$|about$|delivery-about$|assistant-about$|agile-cycle$|glossary$|demo$|agents$|api-reference$|mcp$)/.test(window.location.hash)) setRoute(readRoute());
      else setRoute((r) => ({ ...r }));
    };
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);

  useEffect(() => {
    if (!wsId || !works) { setRunsOf(null); return setRuns([]); }
    let live = true;
    api.workspaceRuns(wsId).then((r) => { if (live) { setRuns(r.runs); setRunsOf(wsId); } }).catch(() => { if (live) { setRuns([]); setRunsOf(wsId); } });
    return () => { live = false; };
  }, [wsId, workspace?.latest_run_id, page, route.run]); // eslint-disable-line react-hooks/exhaustive-deps
  // a requirement run named in the address
  useEffect(() => { if (route.run) setRunChoice(route.run); }, [route.run]);
  useEffect(() => {
    if (page !== "requirements" || reqStages) return;
    let live = true;
    // an older backend ignores ?kind= and sends all 19 steps: leave out the analysis of the code
    api.stages("requirements").then((s) => { if (live) setReqStages(s.stages.filter((x) => x.no !== 11 && x.no !== 12)); }).catch(() => undefined);
    return () => { live = false; };
  }, [page, reqStages]);

  /** A run started from the features page: show it at document selection, or at the review of finished drafts. */
  async function openRun(ws: string, id: string, step = 5) {
    writeStored(`docgen.step.${id}`, step);
    await loadWorkspaces();
    setRuns((await api.workspaceRuns(ws)).runs);
    go({ wsId: ws, page: "pipeline" });
    setRunChoice(id);
    setSelected(step);
    if (id === runId) await reload();
  }

  /** Open a step and remember it, so a refresh comes back to the same place. */
  const select = useCallback((n: number) => {
    setSelected(n);
    if (runId) writeStored(`docgen.step.${runId}`, n);
  }, [runId]);

  // When a run loads, reopen the step last looked at, or the first one that is not finished.
  useEffect(() => {
    if (!run) return;
    const last = readStored<number>(`docgen.step.${run.id}`);
    const req = kindOf(run) === "requirements";
    const listed = (no: number) => !req || no !== 11 && no !== 12;
    if (last && ((!req && (last === GAP_VIEW || last === MANUAL_VIEW || last === CONTINUOUS_VIEW)) || (req && last === CLARIFY_VIEW) || run.stages.some((s) => s.stage_no === last && listed(last)))) return setSelected(last);
    const next = run.stages.find((s) => listed(s.stage_no) && s.status !== "completed" && (s.status as string) !== "skipped");
    setSelected(next?.stage_no ?? 19);
  }, [run?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // a page beside the steps was switched off for this project: open a step instead
  useEffect(() => {
    if ((selected === GAP_VIEW && !offers(workspace, "gap")) || (selected === MANUAL_VIEW && !offers(workspace, "manual"))
      || (selected === CONTINUOUS_VIEW && !offers(workspace, "continuous")) || (runKind === "requirements" && selected >= GAP_VIEW && selected !== CLARIFY_VIEW) || (runKind !== "requirements" && selected === CLARIFY_VIEW)) setSelected(run?.stages.find((s) => s.status !== "completed")?.stage_no ?? 1);
  }, [selected, workspace, run?.id, runKind]); // eslint-disable-line react-hooks/exhaustive-deps

  /** A project was archived or deleted: close it if it is open, and show the list. */
  async function leave(id: string) {
    if (id === wsId) { setRunChoice(null); go({ wsId: null, page: "projects", feature: null, quick: null }); }
    await loadWorkspaces();
  }

  async function handleCreated(ws: Workspace) {
    await loadWorkspaces();
    go({ wsId: ws.id, page: "pipeline" });
    setSelected(1);
    if (ws.latest_run_id) await api.startStage(ws.latest_run_id, 1, null);
    await reload();
  }

  async function handleStart(modelOverride: string | null) {
    if (!runId) return;
    await api.startStage(runId, selected, modelOverride);
    await reload();
  }

  /** Continue: open the next step and, when it runs by itself, start it straight away. */
  async function goTo(n: number) {
    select(n);
    // read fresh state: the confirm that led here may not have reached the live stream yet
    const fresh = runId ? await api.run(runId).catch(() => null) : null;
    const next = (fresh ?? run)?.stages.find((s) => s.stage_no === n);
    const d = shownStages.find((s) => s.no === n);
    // Step 6 waits: repositories usually need adding before discovery runs. Step 13 waits too: writing is the longest work and
    // keeps a local model busy, so the person chooses the model and starts it.
    if (runId && d?.implemented && n > 2 && n !== 6 && n !== 13 && (next?.status === "ready" || (next?.status === "stale" && n < 16))) {
      try {
        await api.startStage(runId, n, null);
      } catch {
        /* the step screen shows its own run button and any error */
      }
      await reload();
    }
  }

  const SCREENS: Record<number, (p: StepProps) => JSX.Element> = {
    3: Stage03Resolve, 4: Stage04Actions, 5: Stage05Documents, 6: Stage06Sources,
    7: Stage07GateA, 8: Stage08Extract, 9: Stage09Requirements, 10: Stage10GateB,
    11: Stage11Analysis, 12: Stage12GateC, 13: Stage13Generate,
    14: Stage14Validate, 15: Stage15GateD, 16: Stage16Preview, 17: Stage17Publish, 18: Stage18Complete,
    19: Stage19Monitor,
  };

  const workspaceChanged = async () => {
    const [s] = await Promise.all([api.stages(), loadWorkspaces()]);
    setReleases(s.releases);
  };

  const def = shownStages.find((s) => s.no === selected);
  const stageRun = run?.stages.find((s) => s.stage_no === selected);
  // a step can be looked at before its turn; it runs after the first one that is not finished
  const waitsFor = stageRun && stageRun.status !== "locked" ? undefined : shownStages.find((s) => s.no < selected && run?.stages.find((r) => r.stage_no === s.no)?.status !== "completed");
  useEffect(() => { window.scrollTo({ top: 0 }); }, [selected, wsId, stageRun?.status]);

  const listed = workspaces.filter((w) => !w.archived || w.id === wsId);
  const mine = listed.filter((w) => canWork(me, w.id));
  const worksSomewhere = canWorkSomewhere(me);
  // what the menu of this project does not offer is not opened by its address either
  const part: MenuKey | null = !wsId ? null : !works ? "docs" : page === "library" || page === "docs" || page === "settings" || page === "pipeline" || page === "delivery" ? page
    : page === "requirements" || page === "requirements-meetings" ? "requirements" : null;
  const off = workspace && part && !offers(workspace, part) ? part : null;
  if (wsId && !loadError && !off && (page === "docs" || !works)) return <DocsSite key={wsId} projectId={wsId} projects={listed} route={page === "docs" ? route.docs : NO_DOCS} manage={works} account={me.mode === "password" ? <People workspaceId={wsId} /> : null}
    back={works ? { href: `#ws-${wsId}`, label: "Back to the project" } : { href: "#projects", label: "All projects" }} />;

  const ofOrganisation = page === "organisation" || page === "usage";
  const deliveryProjects = listed.filter((w) => offers(w, "delivery") && canWork(me, w.id));
  const help = page === "help" || !!sectionOfHelp(page);
  const level: Level = page === "platform" ? "platform" : wsId && page !== "projects" && page !== "delivery-home" && page !== "requirements-home" && !ofOrganisation ? "project" : "organisation";
  const tab = (p: Page, text: string, more: Partial<Route> = {}, here = page === p) => <a key={text} href={writeRoute({ ...route, page: p, ...more })} aria-current={here ? "page" : undefined} onClick={inApp(() => go({ page: p, ...more }))}>{text}</a>;
  const toProject = (id: string | null) => {
    if (vertical === "requirements") {
      setRunChoice(null);
      return go(id ? { wsId: id, page: "requirements", run: null } : { wsId: null, page: "requirements-home", run: null });
    }
    if (vertical === "delivery") {
      setRunChoice(null);
      const w = workspaces.find((x) => x.id === id);
      return go(id && offers(w, "delivery") ? { wsId: id, page: "delivery", tab: page === "delivery" ? route.tab : "overview" } : { wsId: null, page: "delivery-home" });
    }
    const w = workspaces.find((x) => x.id === id), stays = level === "project" && !help && page !== "projects" && offers(w, page as MenuKey);
    if (id && !stays && page !== "usage" && firstPage(w, canWork(me, id)) === "docs") return openDocs(id);
    setRunChoice(null);
    const next: Page = id ? (stays || page === "usage" ? page : firstPage(w, canWork(me, id))) : ["library", "docs", "usage"].includes(page) ? page : "projects";
    go({ wsId: id, feature: null, quick: null, docs: NO_DOCS, page: next, ...(next !== page ? { tab: next === "delivery" ? "overview" : "general" } : {}) });
  };
  // the menu of the page, once: drawn at the top on a wide screen, and as the bar at the bottom of a phone (MobileNav)
  const item = (p: Page, text: string, more: Partial<Route> = {}, here = page === p, icon: string = p): NavItem =>
    ({ key: text, label: text, icon, href: writeRoute({ ...route, page: p, ...more }), here, onClick: inApp(() => go({ page: p, ...more })) });
  const helpPage: Page = page === "home" ? "help" : section(vertical).help[0].page;
  const opensRequirements = (id: string, run: string) => { setRunChoice(run); go({ wsId: id, page: "requirements", run, feature: null, quick: null }); };
  const menu: NavItem[] = [
    ...(level === "platform" ? PLATFORM_TABS.map(([k, t]) => item("platform", t, { tab: k }, page === "platform" && route.tab === k, k))
      : page === "home" ? [item("home", "Home", { wsId: null }), ...(me.is_admin ? [item("organisation", "Organisation", { tab: "general", wsId: null }, ofOrganisation)] : [])]
      : level === "organisation" && vertical === "requirements" ? [item("requirements-home", "Projects", { wsId: null, run: null }, page === "requirements-home", "projects"),
        ...(me.is_admin ? [item("organisation", "Organisation", { tab: "general", wsId: null }, ofOrganisation)] : [])]
      : level === "organisation" && vertical === "delivery" ? [item("delivery-home", "Projects", { wsId: null }, page === "delivery-home", "projects"),
        ...(me.is_admin ? [item("organisation", "Organisation", { tab: "delivery", wsId: null }, ofOrganisation)] : [])]
      : level === "organisation" ? [item("projects", "Projects", { wsId: null }, page === "projects" || page === "pipeline"),
        ...(worksSomewhere ? [item("library", "Features and documents", { wsId: null, feature: null, quick: null })] : []),
        item("docs", "Docs sites", { wsId: null }),
        ...(me.is_admin ? [item("organisation", "Organisation", { tab: "general", wsId: null }, ofOrganisation)] : [])]
      : vertical === "requirements" ? [...(works ? [item("requirements", "Requirement runs", { run: null }, page === "requirements", "requirements")] : []),
        ...(works ? [item("requirements-meetings", "Meetings", {}, page === "requirements-meetings", "meetings")] : []),
        ...(works && offers(workspace, "delivery") ? [item("delivery", "In Delivery", { tab: "requirements" }, false, "delivery")] : []),
        ...(works && offers(workspace, "settings") ? [item("settings", "Settings", { tab: "general" })] : [])]
      : vertical === "delivery" ? deliveryMenuTabs(deliveryMeta, workspace).map(([k, t]) =>
        ({ ...item("delivery", t, { tab: k }, page === "delivery" && route.tab === k, k), badge: k === "decisions" ? deliveryMeta.open : 0 }))
      : [...(works && offers(workspace, "pipeline") ? [item("pipeline", "Pipeline", { feature: null, quick: null })] : []),
        ...(works && offers(workspace, "library") ? [item("library", "Features and documents", { feature: null, quick: null })] : []),
        ...(works && offers(workspace, "settings") ? [item("settings", "Settings", { tab: "general" })] : []),
        ...(offers(workspace, "docs") ? [{ key: "docs-site", label: "Docs site", icon: "docs", href: `#ws-${wsId}/docs`, here: false, external: true }] : [])]),
    { ...item(helpPage, "Help", {}, help, "help"), key: "help" },
  ];
  const parts: NavItem[] = level === "platform" ? [] : SECTIONS.filter((x) => x.switchable && x.home).map((x) => ({ key: x.key, label: x.title, icon: x.key,
    href: writeRoute({ ...route, page: x.home!, wsId: null }), here: page !== "home" && vertical === x.key,
    onClick: inApp(() => { setRunChoice(null); go({ page: x.home!, wsId: null, feature: null, quick: null, run: null }); }) }));
  return (
    <div className="shell">
      <header className="topbar topbar--app">
        <div className="topbar__rest">
        <OrgLogo me={me} />
        <a className="home-link" href="#home" title="Home" aria-label="Home" aria-current={page === "home" ? "page" : undefined}
          onClick={inApp(() => { setRunChoice(null); go({ page: "home", wsId: null, feature: null, quick: null }); })} />
        <Brand me={me} title={brand} />
        <Where me={me} level={level} projects={vertical === "delivery" ? deliveryProjects : vertical === "requirements" ? mine.filter((w) => offers(w, "requirements")) : listed} project={wsId} onPlatform={() => go({ page: "platform", tab: "organisations", wsId: null, feature: null, quick: null })}
          onOrganisation={() => go({ page: vertical === "delivery" ? "delivery-home" : vertical === "requirements" ? "requirements-home" : "projects", wsId: null, feature: null, quick: null, run: null })} onProject={toProject} />
        <div className="topbar__ws">
          {(page === "pipeline" || page === "requirements") && runId && !off && (
            <span className={`live ${live ? "live--on" : ""}`} title={live ? "Receiving live updates" : "Reconnecting to live updates"}>
              {live ? "Live" : "Reconnecting"}
            </span>
          )}
          {(page === "pipeline" || page === "requirements") && kindRuns.length > 1 && !off && (
            <select className="run-switch" aria-label="Run" value={runId ?? ""} onChange={(e) => { setRunChoice(e.target.value); if (page === "requirements") go({ run: e.target.value }); }}>
              {kindRuns.map((r) => <option key={r.id} value={r.id}>Run {r.number}, {new Date(r.created_at).toLocaleDateString(undefined, { day: "numeric", month: "short" })}
                {r.first_feature ? `: ${r.first_feature.slice(0, 40)}${r.features > 1 ? ` and ${r.features - 1} more` : ""}` : ""}{r.quick ? " (without Jira)" : ""}</option>)}
            </select>
          )}
        </div>
        {level !== "platform" && <nav className="verticals" aria-label="Part of the platform">
          {SECTIONS.filter((x) => x.switchable && x.home).map((x) => <a key={x.key} className={`verticals__${x.key}`} href={writeRoute({ ...route, page: x.home!, wsId: null })}
            aria-current={page !== "home" && vertical === x.key ? "true" : undefined} onClick={inApp(() => { setRunChoice(null); go({ page: x.home!, wsId: null, feature: null, quick: null, run: null }); })}>{x.title}</a>)}
        </nav>}
        <nav className="topnav" aria-label={level === "platform" ? "Platform" : level === "organisation" ? "Organisation" : "Project"}>
          {menu.map((i) => i.external ? <DocsLink key={i.key} to={i.href}>{i.label}</DocsLink>
            : <a key={i.key} className={i.key === "help" ? "topnav__help" : undefined} href={i.href} aria-current={i.here ? "page" : undefined} onClick={i.onClick}>
              {i.label}{!!i.badge && <span className="tabs__count">{i.badge}</span>}</a>)}
        </nav>
        </div>
        <div className="topbar__account"><ThemeFab bar /><People workspaceId={workspace?.id ?? null} /></div>
      </header>
      <MobileNav items={menu} parts={parts} label={level === "platform" ? "Platform" : level === "organisation" ? "Organisation" : "Project"} />
      {envChanged && me.is_platform_admin && <div className="notice notice--warn env-note" role="status"><code>backend/.env</code> was changed after the backend started, so the
        new values, such as tokens, are not used yet. Restart the backend.</div>}

      {help && page !== "help" && !loadError && (() => {
        const here = sectionOfHelp(page, vertical);
        return <nav className="helpnav" aria-label={`Help: ${here?.title ?? ""}`}>
          {tab("help", "← Help centre")}
          {here?.help.filter((h) => !h.platformAdmin || me.is_platform_admin).map((h) => tab(h.page, h.title))}
        </nav>;
      })()}

      {ofOrganisation && me.is_admin && !loadError && <nav className="helpnav" aria-label="Organisation">
        {ORG_TABS.map(([k, t]) => tab("organisation", t, { tab: k }, page === "organisation" && route.tab === k))}
        {tab("usage", "Usage and cost")}
      </nav>}

      {loadError ? (
        <main className="main"><div className="notice notice--error" role="alert">{loadError}</div></main>
      ) : off ? (
        <SwitchedOff title={MENU_TITLE[off]} project={workspace!.name} admin={me.is_admin} />
      ) : page === "home" ? (
        <Dashboard name={me.display_name ?? me.user ?? ""} organisation={me.organisation?.name ?? ""} canCreate={me.is_admin || me.mode === "local"}
          counts={{ requirements: mine.length, delivery: deliveryProjects.length, docs: listed.length }}
          onOpen={(s) => go({ page: s.home!, wsId: null, feature: null, quick: null })}
          onCreate={() => go({ page: "create", wsId: null, feature: null, quick: null })} />
      ) : page === "help" ? (
        <HelpCentre isPlatformAdmin={me.is_platform_admin} />
      ) : page === "requirements-home" || (page === "requirements" && wsId && !runId && runsOf === wsId) ? (
        <RequirementsHome projects={mine} focus={page === "requirements" ? wsId : null} canCreate={me.is_admin || me.mode === "local"}
          onOpen={opensRequirements} onCreate={() => go({ page: "create", wsId: null, feature: null, quick: null })}
          onShowAll={() => { setRunChoice(null); go({ page: "requirements-home", wsId: null, run: null }); }} />
      ) : page === "requirements-meetings" ? (
        workspace && <RequirementMeetings key={workspace.id} project={workspace} onRuns={() => { setRunChoice(null); go({ page: "requirements", run: null }); }}
          onDecisions={() => go({ page: "delivery", tab: "decisions" })} />
      ) : page === "requirements" && !runId ? (
        <main className="main"><p className="muted">Loading the requirement runs…</p></main>
      ) : page === "delivery-home" ? (
        <DeliveryHome projects={listed.filter((w) => offers(w, "delivery") && canWork(me, w.id))} canCreate={me.is_admin || me.mode === "local"}
          onOpen={(id) => { setRunChoice(null); go({ wsId: id, page: "delivery", tab: "overview" }); }}
          onCreate={() => go({ page: "create", wsId: null, feature: null, quick: null })} />
      ) : page === "create" ? (
        <CreateProject onCancel={() => window.history.length > 1 ? window.history.back() : go({ page: "home" })}
          onOpen={async (id, part) => {
            await loadWorkspaces(); await reloadMe(); setRunChoice(null);
            go(part === "delivery" ? { wsId: id, page: "delivery", tab: "overview" } : { wsId: id, page: "pipeline", feature: null, quick: null });
          }} />
      ) : page === "projects" ? (
        <Projects projects={workspaces} onAdd={() => go({ wsId: null, page: "create", feature: null, quick: null })} onChanged={loadWorkspaces} onDeleted={leave}
          me={me} onOpen={(id, p) => { if (p === "docs") return openDocs(id); setRunChoice(null); go({ wsId: id, page: p, feature: null, quick: null, tab: p === "delivery" ? "overview" : "general" }); }} />
      ) : page === "organisation" && me.is_admin ? (
        <OrganisationPage key={route.tab} tab={route.tab} onProjects={loadWorkspaces} />
      ) : page === "platform" && me.is_platform_admin ? (
        <PlatformPage key={route.tab} tab={route.tab} />
      ) : page === "usage" && me.is_admin ? (
        <UsagePage projects={workspaces} project={wsId ?? ""} onProject={(id) => { setRunChoice(null); go({ wsId: id || null }); }} />
      ) : page === "deployment" && me.is_platform_admin ? (
        <DeploymentGuide />
      ) : page === "about" ? (
        <AboutGuide />
      ) : page === "guide" ? (
        <Guide />
      ) : page === "delivery-guide" ? (
        <DeliveryGuide />
      ) : page === "assistant-guide" ? (
        <AssistantGuide />
      ) : page === "overview" ? (
        <PlatformGuide />
      ) : page === "delivery-about" ? (
        <DeliveryAbout />
      ) : page === "assistant-about" ? (
        <AssistantAbout />
      ) : page === "agile-cycle" ? (
        <AgileCycleGuide />
      ) : page === "glossary" ? (
        <GlossaryGuide />
      ) : page === "demo" ? (
        <DemoGuide />
      ) : page === "agents" ? (
        <AgentsGuide />
      ) : page === "api-reference" ? (
        <ApiReference />
      ) : page === "mcp" ? (
        <McpGuide />
      ) : page === "docs" ? (
        <DocsSites projects={listed.filter((w) => offers(w, "docs"))} />
      ) : page === "delivery" ? (
        workspace && <DeliveryPage key={workspace.id} project={workspace} tab={route.tab} onTab={(t) => go({ tab: t })} onMeta={setDeliveryMeta} />
      ) : page === "settings" ? (
        workspace && <ProjectSettings key={workspace.id} project={workspace} quarters={releases} tab={route.tab} onTab={(t) => go({ tab: t })}
          onChanged={workspaceChanged} onGone={() => leave(workspace.id)} />
      ) : page === "library" && route.quick ? (
        <QuickCreate workspaces={mine} workspaceId={wsId} {...route.quick} onReview={(ws, id) => openRun(ws, id, 15)}
          onOpen={(id, name) => go({ quick: { name: name ?? "", runId: id } })} onClose={() => go({ quick: null, feature: null })} />
      ) : page === "library" ? (
        <FeatureLibrary projects={mine.filter((w) => offers(w, "library"))} projectId={wsId} onProject={(id) => { setRunChoice(null); go({ wsId: id }); }}
          generating={run?.stages.some((s) => s.stage_no === 13 && s.status === "running") ?? false}
          selected={route.feature} onSelect={(feature) => go({ feature })} onRun={openRun}
          onQuick={(name, id, project) => go({ quick: { name, runId: id ?? null }, feature: null, ...(project ? { wsId: project } : {}) })} />
      ) : (
        <Steps.Provider value={shownStages}><div className="layout">
          <Stepper hide={(["gap", "manual", "continuous"] as const).filter((k) => runKind === "requirements" || !offers(workspace, k))} stages={shownStages} runs={run?.stages ?? null} selected={selected} onSelect={select}
            clarify={runKind === "requirements" ? (clarify?.run === runId ? { open: clarify.open, answered: clarify.answered } : null) : undefined} />
          <main className="main">
            {selected === 2 && runId && run?.reopened === 2 && <PutBack runId={runId} onDone={reload} />}
            {runError && <div className="notice notice--error" role="alert">{runError}</div>}
            {def && selected > 1 && !runId && (
              <section className="panel">
                <header className="panel__head">
                  <StepLine no={def.no} gate={def.kind === "gate"} />
                  <h1>{def.title}</h1>
                  <p className="lede">{def.summary}</p>
                </header>
                <Waiting title="Create the project first. Its steps then show their content here." onOpen={() => select(1)} no={1} />
              </section>
            )}
            {def && selected === 1 && (
              <Stage01Workspace def={def} releases={releases} workspace={workspace} stage={stageRun} events={events}
                onCreated={handleCreated} onStart={handleStart} onContinue={() => goTo(2)}
                onWorkspaceChanged={workspaceChanged} runId={runId} onChanged={reload} />
            )}
            {def && selected === 2 && workspace && runId && (
              <Stage02Import def={def} runId={runId} workspace={workspace} allReleases={releases} onWorkspaceChanged={workspaceChanged} stage={stageRun} events={events}
                onChanged={reload} waitsFor={waitsFor} onGoto={select} onContinue={() => goTo(3)} onWithoutJira={() => go({ page: "library", feature: null, quick: { name: "", runId: null } })} />
            )}
            {selected === GAP_VIEW && workspace && runId && offers(workspace, "gap") && <GapAnalysis key={runId} runId={runId} workspaceId={workspace.id} onGoto={select} onChanged={reload} onManual={() => select(MANUAL_VIEW)} onTickets={() => go({ page: "settings", tab: "tickets" })} />}
            {selected === CLARIFY_VIEW && runKind === "requirements" && runId && (
              <ClarifyQuestions key={runId} runId={runId} onGoto={select} onChanged={() => setClarifyTick((n) => n + 1)}
                after={shownStages.find((s) => s.no === 9)?.shown_no ?? "9"} before={shownStages.find((s) => s.no === 10)?.shown_no ?? "10"} />
            )}
            {selected === CONTINUOUS_VIEW && workspace && runId && offers(workspace, "continuous") && <ContinuousDocs key={runId} workspaceId={workspace.id} runId={runId}
              onOpenRun={(id, step) => void openRun(workspace.id, id, step ?? 13)} />}
            {selected === MANUAL_VIEW && workspace && runId && offers(workspace, "manual") && <UserManual key={runId} runId={runId} workspaceId={workspace.id} onSettings={() => go({ page: "settings", tab: "portals" })} />}
            {def && workspace && runId && SCREENS[selected] && (() => {
              const Screen = SCREENS[selected];
              return <Screen key={`${runId}-${selected}`} def={def} runId={runId} stage={stageRun} events={events}
                workspaceId={workspace.id} integrations={workspace.enabled_integrations} onChanged={reload} onContinue={() => goTo(nextNo(selected))} waitsFor={waitsFor} stages={run?.stages} reopened={run?.reopened}
                nextTitle={shownStages.find((s) => s.no === nextNo(selected))?.title}
                onGoto={select} onRunCreated={async () => { setRunChoice(null); await loadWorkspaces(); }} runKind={run ? kindOf(run) : runKind} />;
            })()}
          </main>
        </div></Steps.Provider>
      )}
    </div>
  );
}
