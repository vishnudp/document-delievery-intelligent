import type { MenuKey } from "./projectMenu";
import type { ProjectMenusState, AddedModel, NewModel, PlatformModels, Connection, ConnectionKind, Limits, Organisation, OrganisationEvent, Platform, PlatformOrganisation, OcrState, LangfuseState, Usage, ConfluenceState, SiteRule, SiteVersions, Account, Me, PublicSite, RolesState, RoleName, AccountList, FeaturePrompts, AgainPreview, WritePlan, JiraCheck, JiraFeature, MasterPrompt, OwnSettings, ProjectSettings, Site, SiteHit, LibraryDoc, MasterFeature, QuickRequest, QuickResult, QuickRun, MeetingSources, RunKind, RunSummary, SourceRow,
  AnalysisRow, ChangeEvent, DocFull, DocMeta, GapLive, GapOverview, GapResult, SimilarTicket, TicketDraft, TicketProject, TicketSettings, SignInAct, SignInState, SignInView, UiConfig, UiFeature, UiLive, UiOverview, UiPages, PublicationInfo,
  Approval, DocType, ExtractedDoc, Feature, FeatureRequirements, Clarifications, ClarifyBody, FeatureSources, Member, Postman, Repo, Snippet,
  BrowseItem, BrowseResult, FeaturesByRelease, IssueSearch, ImportBatch, ImportBatchSummary, ImportPreview, IntegrationInfo, ModelsResponse, Run,
  StageDef, StageEvent, Workspace,
  CheckKind, DocCheck, DocCheckFull, DocGraph, DocImpact, DocopsOverview, DocProposal, EngTemplate, ProposalStatus, Traceability,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string, public problems: string[] = []) {
    super(message);
  }
}

const USER_KEY = "docgen.user";
export const currentUser = () => {
  try { return localStorage.getItem(USER_KEY) || "local-user"; } catch { return "local-user"; }
};
export const setCurrentUser = (u: string) => {
  try { localStorage.setItem(USER_KEY, u); } catch { /* storage unavailable: header falls back */ }
};

/** Sent when the server no longer knows who is asking. */
export const SIGNED_OUT = "docgen:signed-out";

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", "X-User": currentUser(), ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith("/api/auth/")) window.dispatchEvent(new Event(SIGNED_OUT));
    let message = `Request failed (${res.status})`;
    let problems: string[] = [];
    try {
      const body = await res.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (body.detail && typeof body.detail === "object" && !Array.isArray(body.detail)) {
        message = body.detail.message ?? message;
        problems = body.detail.problems ?? [];
      }
      else if (Array.isArray(body.detail))
        message = body.detail
          .map((d: { loc?: string[]; msg: string }) => `${(d.loc ?? []).slice(1).join(".")}: ${d.msg.replace(/^Value error, /, "")}`)
          .join("; ");
    } catch {
      /* keep default message */
    }
    throw new ApiError(res.status, message, problems);
  }
  return res.json() as Promise<T>;
}

export const send = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });

const gapItem = (runId: string, fid: string, id: string) => `/api/runs/${runId}/gap/${fid}/${encodeURIComponent(id)}`;

