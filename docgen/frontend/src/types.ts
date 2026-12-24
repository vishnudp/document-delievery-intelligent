import type { MenuKey } from "./projectMenu";
export type StageStatus =
  | "locked" | "ready" | "running" | "awaiting_review" | "completed" | "failed" | "stale" | "cancelled";

export interface StageDef {
  no: number;
  key: string;
  title: string;
  kind: "stage" | "gate";
  summary: string;
  depends_on: number[];
  implemented: boolean;
  mode: "auto" | "input" | "gate";
  start_label: string;
  request_changes_to: number | null;
  reject_to: number | null;
  /** The number people see: "5", or "2a" for a step inside a stage of several (requirement runs). The engine uses `no`. */
  shown_no?: string;
  /** The stage a step belongs to, when the stage has several steps ("Choose the scope"). */
  part?: string;
  /** How many stages people see in a run of this kind. */
  stage_count?: number;
}

export interface StageRun {
  stage_no: number;
  stage_key: string;
  status: StageStatus;
  attempt: number;
  model_override: string | null;
  inputs: Record<string, any> | null;
  progress: StageProgress | null;
  output: Record<string, any> | null;
  warnings: string[];
  error: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface Run {
  id: string;
  workspace_id: string;
  status: string;
  created_at: string;
  /** The step that was opened for a change that was not made yet. */
  reopened: number | null;
  stages: StageRun[];
  kind?: RunKind;
}

export type Classification = "public" | "internal" | "confidential" | "restricted";

export interface LLMPolicy {
  allow_online: boolean;
  data_classification: Classification;
  route_overrides: Record<string, string>;
}

export interface Workspace {
  id: string;
  name: string;
  platform: string;
  description: string;
  releases: string[];
  docs_site_url: string;
  enabled_integrations: string[];
  llm_policy: LLMPolicy;
  created_at: string;
  archived: boolean;
  /** Items of its menu that are switched off (projectMenu.ts). */ menu_off: string[];
  latest_run_id: string | null;
  /** The newest requirements run (latest_run_id is the newest documentation run). */
  latest_requirements_run_id?: string | null;
}

export interface ModelInfo {
  alias: string;
  provider: string;
  model: string | null;
  locality: "local" | "online";
  configured: boolean;
  allowed: boolean;
  blocked_reason: string | null;
  routes: string[];
}

export interface ModelsResponse {
  models: ModelInfo[];
  online_allowed: boolean;
  online_reason: string;
  /** Who writes documents under this policy, and what of Rovo is set up (null: not part of this installation). */
  document_writer: string | null;
  /** What models are used for. `chain`: the automatic order; `now`: the same with the choice of the project; `models`: what can be chosen. */
  tasks: ModelTask[];
  /** Steps that use no model. */
  by_rules: { no: number; title: string }[];
  rovo: { installed: boolean; /** Signed in, but Atlassian does not let it work. */ refused?: string | null; email_set: boolean; token_set: boolean } | null;
}

/** `document`: one type of document (`where` is its letter). `by_model` false: it is built from approved data. */
export interface ModelTask { route: string; title: string; where: string; hint: string; chain: string[]; now: string[]; models: string[]; document?: boolean; by_model?: boolean }

export type AuthMode = "local" | "password";
/** Who is using the app, with their roles in every project. `user` null: not signed in. */
export interface OrganisationRef { id: string; name: string; active: boolean; /** Address of the picture. */ logo: string | null }
/** `address`: its part of public addresses, used when there are `several` organisations. `public_base`: everything before it. */
export interface OrganisationFace { logo: string | null; address: string | null; public_base: string; several: boolean }
export interface ProjectMenusState { items: { key: MenuKey; title: string; about: string; inside: MenuKey | null }[]; /** Delivery tabs that can be hidden one by one. */ tabs: { key: `delivery.${string}`; title: string }[]; projects: { id: string; name: string; archived: boolean; off: string[] }[] }
/** `is_admin`: of the organisation that is looked at. */
export interface Me { mode: AuthMode; user: string | null; display_name: string | null; is_admin: boolean; is_platform_admin: boolean; organisation: OrganisationRef | null; organisations: OrganisationRef[]; /** By project: keys of their roles, the names of those, and what they may do there (backend/app/roles.py). */ roles: Record<string, string[]>; titles: Record<string, string[]>; can: Record<string, string[]>; no_accounts?: boolean }
/** `manage`: this organisation may set the password and switch the sign-in off. */
export interface Account { user: string; display_name: string; is_admin: boolean; active: boolean; created_at: string; manage: boolean; /** In every project. */ roles: string[]; /** By project. */ projects: Record<string, string[]> }
export type ConnectionKind = "jira" | "confluence" | "github" | "postman" | "tickets";
export interface Connection { kind: ConnectionKind; connected: boolean; from: "own" | "server" | null; values: Record<string, string>; token: boolean; problem: string | null; by: string | null; at: string | null }
export interface Limits { projects: number | null; people: number | null; tokens_month: number | null; steps_at_once: number | null }
export interface OrganisationUse { projects: number; people: number; tokens_month: number }
export interface ModelName { alias: string; locality: string }
export interface Organisation extends OrganisationFace { id: string; name: string; uses_server: boolean; mock: boolean; limits: Limits; used: OrganisationUse; models: ModelName[]; connections: Connection[] }
export interface OrganisationEvent { at: string; actor: string; action: string; project: string | null; detail: Record<string, unknown> }
export interface PlatformOrganisation extends OrganisationFace {
  id: string; name: string; status: "active" | "paused"; uses_server: boolean; created_at: string; models: string[] | null; limits: Limits; used: OrganisationUse; connected: string[]; last_step_at: string | null;
  admins: { user: string; display_name: string }[];
}
export interface Platform { organisations: PlatformOrganisation[]; models: ModelName[]; admins: { user: string; display_name: string; active: boolean }[]; jobs_at_once: number; database: string; sign_in: boolean }
/** A model that was added in the app. `tenant_id` null: the platform releases it to the organisations it chooses. */
export interface AddedModel { id: string; tenant_id: string | null; alias: string; kind: "ollama" | "own" | "openai" | "anthropic"; model: string; address: string; locality: string; has_key: boolean; by_platform: boolean; created_by: string; created_at: string }
export interface NewModel { kind: AddedModel["kind"]; model: string; alias: string; address: string; token: string }
export interface PlatformModels {
  /** `installed` null: it does not run in Ollama here. */ models: { alias: string; model: string; locality: string; installed: boolean | null }[]; added: AddedModel[];
  installed: { name: string; size: number | null; parameters: string | null }[]; problem: string | null;
  downloads: { name: string; status: string; running: boolean; finished: boolean; error: string | null; done: number; total: number }[];
}
export interface RoleName { key: string; title: string }
/** `since`: where the role comes from. `changed`: it may do something else here than one level above. */
export interface RoleRow extends RoleName { can: string[]; since: "standard" | "organisation" | "project"; changed: boolean; locked: boolean; used: number }
export interface RolesState { level: "organisation" | "project"; permissions: { key: string; title: string; group: string }[]; roles: RoleRow[]; may_change: boolean; projects_that_differ: string[] }
export interface AccountList { accounts: Account[]; roles: RoleName[]; projects: { id: string; name: string; archived: boolean; roles: RoleName[] }[] }
export interface ShownVersion { id: string; run_id?: string; version: number; status: DocMeta["status"]; created_at?: string }
/** `mode` null: as the project. `choice`: a version id, "hidden", or null for the rule of the feature. */
export interface SiteVersionsFeature {
  id: string; name: string; mode: SiteRule | "hidden" | null;
  documents: { key: string; title: string; choice: string | null; versions: ShownVersion[]; team: ShownVersion | null; readers: ShownVersion | null }[];
}
export interface ConfluenceState {
  on: boolean; may_change: boolean; live: boolean; address: string | null;
  space: { id: string; key: string; name: string } | null; parent: { id: string; title: string; url: string } | null;
  features: { id: string; name: string; documents: { key: string; title: string; versions: ShownVersion[];
    /** What this app wrote last. */ page: { url: string; version_id: string; version: number; written_by: string; written_at: string } | null }[] }[];
}
export type SiteRule = "chosen" | "latest" | "approved";
export interface SiteVersions { mode: SiteRule; may_change: boolean; features: SiteVersionsFeature[] }
export interface PublicSite {
  on: boolean; /** Last part of the address, chosen per project. */ address: string; /** Everything before it. */ base: string; /** Where it is now. */ url: string | null;
  documents: string[]; types: { key: string; title: string; approved: number }[];
  pages: { feature: string; title: string; version: number }[];
  published_at: string | null; /** Approved documents changed since it was written. */ changed: boolean;
  /** The reading part is built. */ ready: boolean; folder: string;
}

export interface IntegrationInfo {
  name: string;
  mode: "live" | "mock";
}

export type EventLevel = "info" | "success" | "warning" | "error";

export interface StageProgress {
  pct: number | null;
  message: string;
  level: EventLevel;
  at: string;
}

export interface StageEvent {
  seq: number;
  stage_no: number;
  attempt: number;
  level: EventLevel;
  message: string;
  pct: number | null;
  data: Record<string, unknown>;
  at: string;
}

export type EntryStatus = "ready" | "needs_review" | "not_a_feature";

export interface ImportEntry {
  id?: string;
  position: number;
  kind: "name" | "jira_key" | "name_and_key" | "unsupported_url" | "invalid";
  status: EntryStatus;
  name: string | null;
  aliases: string[];
  jira_key: string | null;
  url: string | null;
  raw_values: string[];
  lines: number[];
  sources: string[];
  merged_count: number;
  notes: string[];
  possible_duplicate_of: number[];
  included: boolean;
  /** Uploaded files instead of Jira and Confluence. Not in a preview. */
  files_only?: boolean;
}

export interface ImportStats {
  lines_read: number;
  layout: string;
  items_found: number;
  from_browse: number;
  entries: number;
  features: number;
  duplicates_merged: number;
  ready: number;
  needs_review: number;
  not_a_feature: number;
  possible_duplicates: number;
  with_jira_key: number;
  name_only: number;
  included: number;
  similarity_checked?: boolean;
}

export interface ImportPreview {
  entries: ImportEntry[];
  stats: ImportStats;
}

export interface BrowseItem {
  key: string;
  summary: string | null;
}

export interface BrowseRow extends BrowseItem { type: string | null; status: string | null; fix_versions: string[] }

export type TicketKind = "story" | "task" | "improvement" | "hotfix" | "other";
export interface TicketRow extends BrowseRow { status_group: "todo" | "doing" | "done" | "other"; kind: TicketKind }
/** A ticket that no listed Epic contains. */
export interface LooseRow extends TicketRow { adhoc?: boolean; parent_key: string | null; parent_summary: string | null }
/** An Epic with its stories and tasks. */
export interface EpicRow extends TicketRow { adhoc?: boolean; children: TicketRow[] }

export interface FeaturesByRelease {
  mock: boolean;
  releases: { release: string; items: EpicRow[]; loose: LooseRow[]; error: string | null; mock: boolean; truncated: boolean }[];
  no_quarter: LooseRow[];
  children_error: string | null;
  children_truncated: boolean;
}

export interface BrowseResult {
  jql: string;
  mock: boolean;
  cached: boolean;
  items: BrowseRow[];
}

export interface ImportBatchSummary {
  id: string;
  name: string;
  status: "processing" | "saved" | "failed" | "superseded";
  stats: ImportStats | Record<string, never>;
  created_at: string;
  options: { split_commas?: boolean; files_only?: boolean };
  browse_count: number;
}

export interface ImportBatch extends ImportBatchSummary {
  raw_text: string;
  browse_items: BrowseItem[];
  entries: (ImportEntry & { id: string })[];
}

/* ---------------- steps 3-10 ---------------- */

export interface Member { user: string; display_name: string; roles: string[] }

export interface DocType { code: string; key: string; title: string; requires: string[]; needs_code: boolean; custom: boolean; optional: boolean }

/** Issues whose title has the words searched for (step 3). */
export interface IssueSearch { words: string; epics: EpicRow[]; tickets: LooseRow[]; mock: boolean; truncated: boolean; error: string | null }

/** One of several Jira issues documented as one feature. */
export interface FeatureIssue { key: string; summary: string | null; type: string | null; status: string | null; url: string | null }

export interface Candidate { key: string; summary: string | null; type: string | null; status: string | null; fix_versions: string[] }

export interface ExistingDocs {
  status: "found" | "not_found" | "not_checked" | "error";
  detail?: string;
  confirmed?: boolean;
  mock?: boolean;
  match?: { name: string; path: string; type: string; html_url?: string; confidence: number; method: string };
  documents?: Record<string, { path: string; url?: string; last_updated?: string | null }>;
  candidates?: { name: string; path: string; type: string; confidence: number; method: string }[];
}

/** A feature or platform topic that outlives runs. Document versions belong to it. */
export interface MasterFeature {
  id: string; workspace_id: string; releases: string[]; name: string; category: "product" | "other"; jira_key: string | null; jira_issues: FeatureIssue[]; created_by: string; created_at: string;
  /** Place in the docs site menu. */ parent_id: string | null; position: number | null;
  documents: number; versions: number; latest_at: string | null; runs: number;
}

export interface LibraryDoc {
  id: string; run_id: string; master_id: string | null; feature: string; code: string; doc_key: string; doc_title: string; title: string;
  version: number; latest: boolean; status: DocMeta["status"]; origin: DocMeta["origin"]; stale: boolean;
  created_by: string; created_at: string; workspace_id: string; workspace: string;
  /** A new version of it is being written now. */
  writing: boolean;
  /** The version that the team sees in the docs site. */
  on_site: boolean;
}

/** Settings of one project. null: the server's default is used. */
/** What Playwright may open (backend/app/domain/portals.py). */
export interface Portal { id: string; name: string; url: string; roles: { name: string; /** A session saved on the server. null: a visitor. */ sign_in: string | null }[] }
export interface UiStep { do: "open" | "click" | "type" | "choose"; on: string; value: string }
/** What Playwright does for one feature: whether, what for, and with which portal and role. */
export interface UiConfig {
  enabled: boolean; gapAnalysis: boolean; userManual: boolean; uiValidation: boolean; screenshotCapture: boolean; networkCapture: boolean;
  /** Empty: every portal and role of the project. */ where: { portal: string; roles: string[] }[]; paths: string[]; steps: UiStep[]; max_pages: number;
}
export interface UiLive {
  status: "none" | "running" | "done" | "stopped" | "failed"; error: string | null; progress: { opened?: number; most?: number; now?: string };
  read_at: string | null; screens: number; pages: number;
}
interface UiDoc { id: string; title: string; version: number; status: DocMeta["status"]; created_at: string }
export interface UiFeature extends UiLive {
  feature_id: string; master_id: string | null; label: string; name: string | null; config: UiConfig; /** Why the portal cannot be opened now. */ blocked: string | null;
  manual: (UiDoc & { on_site: boolean; /** The portal was opened again after this version. */ older: boolean }) | null; user_manual: (UiDoc & { run_id: string }) | null;
}
/** How a role of a portal is opened now. `missing`: it should be signed in, but nobody did that yet. */
export interface SignInState { portal: string; portal_name: string; role: string; state: "visitor" | "saved" | "missing"; at: string | null }
/** The portal's own page while somebody signs in. `asks`: what shows that the sign-in is not finished. `image`: null when it did not change. */
export interface SignInView { id: string; window: boolean; host: string; title: string; asks: "password" | "page" | "link" | null; filled: { user: boolean; password: boolean } | null; image: string | null; seen: string }
export type SignInAct = { do: "click"; x: number; y: number } | { do: "scroll"; x: number; y: number; by: number } | { do: "text" | "key"; text: string } | { do: "fill"; user: string; password: string } | { do: "back" | "reload" };
export interface UiOverview { not_installed: string | null; sign_ins: SignInState[]; window: boolean; portals: { id: string; name: string; url: string; roles: string[] }[]; features: UiFeature[] }
export interface UiPages {
  pages: { title: string; path: string; portal: string; role: string; ok: boolean; svg: string | null; problems: string[]; headings: string[]; buttons: string[]; fields: { name: string; kind: string }[]; step: UiStep | null }[];
  check: { good: number; total: number; rows: { screen: string; path: string; portal: string; role: string; ok: boolean; problems: string[]; step: string | null }[];
    calls: { method: string; path: string; status: number | null; in_code: boolean }[] | null } | null;
}

export interface OwnSettings {
  jira_project_keys: string[]; swagger_urls: string[]; portals: Portal[];
  jira_feature_jql: string | null; jira_release_jql: string | null; jira_child_jql: string | null; jira_extra_jql: string | null;
  docs_repo: string | null; docs_features_path: string | null; docs_base_branch: string | null; analysis_branch_policy: string | null;
  architecture_review_required: boolean | null; monitor_interval_minutes: number | null;
  analysis_max_files: number | null; system_max_files: number | null; document_source_chars: number | null; requirement_chunk_chars: number | null;
  requirement_mode: "quick" | "thorough" | null; requirement_limit: number | null;
}
export interface RequirementStats {
  mode?: "quick" | "thorough"; seconds?: number; documents?: number; read?: number; skipped?: Record<string, number>; left_out?: number;
  snippets?: number; candidates?: number; requirements?: number; conflicts?: number; dropped_batches?: number;
}
export type SettingKey = Exclude<keyof OwnSettings, "jira_project_keys" | "swagger_urls" | "portals">;
export interface ProjectSettings {
  own: OwnSettings; defaults: Record<SettingKey, string | number | boolean | null>; effective: Record<SettingKey, string | number | boolean | null>;
  connections: { name: string; live: boolean; address: string | null }[];
}
export interface JiraCheck { jql: string; error: string | null; mock: boolean; count: number; more: boolean; examples: { key: string; name: string | null }[] }
export interface JiraFeature { key: string; name: string | null; status: string | null; adhoc: boolean; in_list: boolean; documented: boolean }

export interface MasterPrompt {
  version: number; limit: number; default: string; text: string; documents: Record<string, string>; fixed: { before: string; after: string };
  history: { version: number; text: string; documents: Record<string, string>; sections: Record<string, Record<string, string>>; created_by: string; created_at: string }[];
  sections: Record<string, Record<string, string>>;
  document_types: { key: string; code: string; title: string; sections: PromptSection[] }[];
}
export interface PromptSection { key: string; title: string; guidance: string; diagram: string | null; /** Column headings, when the section is a table. */ table?: string[] | null }

/** Every document type of one feature, to write single ones. */
/** What would happen when documents are written again, for the question before it. */
export interface AgainPreview {
  documents: { feature_id: string; code: string; feature: string; title: string; by_model: boolean; /** Empty: nothing, so the saved text is used. */ changes: string[]; kept: boolean; model: string | null;
    version: number | null; /** The version whose text is used again. */ written: number | null; edited: boolean; /** A platform topic, whose repositories are chosen when it is created. */ topic: boolean;
    /** Analysed repositories to choose from; empty when the document does not use code. */ repositories: { repo: string; kind: string; branch: string | null; used: boolean }[]; unread: { repo: string; kind: string }[] }[];
  skipped: { title: string; why: string }[];
}

export interface WritePlan {
  documents: { code: string; doc_key: string; title: string; custom: boolean; changed_prompt: boolean; by_model: boolean; default_model: string | null;
    latest: { id: string; run_id: string; version: number; status: DocMeta["status"]; created_at: string; models: string[]; origin: DocMeta["origin"] } | null }[];
  why_not: string | null; run_id: string | null; feature_id: string | null; busy_step: number | null; jira_keys: string[]; default_model: string | null;
  models: { alias: string; locality: "local" | "online"; whole: boolean; blocked: string | null }[];
}
export interface FeaturePrompts {
  feature: string;
  /** default: the project's, with this feature filled in. own: written for this feature. */ master: { default: string; own: string | null; limit: number };
  documents: { code: string; doc_key: string; title: string; extra: string; project_extra: string;
    sections: { key: string; title: string; diagram: string | null; table?: string[] | null; default: string; own: string | null }[] }[];
}

export interface SiteDoc {
  id: string; run_id: string; key: string; code: string; title: string; version: number; status: DocMeta["status"]; path: string | null;
  updated_at: string; diagrams: number;
}
export interface SiteFeature {
  id: string; name: string; category: "product" | "other"; jira_key: string | null; releases: string[]; parent_id: string | null; place: number; summary: string | null; updated_at: string; documents: SiteDoc[];
}
export interface Site {
  /** Documents whose newest version is not the one shown. For the team only. */ waiting?: number;
  /** In the app always; on the public site when it has a logo. */ organisation?: { name: string; logo: string | null };
  project: { id: string; name: string; platform: string; description: string; docs_site_url: string };
  features: SiteFeature[]; empty: { id: string; name: string; category: "product" | "other"; parent_id: string | null; place: number }[];
  totals: { features: number; topics: number; documents: number; diagrams: number };
}
export interface SiteHit { feature_id: string; key: string; heading: string | null; text: string }

/** What a run makes: documentation of what was built (SRS, HLD, LLD …), or the requirements before development (BRD, PRD, FRS). Missing on older payloads: documentation. */
export type RunKind = "documentation" | "requirements";
export const kindOf = (r: { kind?: RunKind | null } | null | undefined): RunKind => (r?.kind === "requirements" ? "requirements" : "documentation");

/** Meetings recorded in Delivery, as sources of a run (step 6). */
export interface MeetingSources {
  features: { id: string; label: string }[];
  meetings: { id: string; title: string; kind: string; held_on: string; attendees: string[]; source: string; requirements: number; questions: number;
    feature_ids: string[]; all_features: boolean; chosen: boolean }[];
  editable: boolean;
}

export interface RunSummary { id: string; number: number; created_at: string; features: number; first_feature: string | null; quick: boolean; kind?: RunKind; status?: string }

/** Documents created without Jira, in one go. */
export interface QuickRequest {
  name: string; documents: string[]; notes: string; links: string[]; started_by?: string;
  repositories: { id: string; full_name?: string; branch: string }[];
}

export interface QuickRun {
  run_id: string; workspace_id: string; created_at: string; request: QuickRequest; status: "working" | "ready" | "stopped";
  stage_no: number; progress: { pct?: number | null; message?: string } | null; error: string | null;
}

export interface QuickResult extends QuickRun { master_id: string; documents: LibraryDoc[]; warnings: string[] }

export interface Feature {
  id: string;
  master_id: string | null;
  position: number;
  label: string;
  input_label: string;
  resolution: "resolved" | "ambiguous" | "unmatched" | "manual" | "excluded" | "error";
  jira_key: string | null;
  /** Several issues documented together; jira_key is then empty. */
  jira_issues: FeatureIssue[];
  name: string | null;
  issue_type: string | null;
  jira_status: string | null;
  fix_versions: string[];
  jira_updated: string | null;
  url: string | null;
  candidates: Candidate[];
  notes: string[];
  mock: boolean;
  /** Uploaded files instead of Jira and Confluence. */
  files_only: boolean;
  files: { id: string; title: string; doc_type: string; size: number | null }[];
  action: "create" | "update" | "skip" | null;
  action_ack: boolean;
  existing_docs: ExistingDocs;
  doc_mode: "all" | "recommended" | "custom" | null;
  documents: string[];
  recommendations: { code: string; recommended: boolean; reason: string }[];
  dependency_problems: Record<string, string[]>;
}

export interface SourceRow {
  id: string; category: string; doc_type: string; title: string; ref: string; external_id: string;
  version: string | null; mime: string | null; size: number | null; verification: "verified" | "suggested";
  relation: string; status: string; included: boolean; origin: string; mock: boolean;
}

export interface Repo { id: string; full_name: string; kind: string; default_branch: string | null; branch: string | null; status: string; detail: string; mock: boolean }

export interface FeatureRepo {
  id: string; repo: Repo; included: boolean; mapping: string; mapping_reason: string;
  candidates: { name: string; sha: string; date: string | null; category: string }[];
  selected_branch: string | null; selected_sha: string | null; commit_date: string | null;
  selection_method: string | null; rationale: string; needs_choice: boolean;
}

/** A Postman collection or a Swagger file. */
export interface Postman {
  id: string; format: "postman" | "swagger"; feature_id: string | null; name: string; origin: string; source_url: string | null;
  request_count: number; folders: string[]; included: boolean; redactions: number; mock: boolean;
}

export interface Expectation {
  key: string; label: string; mandatory: boolean; status: "met" | "missing" | "acknowledged";
  detail: string; action: string | null; ack_reason: string | null; ackable: boolean; can_continue: boolean;
}

export interface FeatureSources {
  feature: { id: string; label: string; documents: string[]; jira_key: string | null; files_only: boolean };
  sources: SourceRow[];
  repositories: FeatureRepo[];
  postman: Postman[];
  expectations: Expectation[];
}

export interface ExtractedDoc {
  id: string; code: string; title: string; kind: string; doc_type: string; status: string; extractor: string;
  text_chars: number; warnings: string[]; mock: boolean;
  sections: { id: string; heading: string; page: number | null; chars?: number; text?: string; /** Read from a scan: how sure the engine was, 0 to 1. */ ocr?: number | null }[];
}

export interface Requirement {
  id: string; req_id: string; type: string; statement: string;
  acceptance_criteria: { statement: string; citations: string[] }[];
  citations: string[]; evidence: { snippet: string; quote: string }[]; confidence: string;
  status: "proposed" | "accepted" | "rejected"; origin: "model" | "human";
  original: { statement: string } | null; edited_by: string | null; review_note: string;
}

export interface Conflict {
  statement: string; citations: string[]; requirements: string[]; confidence: string;
  resolution: "keep_all" | "prefer" | "open_question" | null; prefer?: string | null; note: string; decided_by?: string;
}

/** Clarify open questions (requirement runs, between steps 9 and 10). */
export type ClarifyChannel = "" | "meeting" | "email" | "call" | "chat" | "document" | "other";
export interface ClarifyBody {
  question: string; outcome: "answered" | "not_needed"; answer: string; answered_by?: string; channel?: ClarifyChannel; answered_on?: string;
  statement?: string; req_type?: "business" | "functional" | "non_functional" | "constraint";
}
export interface ClarifyAnswer extends Required<Omit<ClarifyBody, "question" | "statement" | "req_type">> {
  id: string; statement: string | null; req_type: string | null; req_id: string | null; recorded_by: string; source: string;
}
export interface Clarifications {
  features: { feature: { id: string; label: string }; questions: { question: string; asked: boolean; answer: ClarifyAnswer | null }[] }[];
  open: number; answered: number; why_locked: string | null; channels: ClarifyChannel[];
}

export interface FeatureRequirements {
  feature: { id: string; label: string };
  set: { status: string; conflicts: Conflict[]; open_questions: string[]; stats: RequirementStats;
         models: string[]; error: string | null } | null;
  requirements: Requirement[];
}

export interface Snippet { id: string; document: string; heading: string; page: number | null; text: string; extractor: string; mock: boolean; ocr?: number | null }
/** Reading of scanned pages on this server. */
export interface OcrState { on: boolean; ready: boolean; languages: string[]; names: string[]; missing: string[]; how: string | null }

export interface Approval { stage_no: number; decision: string; actor: string; roles: string[]; comment: string; return_to: number | null; at: string }

/* ---------------- steps 11-19 ---------------- */

export interface Endpoint { method: string; path: string; repo: string; file: string; line: number; handler: string;
  statuses: string[]; framework: string; code_section: string | null }
export interface Diagram { key: string; title: string; mermaid: string; basis?: string[] }

export interface AnalysisRow {
  feature: { id: string; label: string; action: string };
  status: string;
  repos: { repo: string; kind: string; sha: string; files_used?: number; files_scanned?: number; files_in_tree?: number;
           endpoints?: number; error?: string }[];
  files: { code: string; repo: string; path: string; why: string }[];
  endpoints: Endpoint[];
  data_models: { name: string; store: string | null; fields: string[]; file: string; line: number }[];
  client_calls: { method: string; path: string; file: string; line: number; repo: string }[];
  openapi: Record<string, any>;
  openapi_valid: boolean;
  openapi_errors: string[];
  reconciliation: { matched: any[]; only_in_code: any[]; only_in_postman: any[]; summary: string; /** "Swagger", "Postman" or both. */ against?: string };
  diagrams: Diagram[];
  change_impact: { since?: string; commits_by_file?: { repo: string; path: string; commits: number }[];
                   api_added?: string[]; api_removed?: string[]; recommended?: { code: string; reason: string }[] };
  warnings: string[];
  stats: Record<string, number>;
}

export interface Issue { severity: "error" | "warning"; check: string; message: string }

export interface DocMeta {
  id: string; feature_id: string; feature: string; code: string; doc_key: string; doc_title: string; title: string; version: number;
  status: "draft" | "approved" | "changes_requested" | "superseded" | "published"; origin: "model" | "system" | "human";
  citations: number; unknowns: number; open_questions: number; issues: Issue[]; reviewed_by: string | null;
  review_comment: string; stale: boolean; stale_reasons: { ref: string; detail: string }[];
  diagrams: { key: string; title: string; status: string; svg: string | null; error: string | null; mermaid: string }[];
  path: string; models: string[]; created_by: string; created_at: string;
}

export interface GapItem {
  requirement: string; classification: "implemented" | "partial" | "not_found" | "cannot_verify"; statement: string;
  citations: string[]; evidence_quote: string; confidence: string; verified: boolean;
  override: { classification: string; note: string; by: string } | null;
}

/** A requirement in the optional GAP analysis at the end. `words`: found by comparing words, not by the model. */
export interface GapResult extends Omit<GapItem, "classification"> {
  classification: GapItem["classification"] | "unchecked"; text: string; type: string; method: "model" | "words" | null; model: string | null; changed: boolean;
  /** What the running portal showed. null: not looked up. */ screen: { seen: boolean; screen?: string; path?: string; role?: string; svg?: string | null } | null;
  tickets: GapTicket[];
  /** Not counted as a gap, with the reason. */ dismissed: GapDismissed | null;
  /** Done for a similar requirement with another wording. A hint only. */ earlier: GapEarlier[];
}

export interface GapTicket { id: string; key: string; title: string; url: string | null; status: string | null; closed: boolean; tool: string; origin: "created" | "linked"; mock: boolean; by: string; at: string; found: string }
export interface GapDismissed { id: string; why: "false_positive" | "not_needed"; reason: string; by: string; at: string; found: string; earlier_run: boolean }
export type GapEarlier = GapTicket & GapDismissed & { text: string; kind: "ticket" | "dismissed" };
export interface TicketDraft {
  title: string; description: string; criteria: string[]; own_criteria: boolean; evidence: string; picture: string | null; parents: { key: string; name: string }[]; parent: string | null;
  where: { ready: boolean; tool: "jira" | "other"; name: string; why: string | null; type?: string; labels?: string[]; mock?: boolean };
}
export interface SimilarTicket { key: string; title: string; status: string | null; closed: boolean; type: string | null; updated: string | null; url: string | null; linked: boolean; shared: number | null; of: number }
export interface TicketSettings {
  on: boolean; tool: "jira" | "other"; project: { key: string; name: string } | null; type: { id: string; name: string } | null; labels: string[]; fields: Record<string, { name: string; value: string }>;
  under_feature: boolean; may_change: boolean; suggested_project: string | null; jira: { live: boolean; address: string | null }; other: { live: boolean; name: string } | null;
}
export interface TicketProject { key: string; name: string; may_create: boolean; types: { id: string; name: string }[];
  asked: { id: string; name: string; kind: "one" | "many" | "text" | "long" | "number" | "unknown"; options: { id: string; name: string }[] }[] }

export interface GapLive {
  status: "none" | "running" | "done" | "stopped" | "failed"; error: string | null;
  progress: { total?: number; done?: number; calls?: number; calls_done?: number; working?: number; seconds?: number; timed?: number; model?: string | null; asked_at?: string | null;
    phase?: "portal" | "reading" | "asking" | null; reading?: string[]; one_by_one?: boolean } | null;
}

export interface GapFeature extends GapLive {
  feature_id: string; label: string; requirements: number; files: number; has_code: boolean; waiting: number; checked_by_model: number;
  calls_all: number; calls_first: number; counts: Record<GapResult["classification"] | "by_words", number>;
  /** Gaps that were not dismissed, those of them with a ticket, and the dismissed results. */ actions: { gaps: number; with_ticket: number; dismissed: number };
  /** The code that is compared. Empty: none was read yet. */
  code_from: { id?: string | null; repo: string; branch: string | null; sha: string; date: string | null; mock: boolean; files: number | null }[];
  /** What to start the choice with. */
  repositories: { id: string; branch: string }[]; words: string[];
  /** Why "with Playwright" cannot be chosen. null: it can. */ playwright_blocked: string | null;
  /** Of the last analysis. null: none yet. */ playwright: { used: boolean; at: string | null; screens: number; error: string | null; looked_up: number; seen: number; note: string } | null;
  sdd: { id: string; title: string; version: number; status: DocMeta["status"]; created_at: string; implementation: boolean; by_gap: boolean } | null;
}

export interface GapOverview { available: boolean; first: number; features: GapFeature[]; seconds_per_call: Record<string, number> }

export interface DocFull extends DocMeta {
  markdown: string; open_question_list: string[]; gap: GapItem[] | null;
  /** It is the newest version, and this person may change or approve it. */ can_edit: boolean; can_approve: boolean;
  history: { id: string; version: number; status: string; origin: string; created_by: string; created_at: string; review_comment: string }[];
}

export interface PubFile { path: string; kind: "document" | "diagram"; action: "add" | "update" | "unchanged";
  bytes: number; sha256: string; diff: string; title: string; feature: string }

export interface PublicationInfo {
  id: string; status: string; repo: string; base_branch: string; base_sha: string | null; branch: string;
  files: PubFile[]; commit_sha: string | null; pr_number: number | null; pr_url: string | null; pr_state: string | null;
  rollback: { how?: string; commit_sha?: string; base_sha?: string }; error: string | null; mock: boolean;
  links: { broken: { file: string; link: string }[]; external: string[]; checked_files: number; nav?: string };
}

export interface ChangeEvent {
  id: string; feature_id: string; feature: string; check_id: string; source_kind: string; ref: string; title: string;
  old_fingerprint: string | null; new_fingerprint: string | null; verdict: "relevant" | "not_relevant" | "missing" | "decision";
  detail: string; affected_docs: { code: string; title: string; reason: string }[]; status: "open" | "dismissed" | "queued";
  update_run_id: string | null; detected_at: string;
}

/** Tokens and time of a group of model requests. `repeated` is part of `input`. */
export interface UsageSum { requests: number; input: number; output: number; repeated: number; tokens: number; seconds: number; rejected: number; estimated: number; unknown: number; models: string[] }
export interface UsageRank extends UsageSum { label: string; under: string; share: number; why: { tokens: number; text: string; less: string }[] }
export interface UsageDocument extends UsageSum { at: string; project: string; feature: string; document: string; is_document: boolean; version: number | null; state: string; sections: (UsageSum & { section: string })[] }
export interface UsageCost {
  id: string; name: string; provider: string; input_price: number; output_price: number; cached_price: number | null;
  later: { from: string; input: number; output: number } | null; input: number; input_cached: number; output: number; per_document: number | null;
}
export type UsageBy = "version" | "document" | "feature" | "section" | "step";
export interface Usage {
  total: UsageSum & { from_cache: number; median_seconds: number | null; slow_seconds: number | null; tokens_per_second: number | null; paid: { usd: number; requests: number; unpriced: number } };
  features: [string, string][]; documents_types: [string, string][]; ranking: Record<UsageBy, { more: number; rows: UsageRank[] }>;
  documents: UsageDocument[]; costs: UsageCost[]; prices: { checked: string; sources: Record<string, string> }; running: boolean;
  /** The part chosen, or null for all. */ part: UsagePartKey | null;
  /** Every part on its own, the largest first, whatever part is chosen. */ parts: UsagePart[];
}
export type UsagePartKey = "delivery" | "docs" | "assistant";
export interface UsagePart extends UsageSum {
  part: UsagePartKey; title: string; share: number; paid: { usd: number; requests: number; unpriced: number };
  why: { tokens: number; text: string; less: string }[]; purposes: UsageRank[]; projects: { label: string; tokens: number; share: number }[];
}
export interface LangfuseState {
  on: boolean; missing?: string[]; url?: string; waiting?: number; problem?: string | null; levels?: Record<string, number | null>;
  models?: { model: string; requests: number | null; p50: number | null; p95: number | null; tokens: number | null; speed: number | null; cost: number | null }[] | null;
}

// ------------------------------------------------------------------------------------------------ continuous documentation (backend/app/docops)

export type DocSeverity = "critical" | "high" | "medium" | "low";
export type CheckKind = "drift" | "contract" | "debt" | "impact";
export type ProposalStatus = "proposed" | "approved" | "rejected";
export interface DocTarget { feature_id: string | null; feature: string | null; code: string; title: string; reason: string; sections: string[]; chosen?: boolean; version_id?: string; status?: string }
export interface DocProposal {
  id: string; run_id: string; trigger: string; trigger_label: string; source_ref: string | null; title: string; detail: string; severity: DocSeverity | string;
  status: ProposalStatus; documents: DocTarget[]; decided_by: string | null; decided_at: string | null; decision_note: string | null;
  created_by: string | null; created_at: string | null;
  update: { run_id: string; step: number | null; status?: string; label: string; published: boolean } | null;
  counts: { requirements: number; apis: number; diagrams: number; tests: number; components: number; findings: number };
  /** Only when one proposal is read. */ impact?: Partial<DocImpact> & { findings?: DocFinding[] }; evidence?: Record<string, unknown>;
}
export interface DocCheck { id: string; kind: CheckKind; target: string; status: "ok" | "findings" | "failed"; summary: string; created_at: string; created_by: string | null; proposal_id: string | null }
export interface DocFinding { id: string; kind: string; severity: DocSeverity | string; title: string; detail: string; feature_id: string | null; feature: string | null; evidence?: Record<string, unknown>; documents: DocTarget[] }
export interface DocCheckResult { status: string; target: string; summary: string; stats?: Record<string, number>; findings: DocFinding[] }
export type DocCheckFull = DocCheck & { result?: DocCheckResult | null };
export interface DocImpact {
  repo: string; severity: string; summary: string;
  files: { path: string; status: string; kind: string; used: boolean; features: string[] }[];
  features: { feature_id: string; label: string; jira_key: string | null; files: string[]; kinds: string[] }[];
  components: { name: string; kind: string; why: string }[];
  apis: { api: string; change: string; file: string; feature: string | null }[];
  data_models: { name: string; change: string; file: string; feature: string | null }[];
  calls: { call: string; change: string; file: string; feature: string | null }[];
  requirements: { req_id: string; statement: string; feature: string | null }[];
  diagrams: { feature: string | null; key: string; title: string; why: string }[];
  tests: { key: string; title: string; why: string; source: string; feature: string | null }[];
  documents: DocTarget[]; untouched: string[];
}
export interface DocopsOverview {
  run: { id: string; name: string; created_at: string } | null; features: { id: string; label: string }[]; repos: string[];
  counts: { proposed: number; approved: number; rejected: number }; last_checks: Partial<Record<CheckKind, DocCheck | null>>;
  environments: { name: string; kind: string; url: string | null }[]; may: { decide: boolean; check: boolean; templates: boolean }; schedule_minutes: number;
}
export interface GraphNode { id: string; type: string; label: string; ref?: string | null; meta?: Record<string, unknown> | null }
export interface GraphEdge { from: string; to: string; kind: string }
export interface DocGraph { nodes: GraphNode[]; edges: GraphEdge[]; counts: Record<string, number>; run_id: string | null }
export interface Traceability { columns: (string | { key: string; title?: string; label?: string })[]; rows: (Record<string, unknown> | unknown[])[] }
export interface EngTemplate { key: string; title: string; group: string; description: string; sections: { title: string; guidance: string }[]; needs_code: boolean; added: boolean; code: string | null }