export const api = {
  me: () => request<Me>("/api/auth/me"),
  signIn: (user: string, password: string) => request<unknown>("/api/auth/login", send("POST", { user, password })),
  signOut: () => request<unknown>("/api/auth/logout", send("POST")),
  changePassword: (old: string, next: string) => request<unknown>("/api/auth/password", send("POST", { old, new: next })),
  usage: (q: Record<string, string>) => request<Usage>(`/api/admin/metrics?${new URLSearchParams(Object.entries(q).filter(([, v]) => v))}`),
  langfuse: (days: string) => request<LangfuseState>(`/api/admin/metrics/langfuse${days ? `?days=${days}` : ""}`),
  /** What each role may do: of the organisation, or of one project. */
  roles: (wsId: string | null) => {
    const at = wsId ? `/api/projects/${wsId}/roles` : "/api/organisation/roles";
    return {
      load: () => request<RolesState>(at),
      add: (title: string, can: string[]) => request<RolesState>(at, send("POST", { title, can })),
      save: (key: string, can: string[], title?: string) => request<RolesState>(`${at}/${key}`, send("PUT", { can, title: title ?? null })),
      drop: (key: string) => request<RolesState>(`${at}/${key}`, send("DELETE")),
    };
  },
  platformModels: () => request<PlatformModels>("/api/platform/models"),
  addPlatformModel: (m: NewModel, tenantId: string | null) => request<AddedModel>("/api/platform/models", send("POST", { ...m, tenant_id: tenantId })),
  removePlatformModel: (id: string) => request<unknown>(`/api/platform/models/${id}`, send("DELETE")),
  downloadModel: (name: string) => request<unknown>("/api/platform/models/downloads", send("POST", { name })),
  stopDownload: (name: string) => request<unknown>("/api/platform/models/downloads/stop", send("POST", { name })),
  ownModels: () => request<{ added: AddedModel[] }>("/api/organisation/models"),
  addOwnModel: (m: NewModel) => request<AddedModel>("/api/organisation/models", send("POST", m)),
  removeOwnModel: (id: string) => request<unknown>(`/api/organisation/models/${id}`, send("DELETE")),
  accounts: () => request<AccountList>("/api/accounts"),
  setRoles: (user: string, everywhere: string[], projects: Record<string, string[]>) => request<Account>(`/api/accounts/${encodeURIComponent(user)}/roles`, send("PUT", { everywhere, projects })),
  addAccount: (a: { user: string; display_name: string; password: string; is_admin: boolean }) => request<Account>("/api/accounts", send("POST", a)),
  changeAccount: (user: string, p: { password?: string; active?: boolean; is_admin?: boolean }) =>
    request<Account>(`/api/accounts/${encodeURIComponent(user)}`, send("PATCH", p)),
  removeAccount: (user: string) => request<unknown>(`/api/accounts/${encodeURIComponent(user)}`, send("DELETE")),
  lookAt: (id: string) => request<unknown>("/api/auth/organisation", send("POST", { id })),
  organisation: () => request<Organisation>("/api/organisation"),
  changeOwnOrganisation: (p: { name: string; address?: string }) => request<unknown>("/api/organisation", send("PATCH", p)),
  /** `platformId`: another organisation, changed by an administrator of the platform. */
  saveLogo: (file: File, platformId?: string) => request<{ logo: string }>(platformId ? `/api/platform/organisations/${platformId}/logo` : "/api/organisation/logo", { method: "PUT", body: file, headers: { "Content-Type": "application/octet-stream" } }),
  removeLogo: (platformId?: string) => request<unknown>(platformId ? `/api/platform/organisations/${platformId}/logo` : "/api/organisation/logo", send("DELETE")),
  projectMenus: () => request<ProjectMenusState>("/api/organisation/menu"),
  /** ids null: every project. */
  switchMenu: (ids: string[] | null, item: MenuKey | `delivery.${string}`, on: boolean) => request<ProjectMenusState>("/api/organisation/menu", send("PUT", { project_ids: ids, item, on })),
  saveConnection: (kind: ConnectionKind, v: Record<string, string | null>) => request<{ connections: Connection[] }>(`/api/organisation/connections/${kind}`, send("PUT", v)),
  dropConnection: (kind: ConnectionKind) => request<{ connections: Connection[] }>(`/api/organisation/connections/${kind}`, send("DELETE")),
  checkConnection: (kind: ConnectionKind) => request<{ ok: boolean; mode: string; detail: string }>(`/api/organisation/connections/${kind}/check`, send("POST")),
  organisationActivity: () => request<{ events: OrganisationEvent[] }>("/api/organisation/activity"),
  platform: () => request<Platform>("/api/platform"),
  addOrganisation: (o: { name: string; address?: string; admin: { user: string; display_name?: string; password?: string } | null; limits: Limits; models: string[] }) => request<PlatformOrganisation>("/api/platform/organisations", send("POST", o)),
  changeOrganisation: (id: string, p: { name?: string; address?: string; status?: "active" | "paused"; limits?: Limits; models?: string[] }) => request<PlatformOrganisation>(`/api/platform/organisations/${id}`, send("PATCH", p)),
  deleteOrganisation: (id: string) => request<unknown>(`/api/platform/organisations/${id}`, send("DELETE")),
  addPerson: (id: string, p: { user: string; display_name?: string; password?: string; is_admin: boolean }) => request<PlatformOrganisation>(`/api/platform/organisations/${id}/people`, send("POST", p)),
  setPlatformAdmin: (user: string, on: boolean) => request<unknown>("/api/platform/admins", send("PUT", { user, on })),
  publicSite: (id: string) => request<PublicSite>(`/api/projects/${id}/public-site`),
  savePublicSite: (id: string, on: boolean, documents: string[], address?: string) => request<PublicSite>(`/api/projects/${id}/public-site`, send("PUT", { on, documents, address })),
  siteVersions: (id: string, featureId?: string) => request<SiteVersions>(`/api/projects/${id}/site/versions${featureId ? `?feature_id=${featureId}` : ""}`),
  saveProjectVersions: (id: string, mode: SiteRule) => request<SiteVersions>(`/api/projects/${id}/site/versions`, send("PUT", { mode })),
  saveFeatureVersions: (id: string, featureId: string, mode: string | null, documents: Record<string, string>) =>
    request<SiteVersions>(`/api/projects/${id}/site/versions/${featureId}`, send("PUT", { mode, documents })),
  /** Show exactly these versions in the docs site from now on. */
  showVersions: (id: string, ids: string[]) => request<{ shown: number }>(`/api/projects/${id}/site/show`, send("POST", { ids })),
  confluence: (id: string, featureId?: string) => request<ConfluenceState>(`/api/projects/${id}/confluence${featureId ? `?feature_id=${featureId}` : ""}`),
  confluenceSpaces: (id: string) => request<{ spaces: { key: string; name: string }[] }>(`/api/projects/${id}/confluence/spaces`),
  allowConfluence: (id: string, on: boolean, space: string, parent: string) => request<ConfluenceState>(`/api/projects/${id}/confluence`, send("PUT", { on, space, parent })),
  writeConfluencePage: (id: string, version_id: string, replace: boolean) =>
    request<{ url: string; title: string; missing: number; diagrams: number }>(`/api/projects/${id}/confluence/pages`, send("POST", { version_id, replace })),
  publicSiteZip: (id: string) => `/api/projects/${id}/public-site/site.zip`,
  /** What writing these documents again would do. Writes nothing. */
  previewDocuments: (ids: string[], model: string | null, repositories: string[] | null = null) => request<AgainPreview>("/api/library/documents/regenerate/preview", send("POST", { ids, model, repositories })),
  previewRun: (runId: string, items: { feature_id: string; code: string }[], model: string | null, whole = false, repositories: string[] | null = null) =>
    request<AgainPreview>(`/api/runs/${runId}/regenerate/preview`, send("POST", { items: items.map((x) => ({ feature_id: x.feature_id, code: x.code })), model, whole, repositories })),
  /** Write these documents again, each as a new version. */
  regenerateDocuments: (ids: string[], model: string | null, feedback: string, repositories: string[] | null = null) =>
    request<{ started: { run_id: string; documents: number }[]; skipped: { title: string; why: string }[] }>("/api/library/documents/regenerate", send("POST", { ids, model, feedback, repositories })),
  /** Put a step back that was opened for a change. */
  undoReopen: (runId: string) => request<{ stage_no: number }>(`/api/runs/${runId}/undo-reopen`, send("POST")),
  stages: (kind?: RunKind) => request<{ stages: StageDef[]; releases: string[] }>(kind && kind !== "documentation" ? `/api/stages?kind=${kind}` : "/api/stages"),
  /** A new run of the project, its step 1 carried over from the latest one. */
  createRun: async (wsId: string, kind: RunKind) => {
    const r = await request<{ run_id?: string; id?: string }>(`/api/workspaces/${wsId}/runs`, send("POST", { kind }));
    return { run_id: (r.run_id ?? r.id)! };
  },
  workspaces: () => request<Workspace[]>("/api/workspaces"),
  createWorkspace: (body: Omit<Workspace, "id" | "created_at" | "latest_run_id" | "archived" | "menu_off">) =>
    request<Workspace>("/api/workspaces", { method: "POST", body: JSON.stringify(body) }),
  updateWorkspace: (id: string, body: Omit<Workspace, "id" | "created_at" | "latest_run_id" | "archived" | "menu_off">) =>
    request<Workspace>(`/api/workspaces/${id}`, { method: "PUT", body: JSON.stringify(body) }),

  health: () => request<{ ok: boolean; env_changed?: boolean }>("/api/health"),

  // projects: a project is stored as a workspace
  projectOverview: () => request<{ projects: Record<string, { features: number; documents: number; latest_at: string | null }> }>("/api/projects/overview"),
  archiveProject: (id: string, archived: boolean) =>
    request<unknown>(`/api/projects/${id}/archive`, { method: "POST", body: JSON.stringify({ archived }) }),
  deleteProject: (id: string) => request<unknown>(`/api/projects/${id}`, { method: "DELETE" }),
  projectSettings: (id: string) => request<ProjectSettings>(`/api/projects/${id}/settings`),
  saveProjectSettings: (id: string, own: OwnSettings) =>
    request<ProjectSettings>(`/api/projects/${id}/settings`, { method: "PUT", body: JSON.stringify(own) }),
  checkJira: (id: string, settings: OwnSettings, release: string) =>
    request<JiraCheck>(`/api/projects/${id}/settings/check-jira`, { method: "POST", body: JSON.stringify({ settings, release }) }),
  checkSwagger: (id: string, url: string) =>
    request<{ name: string; operations: number }>(`/api/projects/${id}/settings/check-swagger`, { method: "POST", body: JSON.stringify({ url }) }),
  jiraFeatures: (id: string, release: string, refresh = false) =>
    request<{ mock: boolean; truncated: boolean; items: JiraFeature[] }>(`/api/projects/${id}/jira-features?release=${release}&refresh=${refresh}`),
  addJiraFeatures: (id: string, release: string, keys: string[]) =>
    request<{ ids: string[]; added: number }>(`/api/projects/${id}/jira-features`, { method: "POST", body: JSON.stringify({ release, keys }) }),
  masterPrompt: (id: string) => request<MasterPrompt>(`/api/projects/${id}/prompt`),
  saveMasterPrompt: (id: string, text: string, documents: Record<string, string>, sections: Record<string, Record<string, string>>) =>
    request<MasterPrompt>(`/api/projects/${id}/prompt`, { method: "PUT", body: JSON.stringify({ text, documents, sections }) }),
  writePlan: (fid: string) => request<WritePlan>(`/api/library/features/${fid}/write`),
  writeDocuments: (fid: string, codes: string[], model: string | null, feedback = "", repositories: string[] | null = null) =>
    request<{ run_id: string }>(`/api/library/features/${fid}/write`, { method: "POST", body: JSON.stringify({ codes, model, feedback, repositories }) }),
  featurePrompts: (fid: string) => request<FeaturePrompts>(`/api/library/features/${fid}/prompts`),
  saveFeatureMaster: (fid: string, text: string) => request<FeaturePrompts>(`/api/library/features/${fid}/prompts`, { method: "PUT", body: JSON.stringify({ text }) }),
  saveFeaturePrompt: (fid: string, docKey: string, body: { extra: string; sections: Record<string, string> }) =>
    request<FeaturePrompts>(`/api/library/features/${fid}/prompts/${docKey}`, { method: "PUT", body: JSON.stringify(body) }),
  rovoRequest: (fid: string, code: string) =>
    request<{ text: string; jira_keys: string[]; can_save: boolean; jira_url: string | null }>(`/api/library/features/${fid}/documents/${code}/rovo-request`),
  pasteDocument: (fid: string, code: string, markdown: string) =>
    request<{ id: string; version: number; run_id: string }>(`/api/library/features/${fid}/documents/${code}/paste`, { method: "POST", body: JSON.stringify({ markdown }) }),
  saveMenu: (id: string, items: { id: string; parent_id: string | null }[]) =>
    request<{ saved: number }>(`/api/projects/${id}/site/menu`, { method: "PUT", body: JSON.stringify({ items }) }),
  setParent: (fid: string, parent_id: string | null) =>
    request<{ id: string }>(`/api/library/features/${fid}/parent`, { method: "PUT", body: JSON.stringify({ parent_id }) }),
  site: (id: string, approved: boolean) => request<Site>(`/api/projects/${id}/site?approved=${approved}`),
  searchSite: (id: string, q: string, approved: boolean) =>
    request<{ hits: SiteHit[] }>(`/api/projects/${id}/site/search?${new URLSearchParams({ q, approved: String(approved) })}`),
  setReleases: (wsId: string, releases: string[]) =>
    request<Workspace>(`/api/workspaces/${wsId}/releases`, { method: "PUT", body: JSON.stringify({ releases }) }),
  run: (runId: string) => request<Run>(`/api/runs/${runId}`),
  startStage: (runId: string, stageNo: number, modelOverride: string | null, inputs?: Record<string, unknown>) =>
    request<{ status: string }>(`/api/runs/${runId}/stages/${stageNo}/start`, {
      method: "POST",
      body: JSON.stringify({ model_override: modelOverride, inputs: inputs ?? null }),
    }),
  stopStage: (runId: string, stageNo: number) =>
    request<{ status: string }>(`/api/runs/${runId}/stages/${stageNo}/stop`, { method: "POST" }),
  reopenStage: (runId: string, stageNo: number) =>
    request<{ stale: number[] }>(`/api/runs/${runId}/stages/${stageNo}/reopen`, { method: "POST" }),
  /** The activity of a run after `after`, and its steps as they are now. */
  runLog: async (runId: string, after: number): Promise<{ run: Run | null; events: StageEvent[] }> => {
    const out: { run: Run | null; events: StageEvent[] } = { run: null, events: [] };
    for (;;) {      // the server sends at most 500 at a time
      const res = await fetch(`/api/runs/${runId}/events?follow=false&after=${out.events[out.events.length - 1]?.seq ?? after}`, { headers: { "X-User": currentUser() } });
      if (!res.ok) throw new ApiError(res.status, `Request failed (${res.status})`);
      let n = 0;
      for (const block of (await res.text()).split("\n\n")) {
        const data = /^data: (.*)$/m.exec(block)?.[1];
        if (!data) continue;
        if (/^event: run$/m.test(block)) out.run = JSON.parse(data);
        else { out.events.push(JSON.parse(data)); n += 1; }
      }
      if (n < 500) return out;
    }
  },
  eventsUrl: (runId: string) => `/api/runs/${runId}/events`,

  previewImport: (runId: string, body: { text: string; browse_items: BrowseItem[]; split_commas: boolean },
    signal?: AbortSignal) =>
    request<ImportPreview>(`/api/runs/${runId}/imports/preview`, { method: "POST", body: JSON.stringify(body), signal }),
  browseJira: (runId: string, q: string, release: string) => {
    const p = new URLSearchParams({ q });
    if (release) p.set("release", release);
    return request<BrowseResult>(`/api/runs/${runId}/imports/browse?${p}`);
  },
  featuresByRelease: (runId: string, refresh = false) =>
    request<FeaturesByRelease>(`/api/runs/${runId}/imports/by-release?refresh=${refresh}`),
  createImport: (runId: string, body: { name: string; text: string; browse_items: BrowseItem[]; split_commas: boolean; files_only: boolean }) =>
    request<{ batch_id: string }>(`/api/runs/${runId}/imports`, { method: "POST", body: JSON.stringify(body) }),
  listImports: (workspaceId: string) => request<ImportBatchSummary[]>(`/api/workspaces/${workspaceId}/imports`),
  getImport: (batchId: string) => request<ImportBatch>(`/api/imports/${batchId}`),
  // members and identity
  members: (wsId: string) => request<{ roles: RoleName[]; members: Member[]; everywhere: (Member & { is_admin: boolean })[] }>(`/api/workspaces/${wsId}/members`),
  saveMember: (wsId: string, m: Member) =>
    request<Member>(`/api/workspaces/${wsId}/members`, { method: "PUT", body: JSON.stringify(m) }),
  removeMember: (wsId: string, user: string) => request<unknown>(`/api/workspaces/${wsId}/members/${encodeURIComponent(user)}`, { method: "DELETE" }),

  // workflow
  check: (runId: string, n: number) => request<{ problems: string[]; can_proceed: boolean }>(`/api/runs/${runId}/stages/${n}/check`),
  confirm: (runId: string, n: number) => request<unknown>(`/api/runs/${runId}/stages/${n}/confirm`, { method: "POST" }),
  /** Finish a step although something is missing. Returns what was decided. */
  proceed: (runId: string, n: number) => request<{ decided: string[] }>(`/api/runs/${runId}/stages/${n}/proceed`, { method: "POST" }),
  finishWithoutPublishing: (runId: string) => request<{ started: boolean }>(`/api/runs/${runId}/finish-without-publishing`, { method: "POST" }),
  decide: (runId: string, n: number, body: { decision: string; comment: string; return_to?: number | null; documents?: string[]; accept_problems?: boolean }) =>
    request<{ returned_to: number | null }>(`/api/runs/${runId}/gates/${n}/decision`, { method: "POST", body: JSON.stringify(body) }),
  approvals: (runId: string) => request<Approval[]>(`/api/runs/${runId}/approvals`),
  baseline: (runId: string, id: string) => request<{ id: string; version: number; status: string; fingerprint: string; snapshot: any }>(`/api/runs/${runId}/baselines/${id}`),

  // feature master and documents, independent of runs
  masterFeatures: (workspaceId?: string | null) =>
    request<{ features: MasterFeature[] }>(`/api/library/features${workspaceId ? `?workspace_id=${workspaceId}` : ""}`),
  addMasters: (workspaceId: string, category: string, lines: string[]) =>
    request<{ added: { id: string; name: string }[]; skipped: { input: string; reason: string }[] }>("/api/library/features",
      { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, category, lines }) }),
  renameMaster: (id: string, name: string) => request<unknown>(`/api/library/features/${id}`, { method: "PATCH", body: JSON.stringify({ name }) }),
  deleteMaster: (id: string) => request<unknown>(`/api/library/features/${id}`, { method: "DELETE" }),
  libraryDocuments: (workspaceId?: string | null) =>
    request<{ documents: LibraryDoc[] }>(`/api/library/documents${workspaceId ? `?workspace_id=${workspaceId}` : ""}`),
  deleteDocuments: (ids: string[]) => request<{ deleted: number }>("/api/library/documents/delete", { method: "POST", body: JSON.stringify({ ids }) }),
  zipDocuments: async (ids: string[]) => {
    const res = await fetch("/api/library/documents/zip", { method: "POST", headers: { "Content-Type": "application/json", "X-User": currentUser() },
      body: JSON.stringify({ ids }) });
    if (!res.ok) throw new ApiError(res.status, `The download failed (${res.status}).`);
    return res.blob();
  },
  createDocuments: (workspaceId: string, featureIds: string[]) =>
    request<{ run_id: string }>("/api/library/runs", { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, feature_ids: featureIds }) }),
  quickRuns: (wsId: string) => request<{ items: QuickRun[]; document_types: DocType[]; example_needs_consent: boolean }>(`/api/library/quick?workspace_id=${wsId}`),
  quickRun: (runId: string) => request<QuickResult>(`/api/library/quick/${runId}`),
  createWithoutJira: (body: QuickRequest & { workspace_id: string; allow_example: boolean }) =>
    request<{ run_id: string }>("/api/library/quick", { method: "POST", body: JSON.stringify(body) }),
  resumeQuick: (runId: string) => request<unknown>(`/api/library/quick/${runId}/resume`, { method: "POST" }),
  workspaceRuns: (wsId: string, kind?: RunKind) => request<{ runs: RunSummary[] }>(`/api/library/workspaces/${wsId}/runs${kind ? `?kind=${kind}` : ""}`),
  /** Meetings of the project as sources of a run (step 6); PUT only while step 6 waits for review. */
  meetingSources: (wsId: string, runId: string) => request<MeetingSources>(`/api/workspaces/${wsId}/runs/${runId}/meeting-sources`),
  setMeetingSources: (wsId: string, runId: string, meetingIds: string[], featureId: string | null) =>
    request<MeetingSources & { added: number; removed: number }>(`/api/workspaces/${wsId}/runs/${runId}/meeting-sources`, send("PUT", { meeting_ids: meetingIds, ...(featureId ? { feature_id: featureId } : {}) })),
  selectFeatures: (runId: string, add: string[], remove: string[]) =>
    request<unknown>(`/api/runs/${runId}/features/selection`, { method: "PUT", body: JSON.stringify({ add, remove }) }),

  // steps 3-5
  features: (runId: string) => request<{ features: Feature[]; document_types: DocType[] }>(`/api/runs/${runId}/features`),
  possibleIssues: (runId: string, fid: string, q: string, refresh = false) =>
    request<IssueSearch>(`/api/runs/${runId}/features/${fid}/issues?q=${encodeURIComponent(q)}${refresh ? "&refresh=true" : ""}`),
  resolve: (runId: string, fid: string, body: { action: string; key?: string; keys?: string[]; name?: string }) =>
    request<Feature>(`/api/runs/${runId}/features/${fid}/resolve`, { method: "POST", body: JSON.stringify(body) }),
  setActions: (runId: string, ids: string[], action: string, acknowledge = false) =>
    request<unknown>(`/api/runs/${runId}/features/actions`, { method: "PATCH", body: JSON.stringify({ feature_ids: ids, action, acknowledge }) }),
  setExisting: (runId: string, fid: string, path: string | null) =>
    request<Feature>(`/api/runs/${runId}/features/${fid}/existing-docs`, { method: "POST", body: JSON.stringify({ path }) }),
  setDocuments: (runId: string, body: { feature_ids: string[]; mode: string; documents?: string[]; add_dependencies?: boolean }) =>
    request<unknown>(`/api/runs/${runId}/features/documents`, { method: "PUT", body: JSON.stringify(body) }),

  addDocumentType: (runId: string, body: { title: string; audience?: string; needs_code: boolean; select: boolean; feature_id?: string;
    sections: { title: string; guidance: string }[] }) =>
    request<DocType>(`/api/runs/${runId}/document-types`, { method: "POST", body: JSON.stringify(body) }),
  removeDocumentType: (runId: string, code: string) =>
    request<unknown>(`/api/runs/${runId}/document-types/${code}`, { method: "DELETE" }),

  // step 6
  repositories: (wsId: string) => request<Repo[]>(`/api/workspaces/${wsId}/repositories`),
  addRepositories: (wsId: string, kind: string, links: string[]) =>
    request<{ added: Repo[]; skipped: { input: string; reason: string }[] }>(`/api/workspaces/${wsId}/repositories/bulk`,
      { method: "POST", body: JSON.stringify({ kind, links }) }),
  removeRepository: (wsId: string, id: string) => request<unknown>(`/api/workspaces/${wsId}/repositories/${id}`, { method: "DELETE" }),
  repoBranches: (wsId: string, id: string) =>
    request<{ branches: string[]; dates: Record<string, string | null>; mock: boolean; error: string | null }>(`/api/workspaces/${wsId}/repositories/${id}/branches`),
  setRepoBranch: (runId: string, id: string, branch: string | null) =>
    request<Repo & { applied: number; kept: number }>(`/api/runs/${runId}/repositories/${id}/branch`, { method: "PUT", body: JSON.stringify({ branch }) }),
  sources: (runId: string) => request<{ features: FeatureSources[]; shared_postman: Postman[] }>(`/api/runs/${runId}/sources`),
  toggleSources: (runId: string, ids: string[], included: boolean) =>
    request<unknown>(`/api/runs/${runId}/sources`, { method: "PATCH", body: JSON.stringify({ ids, included }) }),
  addSource: (runId: string, fid: string, url: string) =>
    request<unknown>(`/api/runs/${runId}/features/${fid}/sources`, { method: "POST", body: JSON.stringify({ url }) }),
  addSources: (runId: string, fid: string, links: string[], docType: string) =>
    request<{ added: SourceRow[]; skipped: { input: string; reason: string }[] }>(`/api/runs/${runId}/features/${fid}/sources/bulk`,
      { method: "POST", body: JSON.stringify({ links, doc_type: docType || null }) }),
  uploadSource: (runId: string, fid: string, file: File, docType: string) =>
    request<SourceRow>(`/api/runs/${runId}/features/${fid}/source-files?${new URLSearchParams({ name: file.name, ...(docType ? { doc_type: docType } : {}) })}`,
      { method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" } }),
  removeFile: (runId: string, fid: string, id: string) => request<unknown>(`/api/runs/${runId}/features/${fid}/source-files/${id}`, { method: "DELETE" }),
  /** ids null: every feature of the run. */
  setFilesOnly: (runId: string, ids: string[] | null, filesOnly: boolean) =>
    request<{ changed: number; undecided: string[]; discover_again: boolean }>(`/api/runs/${runId}/features/files-only`, { method: "PUT", body: JSON.stringify({ feature_ids: ids, files_only: filesOnly }) }),
  setSourceType: (runId: string, id: string, docType: string) =>
    request<SourceRow>(`/api/runs/${runId}/sources/${id}/type`, { method: "PUT", body: JSON.stringify({ doc_type: docType }) }),
  chooseBranch: (runId: string, frId: string, body: { included?: boolean; branch?: string }) =>
    request<unknown>(`/api/runs/${runId}/feature-repos/${frId}`, { method: "PUT", body: JSON.stringify(body) }),
  addPostman: (runId: string, body: { feature_id: string | null; url?: string; text?: string }) =>
    request<Postman>(`/api/runs/${runId}/postman`, { method: "POST", body: JSON.stringify(body) }),
  togglePostman: (runId: string, id: string, included: boolean) =>
    request<Postman>(`/api/runs/${runId}/postman/${id}`, { method: "PATCH", body: JSON.stringify({ included }) }),
  acknowledge: (runId: string, fid: string, expectation: string, reason: string) =>
    request<unknown>(`/api/runs/${runId}/features/${fid}/missing-acks`, { method: "POST", body: JSON.stringify({ expectation, reason }) }),

  // steps 8-10
  extracted: (runId: string, withText = false) =>
    request<{ features: { feature: { id: string; label: string }; documents: ExtractedDoc[] }[] }>(`/api/runs/${runId}/extracted?with_text=${withText}`),
  ocr: (runId: string) => request<OcrState>(`/api/runs/${runId}/ocr`),
  scannedPage: (runId: string, docId: string, page: number | null) => `/api/runs/${runId}/extracted/${docId}/page?page=${page ?? 1}`,
  snippet: (runId: string, id: string) => request<Snippet>(`/api/runs/${runId}/snippets/${encodeURIComponent(id)}`),
  requirements: (runId: string) => request<{ features: FeatureRequirements[] }>(`/api/runs/${runId}/requirements`),
  editRequirements: (runId: string, body: { ids: string[]; status?: string; statement?: string; note?: string }) =>
    request<unknown>(`/api/runs/${runId}/requirements`, { method: "PATCH", body: JSON.stringify(body) }),
  decideConflict: (runId: string, fid: string, index: number, body: { resolution: string; prefer?: string; note?: string }) =>
    request<unknown>(`/api/runs/${runId}/features/${fid}/conflicts/${index}`, { method: "POST", body: JSON.stringify(body) }),
  clarifications: (runId: string) => request<Clarifications>(`/api/runs/${runId}/clarifications`),
  clarify: (runId: string, fid: string, body: ClarifyBody) =>
    request<{ id: string; req_id: string | null; source: string }>(`/api/runs/${runId}/features/${fid}/clarifications`, { method: "POST", body: JSON.stringify(body) }),
  reopenQuestion: (runId: string, id: string) => request<unknown>(`/api/runs/${runId}/clarifications/${id}`, { method: "DELETE" }),

  // steps 11-19
  analysis: (runId: string) => request<{ features: AnalysisRow[] }>(`/api/runs/${runId}/analysis`),
  documents: (runId: string) => request<{ documents: DocMeta[] }>(`/api/runs/${runId}/documents`),
  document: (runId: string, id: string) => request<DocFull>(`/api/runs/${runId}/documents/${id}`),
  documentUrl: (runId: string, id: string) => `/api/runs/${runId}/documents/${id}/download`,
  diagramUrl: (runId: string, name: string) => `/api/runs/${runId}/diagrams/${encodeURIComponent(name)}`,
  reviewDocument: (runId: string, id: string, decision: string, comment = "", acceptProblems = false) =>
    request<DocMeta>(`/api/runs/${runId}/documents/${id}/review`, { method: "POST", body: JSON.stringify({ decision, comment, accept_problems: acceptProblems }) }),
  editDocument: (runId: string, id: string, markdown: string, comment = "", approve = false) =>
    request<DocFull>(`/api/runs/${runId}/documents/${id}/markdown`, { method: "PUT", body: JSON.stringify({ markdown, comment, approve }) }),
  gap: (runId: string) => request<GapOverview>(`/api/runs/${runId}/gap`),
  gapProgress: (runId: string) => request<{ features: Record<string, GapLive> }>(`/api/runs/${runId}/gap/progress`),
  gapResults: (runId: string, fid: string) => request<{ items: GapResult[] }>(`/api/runs/${runId}/gap/${fid}`),
  startGap: (runId: string, fid: string, body: { repositories?: { id: string; branch: string }[]; words?: string[]; limit?: number; requirements?: string[]; playwright?: boolean; model: string | null }) =>
    request<{ started: boolean }>(`/api/runs/${runId}/gap/${fid}`, { method: "POST", body: JSON.stringify(body) }),
  gapBranches: (runId: string, fid: string) =>
    request<{ repositories: Record<string, { branch: string | null; why: string; candidates: string[] }> }>(`/api/runs/${runId}/gap/${fid}/branches`),
  stopGap: (runId: string, fid: string) => request<GapLive>(`/api/runs/${runId}/gap/${fid}/stop`, { method: "POST" }),
  overrideGapResult: (runId: string, fid: string, reqId: string, classification: string | null, note: string) =>
    request<GapResult>(`/api/runs/${runId}/gap/${fid}/${encodeURIComponent(reqId)}`, { method: "PATCH", body: JSON.stringify({ classification, note }) }),
  playwright: (runId: string) => request<UiOverview>(`/api/runs/${runId}/playwright`),
  playwrightProgress: (runId: string) => request<{ features: Record<string, UiLive> }>(`/api/runs/${runId}/playwright/progress`),
  playwrightPages: (runId: string, fid: string) => request<UiPages>(`/api/runs/${runId}/playwright/${fid}`),
  configurePlaywright: (runId: string, fid: string, config: UiConfig) => request<UiFeature>(`/api/runs/${runId}/playwright/${fid}/config`, send("PUT", config)),
  explorePortal: (runId: string, fid: string, manual: boolean) => request<{ started: boolean }>(`/api/runs/${runId}/playwright/${fid}/explore`, send("POST", { manual })),
  stopPlaywright: (runId: string, fid: string) => request<UiLive>(`/api/runs/${runId}/playwright/${fid}/stop`, { method: "POST" }),
  playwrightManual: (runId: string, fid: string) => request<UiFeature>(`/api/runs/${runId}/playwright/${fid}/manual`, { method: "POST" }),
  signIns: (id: string) => request<{ roles: SignInState[]; not_installed: string | null; window: boolean }>(`/api/projects/${id}/sign-in`),
  startSignIn: (id: string, portal: string, role: string, window: boolean) => request<SignInView>(`/api/projects/${id}/sign-in`, send("POST", { portal, role, window })),
  lookSignIn: (id: string, sid: string, seen: string) => request<SignInView>(`/api/projects/${id}/sign-in/${sid}?seen=${seen}`),
  actSignIn: (id: string, sid: string, act: SignInAct) => request<SignInView>(`/api/projects/${id}/sign-in/${sid}/act`, send("POST", act)),
  saveSignIn: (id: string, sid: string, anyway: boolean) => request<{ roles: SignInState[] }>(`/api/projects/${id}/sign-in/${sid}/save`, send("POST", { anyway })),
  closeSignIn: (id: string, sid: string) => request<{ closed: boolean }>(`/api/projects/${id}/sign-in/${sid}`, { method: "DELETE", keepalive: true }),
  asVisitor: (id: string, portal: string, role: string) => request<{ roles: SignInState[] }>(`/api/projects/${id}/sign-in/visitor`, send("POST", { portal, role })),
  ticketDraft: (runId: string, fid: string, id: string) => request<TicketDraft>(`${gapItem(runId, fid, id)}/ticket`),
  createTicket: (runId: string, fid: string, id: string, body: { title: string; description: string; criteria: string[]; evidence: string; picture: boolean; parent: string | null; again: boolean }) =>
    request<{ warning: string | null }>(`${gapItem(runId, fid, id)}/ticket`, send("POST", body)),
  similarTickets: (runId: string, fid: string, id: string, words: string, closed: boolean) =>
    request<{ rows: SimilarTicket[]; words: string; error: string | null; mock: boolean }>(`${gapItem(runId, fid, id)}/similar?${new URLSearchParams({ words, closed: String(closed) })}`),
  linkTicket: (runId: string, fid: string, id: string, body: { key: string; url?: string; other?: boolean }) => request<GapResult>(`${gapItem(runId, fid, id)}/link`, send("POST", body)),
  dismissGap: (runId: string, fid: string, id: string, why: string, reason: string) => request<GapResult>(`${gapItem(runId, fid, id)}/dismiss`, send("POST", { why, reason })),
  undoGapAction: (runId: string, fid: string, id: string, action: string) => request<GapResult>(`${gapItem(runId, fid, id)}/actions/${action}`, { method: "DELETE" }),
  refreshTickets: (runId: string, fid: string) => request<{ asked: number; found: number }>(`/api/runs/${runId}/gap/${fid}/tickets/refresh`, { method: "POST" }),
  ticketSettings: (id: string) => request<TicketSettings>(`/api/projects/${id}/tickets`),
  ticketProject: (id: string, key: string, type?: string) => request<TicketProject>(`/api/projects/${id}/tickets/jira/${encodeURIComponent(key)}${type ? `?type_id=${type}` : ""}`),
  saveTicketSettings: (id: string, body: { on: boolean; tool: string; project: string; type_id: string; labels: string[]; fields: Record<string, string>; under_feature: boolean }) =>
    request<TicketSettings>(`/api/projects/${id}/tickets`, send("PUT", body)),
  gapReportUrl: (runId: string, fid: string) => `/api/runs/${runId}/gap/${fid}/report.md`,
  /** Write these documents again and go on to step 15. Without items: only bring the steps after 12 up to date. */
  regenerate: (runId: string, items: { feature_id: string; code: string }[], feedback = "", model: string | null = null, repositories: string[] | null = null) =>
    request<unknown>(`/api/runs/${runId}/regenerate`, { method: "POST", body: JSON.stringify({ items, feedback, model, repositories }) }),
  publication: (runId: string) => request<PublicationInfo | null>(`/api/runs/${runId}/publication`),
  publicationFile: async (runId: string, path: string) => {
    const r = await fetch(`/api/runs/${runId}/publication/file?path=${encodeURIComponent(path)}`, { headers: { "X-User": currentUser() } });
    if (!r.ok) throw new ApiError(r.status, "Could not load the file.");
    return r.text();
  },
  publicationFileUrl: (runId: string, path: string) => `/api/runs/${runId}/publication/file?path=${encodeURIComponent(path)}`,
  bundleUrl: (runId: string) => `/api/runs/${runId}/publication/bundle.zip`,
  reportUrl: (runId: string) => `/api/runs/${runId}/report.md`,
  refreshPr: (runId: string) => request<{ pr_state: string | null; conflict: string | null }>(`/api/runs/${runId}/publication/refresh`, { method: "POST" }),
  changes: (runId: string) => request<{ events: ChangeEvent[]; schedule_minutes: number; mock: boolean }>(`/api/runs/${runId}/changes`),
  dismissChanges: (runId: string, ids: string[], reason: string) =>
    request<unknown>(`/api/runs/${runId}/changes/dismiss`, { method: "POST", body: JSON.stringify({ ids, reason }) }),
  updateRun: (runId: string, event_ids: string[]) =>
    request<{ run_id: string; features: string[] }>(`/api/runs/${runId}/update-run`, { method: "POST", body: JSON.stringify({ event_ids }) }),
  mockSimulateChange: () => request<{ changed: string[] }>(`/api/dev/mock/simulate-change`, { method: "POST" }),
  mockMergePr: (n: number) => request<unknown>(`/api/dev/mock/merge-pr/${n}`, { method: "POST" }),

  setEntriesFilesOnly: (batchId: string, ids: string[], filesOnly: boolean) =>
    request<unknown>(`/api/imports/${batchId}/entries`, { method: "PATCH", body: JSON.stringify({ entry_ids: ids, files_only: filesOnly }) }),
  toggleEntries: (batchId: string, entryIds: string[], included: boolean) =>
    request<{ included_total: number }>(`/api/imports/${batchId}/entries`, {
      method: "PATCH", body: JSON.stringify({ entry_ids: entryIds, included }),
    }),
  modelHealth: (alias: string) => request<{ ok: boolean; detail: string }>(`/api/llm/models/${encodeURIComponent(alias)}/health`, { method: "POST" }),
  models: (params: { workspaceId?: string; /** With a policy that is not saved yet: whose document types to list. */ projectId?: string; allowOnline?: boolean; classification?: string }) => {
    const q = new URLSearchParams();
    if (params.workspaceId) q.set("workspace_id", params.workspaceId);
    if (params.projectId) q.set("project_id", params.projectId);
    if (params.allowOnline !== undefined) q.set("allow_online", String(params.allowOnline));
    if (params.classification) q.set("data_classification", params.classification);
    return request<ModelsResponse>(`/api/llm/models?${q}`);
  },
  routes: () => request<Record<string, string[]>>("/api/llm/routes"),
  integrations: () => request<IntegrationInfo[]>("/api/integrations"),
};

const dop = (wsId: string) => `/api/projects/${wsId}/docops`;

/** Continuous documentation of a project (backend/app/docops/api.py): change detection, impact, checks and update proposals. */
export const docops = {
  overview: (wsId: string) => request<DocopsOverview>(dop(wsId)),
  proposals: (wsId: string, status?: ProposalStatus) => request<{ proposals: DocProposal[] }>(`${dop(wsId)}/proposals${status ? `?status=${status}` : ""}`),
  proposal: (wsId: string, id: string) => request<DocProposal>(`${dop(wsId)}/proposals/${id}`),
  decide: (wsId: string, id: string, decision: "approve" | "reject", note: string, codes?: string[]) =>
    request<{ status: string; run_id?: string; features?: string[] }>(`${dop(wsId)}/proposals/${id}/decision`, send("POST", { decision, note, ...(codes ? { codes } : {}) })),
  impact: (wsId: string, body: { repo: string; number?: number; files?: { path: string; status: string }[]; ref?: string; title?: string; propose: boolean }) =>
    request<{ check: DocCheck; impact: DocImpact; proposal: DocProposal | null }>(`${dop(wsId)}/impact`, send("POST", body)),
  scan: (wsId: string) => request<{ checked: string[]; proposals: number; note: string }>(`${dop(wsId)}/scan`, send("POST")),
  checks: (wsId: string, kind?: CheckKind) => request<{ checks: DocCheck[] }>(`${dop(wsId)}/checks${kind ? `?kind=${kind}` : ""}`),
  check: (wsId: string, id: string) => request<DocCheckFull>(`${dop(wsId)}/checks/${id}`),
  runCheck: (wsId: string, kind: "drift" | "contract" | "debt", body: { url?: string; environment?: string; spec?: string; propose?: boolean } = {}) =>
    request<{ check: DocCheckFull; proposal: DocProposal | null }>(`${dop(wsId)}/checks/${kind}`, send("POST", { propose: true, ...body })),
  reportUrl: (wsId: string, checkId: string) => `${dop(wsId)}/checks/${checkId}/report.md`,
  graph: (wsId: string, q: { focus?: string; depth?: number; types?: string[] } = {}) => {
    const p = new URLSearchParams();
    if (q.focus) { p.set("focus", q.focus); p.set("depth", String(q.depth ?? 2)); }
    if (q.types?.length) p.set("types", q.types.join(","));
    return request<DocGraph>(`${dop(wsId)}/graph${p.toString() ? `?${p}` : ""}`);
  },
  traceability: (wsId: string) => request<Traceability>(`${dop(wsId)}/traceability`),
  traceabilityUrl: (wsId: string) => `${dop(wsId)}/traceability.md`,
  templates: (wsId: string) => request<{ templates: EngTemplate[] }>(`${dop(wsId)}/templates`),
  addTemplates: (wsId: string, keys: string[]) => request<{ added: { key: string; code: string; title: string }[] }>(`${dop(wsId)}/templates`, send("POST", { keys })),
  packUrl: (wsId: string, kind: "traceability" | "release-notes" | "operations" | "tech-debt") => `${dop(wsId)}/packs/${kind}.md`,
};
