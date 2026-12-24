/** The API of Delivery Intelligence (backend/app/delivery/api.py). */
import { request, send } from "../api";

export interface ModuleState { key: string; title: string; description: string; status: "available" | "planned"; phase: number; depends_on: string[]; on: boolean; reason: string }
export interface Profile { business_unit_id: string | null; operating_model: string; methodology: string; client: string; vendor: string; starts_on: string | null; ends_on: string | null; people: Record<string, string>; updated_by?: string; updated_at?: string | null }
export interface Metric { key: string; title: string; value: number | null; unit: string; formula: string; inputs: Record<string, unknown> }
export interface Evidence { ref: string; text: string }
export interface Finding { statement: string; severity: "info" | "warning" | "problem"; evidence: Evidence[] }
export interface AgentOutput {
  summary: string; findings: Finding[]; metrics: Metric[]; confidence: string; confidence_reason: string; assumptions: string[]; limitations: string[];
  data_quality: { records: number; completeness: number | null; sample_size: number; stale_share: number | null; conflicts: number; grade: string; notes: string[] };
  ai_generated: string[]; data_as_of: string | null; decisions: string[];
}
export interface AgentRun { id: string; agent: string; title: string; status: string; trigger: string; requested_by: string; input: Record<string, unknown>; error: string | null; attempts: number; created_at: string; finished_at: string | null; output?: AgentOutput | null; summary?: string }
export interface Overview {
  project: { id: string; name: string }; profile: Profile | null; modules: ModuleState[]; on: boolean; items: Record<string, number>; periods: number;
  decisions: { by_status: Record<string, number>; by_outcome: Record<string, number>; open: number }; can: string[]; data_health: AgentRun | null;
}
export interface Setting {
  key: string; title: string; kind: "bool" | "int" | "float" | "str" | "enum" | "list" | "map" | "tables"; group: string; choices: string[]; help: string; minimum: number | null; maximum: number | null;
  default: unknown; value: unknown; origin: string; set_here: boolean; locked_here: boolean; locked_above: string | null; chain: { level: string; value: unknown; locked: boolean; by: string; at: string }[];
}
export interface Period { id: string; kind: string; name: string; parent_id: string | null; starts_on: string | null; ends_on: string | null; status: string; goal: string; capacity_hours: number | null; source_system: string; items?: Record<string, number> }
export interface Item {
  id: string; key: string; kind: string; title: string; description: string; status: string; parent_id: string | null; period_id: string | null; quarter_id: string | null; release_id: string | null;
  assignee: string; priority: string; module: string; requirement_type: string; complexity: string; story_points: number | null; tshirt_size: string; estimate_hours: number | null; remaining_hours: number | null;
  starts_on: string | null; due_on: string | null; done_on: string | null; unplanned: boolean; source_system: string; revision: number; spent_hours?: number; archived?: boolean;
}
export interface Worklog { id: string; item_key: string | null; person: string; category: string; hours: number; on_date: string; note: string; source_system: string }
export interface Estimate { id: string; kind: "original" | "revision"; tshirt_size: string | null; story_points: number | null; estimate_hours: number | null; size_hours: number | null; reason: string; note: string; period_status: string; source: string; by: string; at: string }
export interface Variance { id: string; category: string; hours: number | null; note: string; by: string; at: string }
export interface ItemFull extends Item {
  estimates: Estimate[]; variance_reasons: Variance[]; sources: { system: string; record: string; file: string; sheet: string; row: number; at: string }[];
  worklogs: Worklog[]; dependencies: { id: string; kind: string; from: string; from_key: string; to: string; to_key: string; note: string }[] }
export interface Decision {
  id: string; number: number; action: string; action_title: string; module: string | null; permission: string | null; title: string; summary: string; status: string; mode: string; risk: string;
  payload: Record<string, unknown>; approved_payload: Record<string, unknown> | null; options: unknown[]; recommendation: { text?: string; confidence?: string; ai_generated?: boolean; by?: string };
  evidence: Evidence[]; impact: Record<string, unknown>; origin: string; proposed_by: string; proposed_at: string; decided_by: string | null; decided_at: string | null; reason: string;
  executed_at: string | null; result: Record<string, unknown>; outcome: string | null; outcome_rating: string | null; outcome_note: string; version: number; can_execute: boolean;
  events?: { kind: string; actor: string; detail: Record<string, unknown>; at: string }[];
}
export interface ActionInfo { key: string; title: string; module: string; permission: string; risk: string; always_approval: boolean; allow_auto: boolean; advice_only: boolean; mode: string }
export interface WorkflowTemplate { key: string; title: string; description: string; module: string; steps: Record<string, unknown>[]; version: number; active: boolean; own: boolean; blocked?: string | null; asks?: string | null; asks_kinds?: string[] }
export interface WorkflowRun { id: string; workflow: string; context?: { period?: string; period_id?: string; metrics?: Record<string, number | null> }; status: string; step_index: number; steps: Record<string, unknown>[]; history: { step: number; at: string; text: string; decision?: string }[]; waiting_for: string | null; started_by: string; started_at: string; finished_at: string | null; error: string | null }
export interface PlanNode {
  id: string; key: string; title: string; kind: string; status: string; assignee: string; parent_id: string | null; period_id: string | null; quarter_id: string | null; release_id: string | null;
  sprint: string | null; size: string | null; size_h: number | null; own_h: number | null; children_h: number | null; estimate_h: number | null; basis: "hours" | "size" | "parts" | null;
  points: number | null; spent_dev_h: number | null; spent_qa_h: number | null; spent_h: number | null; remaining_h: number | null; variance_h: number | null; unplanned: boolean;
  children_done: number; children_total: number; flags: string[]; children: PlanNode[];
}
export interface EstRow {
  id: string; key: string; title: string; kind: string; status: string; assignee: string; quarter_id: string; quarter: string | null; sprint_id: string | null; sprint: string | null;
  sprint_status: string | null; committed: boolean; tshirt_size: string; story_points: number | null; estimate_hours: number | null; revision: number;
  estimate_h: number | null; basis: "hours" | "size" | "parts" | null; spent_h: number | null; has_parts: boolean; original_h: number | null; revisions: number;
}
export interface EstSheet { items: EstRow[]; sizes: Record<string, number>; quarters: { id: string; name: string; status: string }[]; revision_reasons: string[]; variance_reasons: string[] }
export interface EstFigures { size: string | null; points: number | null; hours: number | null }
export interface EstHistoryQuarter {
  quarter_id: string; quarter: string; status: string; items: number; estimated: number; original_h: number; current_h: number; change_h: number; change: number | null;
  revisions: number; committed_revisions: number; revised_items: number; increased: number; decreased: number; reasons: { reason: string; count: number }[];
  changes: { item_id: string; key: string; title: string; at: string; by: string; from: EstFigures; to: EstFigures; change_h: number | null; reason: string; note: string; sprint_status: string }[];
}
export interface DevSummary {
  finished: number; open_over: number; estimate_h: number; spent_h: number; deviation_h: number; deviation: number | null; within: number; within_share: number | null;
  over: number; under: number; unexplained: number; reasons: { reason: string; count: number }[];
}
export interface DevRow {
  id: string; key: string; title: string; kind: string; status: string; assignee: string; quarter_id: string; quarter: string; sprint: string | null; size: string | null;
  original_h: number | null; estimate_h: number; spent_h: number; deviation_h: number; deviation: number; within: boolean; finished: boolean; direction: "over" | "under" | "within";
  revisions: number; variance_reasons: { category: string; hours: number | null; note: string }[]; explained: boolean;
}
export interface Deviation {
  tolerance: number; overall: DevSummary; quarters: ({ quarter_id: string; quarter: string; status: string } & DevSummary)[]; sizes: ({ size: string; table_h: number | null } & DevSummary)[];
  items: DevRow[]; formulas: Record<string, string>;
}
export interface PlanPeriod { id: string; kind: string; name: string; status: string; parent_id: string | null; starts_on: string | null; ends_on: string | null; capacity_hours: number | null }
export interface PlanTotals { items: number; done: number; unestimated: number; committed_h: number; points: number; spent_h: number; spent_dev_h: number; spent_qa_h: number; remaining_h: number; capacity_h: number | null; load: number | null }
export interface PlanQuarter {
  period: PlanPeriod | null; sprints: { period: PlanPeriod; totals: PlanTotals; items: PlanNode[] }[]; releases: PlanPeriod[];
  epics: { id: string; key: string; title: string; size: string | null; size_h: number | null; estimate_h: number | null; spent_h: number | null; flags: string[]; status: string }[];
  epic_size_h: number | null; committed_h: number; capacity_h: number | null; not_in_a_sprint: PlanNode[];
}
export interface PlanData {
  rules: { period_parents: Record<string, string[]>; item_parents: Record<string, string[]>; follows_parent: string[]; spans_sprints: string[] };
  sizes: Record<string, number>; tolerance: number; qa_categories: string[]; quarters: PlanQuarter[]; outside_quarters: PlanQuarter; epics: PlanNode[]; without_epic: PlanNode[];
}
export interface Source { id: string; name: string; kind: string; mapping: Record<string, string>; key_column: string; defaults: Record<string, string>; missing_policy: string; active: boolean; created_by: string; updated_by: string; updated_at: string | null }
export interface Connector extends Omit<Source, "defaults"> { defaults: Record<string, unknown>; title: string; settings: Record<string, string>; schedule_minutes: number; last_pulled_at: string | null; next_pull_at: string | null; brings: string }
export interface ConnectorKind { kind: string; title: string; needs: string[]; brings: string; mode: string; fields?: Record<string, string>; hint?: string }
export interface ConnectorIn { name: string; kind: string; settings: Record<string, string>; schedule_minutes: number; missing_policy: string; active: boolean }
export interface PullResult { run?: ImportRun; measures?: Record<string, number>; deployments?: { environment: string; status: string; version: string }[]; skipped?: number;
  leave?: { added: number; updated: number; removed: number; unmatched: string[] }; tests?: Record<string, number>; summary?: string; mock?: boolean; notes?: string[]; source: Connector }
export interface ImportRow { row: number; key: string; outcome: string; original: Record<string, string>; normalised: Record<string, unknown>; errors: { field: string; message: string }[]; warnings: { field: string; message: string }[]; changes: Record<string, [unknown, unknown]>; item_id: string | null }
export interface ImportRun {
  id: string; source_id: string; source: string | null; file_name: string; sheet: string; sheets: string[]; columns: string[]; notes: string[]; status: string; counts: Record<string, number>;
  mapping_used: Record<string, unknown>; decision_id: string | null; result: { created?: number; updated?: number; missing?: number; conflicts?: { row: number; key: string; message: string }[]; failed?: { row: number; key: string; message: string }[] };
  created_by: string; created_at: string; applied_at: string | null; rows?: ImportRow[];
}
export interface ImportOverview { sources: Source[]; runs: ImportRun[]; fields: { key: string; title: string; type: string }[]; missing_policies: string[] }
export interface Unit { id: string; name: string; parent_id: string | null; description: string }
export interface Entitlement { restricted: boolean; plan: string | null; extra_modules: string[]; removed_modules: string[]; valid_until: string | null; modules: string[] }
export interface Plan { key: string; title: string; modules: string[] }

/* phases 3 to 6 */
export type Row = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
export interface SizingVersion { id: string; version: number; table: Record<string, number>; origin: string; reason: string; decision_id: string | null; by: string; at: string }
export interface Baseline { id: string; period_id: string; name: string; totals: Row; sizing_version: number | null; by: string; at: string; items: number }
export interface Person { id: string; person: string; display_name: string; role: string; hours_per_day: number; allocation: number; skills: string[]; active: boolean; team: string; location: string }
export interface Holiday { id: string; on_date: string; name: string; location: string; scope: "project" | "organisation" }
export interface TestCase { id: string; key: string; title: string; item_id: string | null; item_key: string | null; kind: string; priority: string; steps: string; expected: string; automation_ref: string; archived: boolean; last: TestRun | null }
export interface TestRun { id: string; case_id: string; release_id: string | null; environment: string; result: string; defect_id: string | null; by: string; on: string; source: string; note: string }
export interface Gate { key: string; title: string; value: unknown; need: unknown; passed: boolean; how: string }
export interface Meeting { id: string; title: string; kind: string; held_on: string; period_id: string | null; attendees: string[]; source: string; counts: Record<string, number>; by: string; at: string; notes?: string;
  extracted?: { actions: { line: number; text: string; title: string; assignee: string; due_on: string | null }[]; decisions: { line: number; text: string }[]; risks: { line: number; text: string }[];
    suggested?: Suggested } }
export interface Suggested { actions: { line: number; text: string; title: string; assignee: string; due_on: string | null; owner_said: string }[]; decisions: { line: number; text: string }[];
  risks: { line: number; text: string }[]; model: string; at: string; by: string; dropped: { title: string; why: string }[] }
export interface Leave { id: string; person_id: string; person: string; starts_on: string; ends_on: string; days: number | null; kind: string; source: string; note: string }
export interface BurnDay { date: string; ideal: number; scope: number | null; done: number | null; remaining: number | null; spent: number | null }
export interface Burndown { period_id: string; period: string; status: string; starts_on: string; ends_on: string; unit: string; committed_h: number; scope_h: number; done_h: number;
  remaining_h: number; added_h: number; items: number; days: BurnDay[]; limitations: string[]; data_as_of: string; formulas: Record<string, string> }
export interface Similar { key: string; title: string; kind: string; project: string; similarity: number; size: string | null; estimate_h: number | null; spent_h: number | null; basis: string; variance: number | null }
export interface EstimateSuggestion { hours: number | null; size: string | null; size_table: string; similar: Similar[]; compared_with: number; confidence: string; confidence_reason: string; formula: string; limitations: string[] }
export interface MaturityCompare { dimensions: string[]; average: Record<string, number | null>; average_overall: number | null; formula: string; levels: Record<string, string>;
  projects: { id: string; name: string; basis: string; overall: number | null; rank?: number; gap: Record<string, number | null>;
    assessed: { overall: number | null; scores: Record<string, number>; at: string; version: number } | null; measured: { overall: number | null; scores: Record<string, number> } }[] }
export interface SyncChange { item_id: string; key: string; title: string; system: string; source: string; source_key: string; revision: number;
  changes: Record<string, { from: unknown; to: unknown }>; last_write: { state: string; error?: string; written_at?: string } | null }
export interface Dashboard {
  tiles: { key: string; label: string; value: number | null; unit: string; note?: string }[];
  status: { status: string; count: number }[]; kinds: { kind: string; count: number }[];
  sprints: { id: string; name: string; status: string; starts_on: string | null; committed_h: number; done_h: number; spent_h: number; items: number }[];
  deployments: { environment: string; succeeded: number; failed: number }[];
  quality: { metric: string; value: number; source: string; at: string }[]; formulas: Record<string, string>;
}
export interface Report { id: string; kind: string; period_id: string | null; title: string; status: string; decision_id: string | null; data: Row; by: string; at: string; markdown?: string;
  published?: { state?: string; space_key?: string; page_id?: string; url?: string; version?: number; at?: string; mock?: boolean; error?: string | null } }

const p = (ws: string) => `/api/projects/${ws}/delivery`;
const qs = (q: Record<string, string | undefined | null>) => { const s = new URLSearchParams(Object.entries(q).filter(([, v]) => v) as [string, string][]).toString(); return s ? `?${s}` : ""; };

/** Requirement Intelligence on a project (backend: /api/projects/{ws}/requirements): its runs with the BRD, PRD and FRS, and how the requirements reach the backlog. */
export interface ReqDocument { id?: string; code: string; title: string; status: string; approved: boolean; version?: number; feature_id?: string; run_id?: string }
export interface ReqRun {
  id: string; name?: string | null; label?: string | null; kind?: string; status: string; created_at: string;
  current_stage?: { stage_no: number; shown_no?: string; title: string; status: string } | null; gate_b_approved?: boolean; gate_b_baseline_id?: string | null;
  documents?: ReqDocument[]; requirements?: { total: number; accepted: number; rejected?: number; by_type?: Record<string, number> };
}
export interface ReqCoverage {
  run_id?: string; requirements: number; with_story: number; formula?: string;
  without_story: { req_id: string; statement: string; type: string; feature: string }[];
  stories_without_requirement: { id?: string; key: string; title: string; status?: string }[];
}
export interface ReqSummary { runs: ReqRun[]; coverage?: ReqCoverage | null }
export interface BacklogProposal {
  decision: Partial<Decision> & { id: string };
  preview: {
    epics: { feature_id?: string; title: string; feature_jira_key?: string | null; existing_id?: string | null; existing_key?: string | null }[];
    stories: { req_id?: string; feature_id?: string; title: string; description?: string; acceptance_criteria?: string[] | string; requirement_type?: string; citations?: unknown[] }[];
    skipped: { req_id?: string; reason?: string; item_key?: string | null }[];
  };
}
/** Requirement lines and open questions found by fixed rules in the notes of a meeting (app/requirements/meeting_rules.py). */
export interface ReqLine { line: number; text: string; statement: string; speaker?: string | null; priority?: string | null; type?: string; kind?: string; acceptance_criteria?: { line: number; text: string }[] }
export interface ReqMeeting {
  id: string; title: string; kind: string; held_on: string; attendees: string[]; source: string; requirements: number; questions: number;
  requirement_lines?: ReqLine[]; question_lines?: { line: number; text: string; speaker?: string | null }[];
}
export interface ReqMeetings { meetings: ReqMeeting[]; counts: { meetings: number; requirements: number; questions: number } }

export const di = {
  requirementsSummary: (ws: string) => request<ReqSummary>(`/api/projects/${ws}/requirements/summary`),
  proposeBacklog: (ws: string, runId: string, body: { feature_ids?: string[]; include_types?: string[]; note?: string }) =>
    request<BacklogProposal>(`/api/projects/${ws}/requirements/${runId}/backlog-proposal`, send("POST", body)),
  requirementMeetings: (ws: string, limit = 200) => request<ReqMeetings>(`/api/projects/${ws}/requirements/meetings?limit=${limit}`),
  overview: (ws: string) => request<Overview>(p(ws)),
  dashboard: (ws: string) => request<Dashboard>(`${p(ws)}/dashboard`),
  saveProfile: (ws: string, body: Profile) => request<Profile>(`${p(ws)}/profile`, send("PUT", body)),
  config: (ws: string, level = "project", scopeId?: string) => request<{ settings: Setting[] }>(`${p(ws)}/config${qs({ level, scope_id: scopeId })}`),
  setConfig: (ws: string, key: string, value: unknown, locked = false, level = "project", scopeId?: string) =>
    request<{ settings: Setting[] }>(`${p(ws)}/config/${encodeURIComponent(key)}`, send("PUT", { value, locked, level, scope_id: scopeId ?? null })),
  periods: (ws: string) => request<{ periods: Period[] }>(`${p(ws)}/periods`),
  addPeriod: (ws: string, body: Partial<Period>) => request<Period>(`${p(ws)}/periods`, send("POST", body)),
  changePeriod: (ws: string, id: string, body: Partial<Period>) => request<Period>(`${p(ws)}/periods/${id}`, send("PATCH", body)),
  deletePeriod: (ws: string, id: string) => request<unknown>(`${p(ws)}/periods/${id}`, send("DELETE")),
  deleteItem: (ws: string, id: string) => request<unknown>(`${p(ws)}/items/${id}`, send("DELETE")),
  changeWorklog: (ws: string, id: string, body: { hours?: number; on_date?: string; category?: string; note?: string }) => request<Worklog>(`${p(ws)}/worklogs/${id}`, send("PATCH", body)),
  deleteWorklog: (ws: string, id: string) => request<unknown>(`${p(ws)}/worklogs/${id}`, send("DELETE")),
  addVariance: (ws: string, id: string, body: { category: string; hours: number | null; note: string }) => request<Variance>(`${p(ws)}/items/${id}/variance`, send("POST", body)),
  deleteVariance: (ws: string, id: string) => request<unknown>(`${p(ws)}/variance/${id}`, send("DELETE")),
  imports: (ws: string) => request<ImportOverview>(`${p(ws)}/imports`),
  upload: (ws: string, body: { file_name: string; content_base64: string; source_id?: string | null; source_name?: string; sheet?: string | null }) =>
    request<{ run: ImportRun; source: Source }>(`${p(ws)}/imports/uploads`, send("POST", body)),
  importRun: (ws: string, id: string) => request<{ run: ImportRun }>(`${p(ws)}/imports/runs/${id}`),
  previewRun: (ws: string, id: string) => request<{ run: ImportRun }>(`${p(ws)}/imports/runs/${id}/preview`, send("POST")),
  proposeRun: (ws: string, id: string) => request<Decision>(`${p(ws)}/imports/runs/${id}/propose`, send("POST")),
  errorsUrl: (ws: string, id: string) => `${p(ws)}/imports/runs/${id}/errors.csv`,
  saveSource: (ws: string, id: string, body: Omit<Source, "id" | "kind" | "created_by" | "updated_by" | "updated_at">) => request<Source>(`${p(ws)}/imports/sources/${id}`, send("PUT", body)),
  deleteSource: (ws: string, id: string) => request<unknown>(`${p(ws)}/imports/sources/${id}`, send("DELETE")),
  items: (ws: string, q: Record<string, string | undefined>) => request<{ items: Item[]; more: boolean }>(`${p(ws)}/items${qs(q)}`),
  item: (ws: string, id: string) => request<ItemFull>(`${p(ws)}/items/${id}`),
  addItem: (ws: string, body: Partial<Item>) => request<Item>(`${p(ws)}/items`, send("POST", body)),
  changeItem: (ws: string, id: string, body: Partial<Item> & { estimate_reason?: string; estimate_note?: string }) => request<Item>(`${p(ws)}/items/${id}`, send("PATCH", body)),
  addWorklog: (ws: string, id: string, body: { hours: number; on_date: string; category: string; note?: string }) => request<Worklog>(`${p(ws)}/items/${id}/worklogs`, send("POST", body)),
  addDependency: (ws: string, id: string, body: { to_item_id: string; kind: string }) => request<{ id: string }>(`${p(ws)}/items/${id}/dependencies`, send("POST", body)),
  dropDependency: (ws: string, id: string) => request<unknown>(`${p(ws)}/dependencies/${id}`, send("DELETE")),
  actions: (ws: string) => request<{ actions: ActionInfo[] }>(`${p(ws)}/actions`),
  decisions: (ws: string, status?: string) => request<{ decisions: Decision[]; summary: Overview["decisions"] }>(`${p(ws)}/decisions${qs({ status })}`),
  decision: (ws: string, id: string) => request<Decision>(`${p(ws)}/decisions/${id}`),
  propose: (ws: string, body: { action: string; title: string; summary?: string; payload: Record<string, unknown> }) => request<Decision>(`${p(ws)}/decisions`, send("POST", body)),
  decide: (ws: string, id: string, verdict: string, reason = "", payload?: Record<string, unknown>) => request<Decision>(`${p(ws)}/decisions/${id}/decide`, send("POST", { verdict, reason, payload: payload ?? null })),
  withdraw: (ws: string, id: string, reason: string) => request<Decision>(`${p(ws)}/decisions/${id}/withdraw`, send("POST", { reason })),
  outcome: (ws: string, id: string, rating: string, note: string) => request<Decision>(`${p(ws)}/decisions/${id}/outcome`, send("POST", { rating, note })),
  runAgent: (ws: string, key: string, params: Record<string, unknown> = {}) => request<AgentRun>(`${p(ws)}/agents/${key}/runs`, send("POST", { params })),
  agentRun: (ws: string, id: string) => request<AgentRun>(`${p(ws)}/agent-runs/${id}`),
  workflows: (ws: string) => request<{ templates: WorkflowTemplate[]; runs: WorkflowRun[] }>(`${p(ws)}/workflows`),
  startWorkflow: (ws: string, workflow: string, periodId?: string) => request<WorkflowRun>(`${p(ws)}/workflows/runs`, send("POST", { workflow, period_id: periodId ?? null })),
  plan: (ws: string) => request<PlanData>(`${p(ws)}/plan`),
  estimationSheet: (ws: string) => request<EstSheet>(`${p(ws)}/estimation/sheet`),
  estimationHistory: (ws: string) => request<{ quarters: EstHistoryQuarter[]; formulas: Record<string, string> }>(`${p(ws)}/estimation/history`),
  deviation: (ws: string) => request<Deviation>(`${p(ws)}/estimation/deviation`),
  deviationCsvUrl: (ws: string) => `${p(ws)}/estimation/deviation.csv`,
  cancelWorkflow: (ws: string, id: string) => request<WorkflowRun>(`${p(ws)}/workflows/runs/${id}/cancel`, send("POST")),
  // the organisation
  sizingVersions: (ws: string) => request<{ versions: SizingVersion[] }>(`${p(ws)}/sizing/versions`),
  restoreSizing: (ws: string, version: number, reason: string) => request<Decision>(`${p(ws)}/sizing/restore`, send("POST", { version, reason })),
  baselines: (ws: string) => request<{ baselines: Baseline[] }>(`${p(ws)}/baselines`),
  freezeBaseline: (ws: string, period_id: string) => request<Decision>(`${p(ws)}/baselines`, send("POST", { period_id })),
  compareBaseline: (ws: string, id: string) => request<Row>(`${p(ws)}/baselines/${id}/compare`),
  trends: (ws: string) => request<{ quarters: Row[]; formulas: Record<string, string> }>(`${p(ws)}/trends`),
  people: (ws: string) => request<{ people: Person[] }>(`${p(ws)}/people`),
  addPerson: (ws: string, body: Partial<Person>) => request<Person>(`${p(ws)}/people`, send("POST", body)),
  changePerson: (ws: string, id: string, body: Partial<Person>) => request<Person>(`${p(ws)}/people/${id}`, send("PUT", body)),
  deletePerson: (ws: string, id: string) => request<unknown>(`${p(ws)}/people/${id}`, send("DELETE")),
  holidays: (ws: string, year?: number) => request<{ holidays: Holiday[] }>(`${p(ws)}/holidays${qs({ year: year ? String(year) : undefined })}`),
  addHoliday: (ws: string, body: { on_date: string; name: string; location: string }) => request<Holiday>(`${p(ws)}/holidays`, send("POST", body)),
  importHolidays: (ws: string, text: string) => request<{ added: number; skipped: number; errors: { row: number; problem: string }[] }>(`${p(ws)}/holidays/import`, send("POST", { text })),
  deleteHoliday: (ws: string, id: string) => request<unknown>(`${p(ws)}/holidays/${id}`, send("DELETE")),
  orgHolidays: (year?: number) => request<{ holidays: Holiday[] }>(`/api/organisation/delivery/holidays${qs({ year: year ? String(year) : undefined })}`),
  addOrgHoliday: (body: { on_date: string; name: string; location: string }) => request<Holiday>("/api/organisation/delivery/holidays", send("POST", body)),
  importOrgHolidays: (text: string) => request<{ added: number; skipped: number; errors: { row: number; problem: string }[] }>("/api/organisation/delivery/holidays/import", send("POST", { text })),
  deleteOrgHoliday: (id: string) => request<unknown>(`/api/organisation/delivery/holidays/${id}`, send("DELETE")),
  setAway: (ws: string, id: string, period_id: string, days_off: number) => request<unknown>(`${p(ws)}/people/${id}/away`, send("PUT", { period_id, days_off })),
  capacity: (ws: string, periodId: string) => request<Row>(`${p(ws)}/periods/${periodId}/capacity`),
  qa: (ws: string, archived = false) => request<{ cases: TestCase[]; defects: Row[]; releases: Row[]; traceability: { stories: number; covered: number }; results: Record<string, number> }>(`${p(ws)}/qa${archived ? "?archived=true" : ""}`),
  addCase: (ws: string, body: Partial<TestCase>) => request<TestCase>(`${p(ws)}/qa/cases`, send("POST", body)),
  changeCase: (ws: string, id: string, body: Partial<TestCase>) => request<TestCase>(`${p(ws)}/qa/cases/${id}`, send("PUT", body)),
  deleteCase: (ws: string, id: string) => request<unknown>(`${p(ws)}/qa/cases/${id}`, send("DELETE")),
  caseRuns: (ws: string, id: string) => request<{ runs: TestRun[] }>(`${p(ws)}/qa/cases/${id}/runs`),
  addRun: (ws: string, id: string, body: Row) => request<TestRun>(`${p(ws)}/qa/cases/${id}/runs`, send("POST", body)),
  deleteRun: (ws: string, id: string) => request<unknown>(`${p(ws)}/qa/runs/${id}`, send("DELETE")),
  testReport: (ws: string, body: Row) => request<Row>(`${p(ws)}/qa/reports`, send("POST", body)),
  testProgress: (ws: string, periodId: string, day: string) => request<TestProgress>(`${p(ws)}/qa/progress?${new URLSearchParams(Object.entries({ period_id: periodId, day }).filter(([, v]) => v))}`),
  testProgressSeries: (ws: string, periodId: string) => request<{ days: TestDay[] }>(`${p(ws)}/qa/progress/series${periodId ? `?period_id=${periodId}` : ""}`),
  testProgressReportUrl: (ws: string, periodId: string, day: string) => `${p(ws)}/qa/progress/report?${new URLSearchParams(Object.entries({ period_id: periodId, day }).filter(([, v]) => v))}`,
  testResultsTemplateUrl: (ws: string) => `${p(ws)}/qa/results/template`,
  testResultsSheet: (ws: string, body: Row) => request<SheetResult>(`${p(ws)}/qa/results/sheet`, send("POST", body)),
  readiness: (ws: string, rel: string) => request<{ gates: Gate[]; all_passed: boolean; counts: Row; uat: Row[]; deployments: Row[]; quality: Row[]; release: string; status: string }>(`${p(ws)}/releases/${rel}/readiness`),
  addUat: (ws: string, rel: string, stakeholder: string) => request<Row>(`${p(ws)}/releases/${rel}/uat`, send("POST", { stakeholder })),
  signUat: (ws: string, id: string, status: string, note: string) => request<Row>(`${p(ws)}/uat/${id}`, send("PUT", { status, note })),
  deleteUat: (ws: string, id: string) => request<unknown>(`${p(ws)}/uat/${id}`, send("DELETE")),
  quality: (ws: string) => request<{ measures: Row[]; deployments: Row[]; metrics: string[]; releases: Row[] }>(`${p(ws)}/quality`),
  addMeasure: (ws: string, body: Row) => request<Row>(`${p(ws)}/quality`, send("POST", body)),
  sonar: (ws: string, body: Row) => request<Row>(`${p(ws)}/quality/sonar`, send("POST", body)),
  deleteMeasure: (ws: string, id: string) => request<unknown>(`${p(ws)}/quality/${id}`, send("DELETE")),
  addDeployment: (ws: string, body: Row) => request<Row>(`${p(ws)}/deployments`, send("POST", body)),
  deleteDeployment: (ws: string, id: string) => request<unknown>(`${p(ws)}/deployments/${id}`, send("DELETE")),
  meetings: (ws: string) => request<{ meetings: Meeting[] }>(`${p(ws)}/meetings`),
  meeting: (ws: string, id: string) => request<Meeting>(`${p(ws)}/meetings/${id}`),
  addMeeting: (ws: string, body: Row) => request<Meeting>(`${p(ws)}/meetings`, send("POST", body)),
  changeMeeting: (ws: string, id: string, body: Row) => request<Meeting>(`${p(ws)}/meetings/${id}`, send("PUT", body)),
  deleteMeeting: (ws: string, id: string) => request<unknown>(`${p(ws)}/meetings/${id}`, send("DELETE")),
  proposeActions: (ws: string, id: string, lines: number[] | null, suggested: number[] | null = null) => request<Decision>(`${p(ws)}/meetings/${id}/propose`, send("POST", { lines, suggested })),
  suggestMeeting: (ws: string, id: string) => request<{ suggested: Suggested; meeting: Meeting }>(`${p(ws)}/meetings/${id}/suggest`, send("POST")),
  summariseReport: (ws: string, id: string) => request<{ summary: string; model: string; report: Report }>(`${p(ws)}/reports/${id}/summary`, send("POST")),
  leave: (ws: string, year?: number) => request<{ leave: Leave[] }>(`${p(ws)}/leave${qs({ year: year ? String(year) : undefined })}`),
  addLeave: (ws: string, body: { person_id: string; starts_on: string; ends_on: string; days: number | null; kind: string; note?: string }) => request<Leave>(`${p(ws)}/leave`, send("POST", body)),
  importLeave: (ws: string, text: string) => request<{ added: number; errors: { row: number; problem: string }[] }>(`${p(ws)}/leave/import`, send("POST", { text })),
  deleteLeave: (ws: string, id: string) => request<unknown>(`${p(ws)}/leave/${id}`, send("DELETE")),
  burndown: (ws: string, periodId: string) => request<Burndown>(`${p(ws)}/periods/${periodId}/burndown`),
  suggestEstimate: (ws: string, body: { title: string; description?: string; kind?: string; module?: string; item_id?: string | null; scope?: string }) =>
    request<EstimateSuggestion>(`${p(ws)}/estimation/suggest`, send("POST", body)),
  syncChanges: (ws: string) => request<{ enabled: boolean; items: SyncChange[] }>(`${p(ws)}/sync/changes`),
  proposeWriteBack: (ws: string, item_ids: string[]) => request<Decision>(`${p(ws)}/sync/write-back`, send("POST", { item_ids })),
  retryWriteBack: (ws: string) => request<{ written: string[]; failed: { key: string; error: string }[] }>(`${p(ws)}/sync/write-back/retry`, send("POST")),
  orgMaturity: () => request<MaturityCompare>("/api/organisation/delivery/maturity"),
  reports: (ws: string) => request<{ reports: Report[] }>(`${p(ws)}/reports`),
  report: (ws: string, id: string) => request<Report>(`${p(ws)}/reports/${id}`),
  writeReport: (ws: string, kind: string, period_id: string | null) => request<Report>(`${p(ws)}/reports`, send("POST", { kind, period_id })),
  rewriteReport: (ws: string, id: string) => request<Report>(`${p(ws)}/reports/${id}/rewrite`, send("POST")),
  deleteReport: (ws: string, id: string) => request<unknown>(`${p(ws)}/reports/${id}`, send("DELETE")),
  publishReport: (ws: string, id: string, space_key: string) => request<Decision>(`${p(ws)}/reports/${id}/publish`, send("POST", { space_key })),
  retryPublish: (ws: string, id: string) => request<unknown>(`${p(ws)}/reports/${id}/publish/retry`, send("POST")),
  proposeReport: (ws: string, id: string) => request<Decision>(`${p(ws)}/reports/${id}/propose`, send("POST")),
  reportUrl: (ws: string, id: string) => `${p(ws)}/reports/${id}/markdown`,
  maturity: (ws: string) => request<{ model: { version: number; levels: Record<string, string>; dimensions: string[]; questions: { id: string; dimension: string; text: string; evidence: { share: number | null; suggested: number | null; text: string } | null }[] }; assessments: Row[] }>(`${p(ws)}/maturity`),
  assess: (ws: string, answers: Record<string, number>, note: string) => request<Row>(`${p(ws)}/maturity`, send("POST", { answers, note })),
  finance: (ws: string) => request<Row>(`${p(ws)}/finance`),
  addRate: (ws: string, body: Row) => request<Row>(`${p(ws)}/rates`, send("POST", body)),
  changeRate: (ws: string, id: string, body: Row) => request<Row>(`${p(ws)}/rates/${id}`, send("PUT", body)),
  deleteRate: (ws: string, id: string) => request<unknown>(`${p(ws)}/rates/${id}`, send("DELETE")),
  integrations: (ws: string) => request<{ integrations: Row[] }>(`${p(ws)}/integrations`),
  addJiraSource: (ws: string, body: { name: string; jql: string; missing_policy: string }) => request<Source>(`${p(ws)}/imports/jira-sources`, send("POST", body)),
  changeJiraSource: (ws: string, id: string, body: { name: string; jql: string; missing_policy: string }) => request<Source>(`${p(ws)}/imports/jira-sources/${id}`, send("PUT", body)),
  connectors: (ws: string) => request<{ connectors: Connector[]; kinds: ConnectorKind[] }>(`${p(ws)}/connectors`),
  /** The traceability hub: every story from requirement to production (backend app/delivery/trace_hub.py). */
  trace: (ws: string) => request<TraceHubData>(`${p(ws)}/trace`),
  addConnector: (ws: string, body: ConnectorIn) => request<Connector>(`${p(ws)}/connectors`, send("POST", body)),
  changeConnector: (ws: string, id: string, body: ConnectorIn) => request<Connector>(`${p(ws)}/connectors/${id}`, send("PUT", body)),
  scheduleConnector: (ws: string, id: string, schedule_minutes: number) => request<Connector>(`${p(ws)}/connectors/${id}/schedule`, send("PUT", { schedule_minutes })),
  deleteConnector: (ws: string, id: string) => request<void>(`${p(ws)}/connectors/${id}`, send("DELETE")),
  pullConnector: (ws: string, id: string) => request<PullResult>(`${p(ws)}/connectors/${id}/pull`, send("POST")),
  testConnector: (ws: string, id: string) => request<{ system: string; mode: string; reachable: boolean; read_ok: boolean; records: number; ms: number; detail: string }>(`${p(ws)}/connectors/${id}/test`, send("POST")),
  pullJira: (ws: string, id: string) => request<{ run: ImportRun; source: Source }>(`${p(ws)}/imports/sources/${id}/pull`, send("POST")),
  templateUrl: (ws: string, kind: string) => `${p(ws)}/imports/template?kind=${kind}`,
  effortPreview: (ws: string, file_name: string, content_base64: string) => request<{ file_name: string; rows: Row[]; counts: Record<string, number>; apply: Row[] }>(`${p(ws)}/imports/effort`, send("POST", { file_name, content_base64 })),
  effortPropose: (ws: string, file_name: string, rows: Row[]) => request<Decision>(`${p(ws)}/imports/effort/propose`, send("POST", { file_name, rows })),
  importConflicts: (ws: string) => request<{ conflicts: Row[] }>(`${p(ws)}/imports/conflicts`),
  home: () => request<HomeFigures>("/api/organisation/delivery/home"),
  /** Waiting for me: the approvals across the three parts this person may give. */
  waiting: () => request<Waiting>("/api/organisation/delivery/home/waiting"),
  /** First steps: what an organisation does first, each ticked from what is recorded. */
  firstSteps: () => request<FirstSteps>("/api/organisation/delivery/home/start"),
  /** My work: open items assigned to this person, and what Home shows first for them. */
  myWork: () => request<MyWork>("/api/organisation/delivery/home/mywork"),
  portfolio: () => request<{ projects: Row[]; by_business_unit: Row[]; by_client: Row[]; by_vendor: Row[] }>("/api/organisation/delivery/portfolio"),
  orgIntegrations: () => request<{ integrations: Row[] }>("/api/organisation/delivery/integrations"),
  orgRates: () => request<{ rates: Row[] }>("/api/organisation/delivery/rates"),
  addOrgRate: (body: Row) => request<Row>("/api/organisation/delivery/rates", send("POST", body)),
  deleteOrgRate: (id: string) => request<unknown>(`/api/organisation/delivery/rates/${id}`, send("DELETE")),
  orgWorkflows: () => request<{ templates: WorkflowTemplate[] }>("/api/organisation/delivery/workflows"),
  saveOrgWorkflow: (key: string, body: Row) => request<WorkflowTemplate>(`/api/organisation/delivery/workflows/${encodeURIComponent(key)}`, send("PUT", body)),
  org: () => request<{ business_units: Unit[]; entitlement: Entitlement; modules: ModuleState[] }>("/api/organisation/delivery"),
  addUnit: (body: { name: string; parent_id: string | null; description: string }) => request<Unit>("/api/organisation/delivery/units", send("POST", body)),
  deleteUnit: (id: string) => request<unknown>(`/api/organisation/delivery/units/${id}`, send("DELETE")),
  deleteOrgWorkflow: (key: string) => request<unknown>(`/api/organisation/delivery/workflows/${encodeURIComponent(key)}`, send("DELETE")),
  changeUnit: (id: string, body: { name: string; parent_id: string | null; description: string }) => request<Unit>(`/api/organisation/delivery/units/${id}`, send("PUT", body)),
  orgConfig: (level: string, scopeId?: string) => request<{ settings: Setting[] }>(`/api/organisation/delivery/config${qs({ level, scope_id: scopeId })}`),
  setOrgConfig: (key: string, value: unknown, locked: boolean, level: string, scopeId?: string) =>
    request<{ settings: Setting[] }>(`/api/organisation/delivery/config/${encodeURIComponent(key)}`, send("PUT", { value, locked, level, scope_id: scopeId ?? null })),
  // the platform
  platform: () => request<{ plans: Plan[]; organisations: ({ id: string; name: string } & Entitlement)[]; modules: { key: string; title: string; status: string; phase: number }[]; settings: Setting[] }>("/api/platform/delivery"),
  savePlan: (key: string, title: string, modules: string[]) => request<{ plans: Plan[] }>(`/api/platform/delivery/plans/${key}`, send("PUT", { title, modules })),
  setEntitlement: (tenantId: string, body: { plan: string | null; extra_modules: string[]; removed_modules: string[]; unrestricted: boolean }) =>
    request<Entitlement>(`/api/platform/delivery/entitlements/${tenantId}`, send("PUT", body)),
  setPlatformConfig: (key: string, value: unknown, locked: boolean) => request<{ settings: Setting[] }>(`/api/platform/delivery/config/${encodeURIComponent(key)}`, send("PUT", { value, locked })),
};

export const LEVEL_TITLE: Record<string, string> = { default: "Default", platform: "Platform", tenant: "Organisation", business_unit: "Business unit", project: "Project", period: "Period", repository: "Repository", environment: "Environment", workflow: "Workflow" };
export const STATUS_TITLE: Record<string, string> = { todo: "To do", in_progress: "In progress", in_review: "In review", qa: "QA", uat: "UAT", done: "Done", blocked: "Blocked", cancelled: "Cancelled" };
export const pct = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${Math.round(v * 100)}%`);
export const day = (s: string | null | undefined) => (s ? new Date(s).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "–");
export const when = (s: string | null | undefined) => (s ? new Date(s).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–");

/** Daily test progress of a sprint (app/delivery/test_progress.py). */
export interface TestCounts { cases: number; passed: number; failed: number; blocked: number; skipped: number; not_run: number; executed: number; pending: number; execution: number | null; pass_rate: number | null }
export interface TestFeature extends TestCounts { id: string | null; key: string; title: string; kind: string; open_defects: number; status: "blocked" | "behind" | "on track" | "done" }
export interface TestPending { case: string; title: string; priority: string; state: "not run" | "blocked" | "failed"; item: string; feature: string; last_on: string | null; by: string; note: string }
export interface TestBlocker { kind: "blocked test" | "open defect" | "blocked item"; key: string; title: string; detail: string; priority: string; since: string | null }
export interface TestProgress {
  period: { id: string; name: string; starts_on: string | null; ends_on: string | null; status: string }; day: string; expected: number | null; margin: number;
  totals: TestCounts; change: { execution: number | null; pass_rate: number | null; executed: number };
  on_the_day: { results: number; passed: number; failed: number; blocked: number; skipped: number; sources: Record<string, number>; people: string[] };
  features: TestFeature[]; pending: TestPending[]; blockers: TestBlocker[];
  data: { items_in_sprint: number; cases: number; last_result_on: string | null; stale: boolean; items_without_cases: number };
  summary: string; sprints: { id: string; name: string; starts_on: string | null; ends_on: string | null; status: string }[];
}
export interface TestDay { day: string; execution: number | null; pass_rate: number | null; executed: number; blocked: number; expected: number | null }
export interface SheetResult { rows: { row: number; case: string; title: string; story: string; result: string | null; executed_on: string; by: string; status: string; problem: string }[];
  counts: Record<string, number>; applied: boolean; columns: Record<string, string>; notes: string[] }

/** Figures of a quarter or sprint on the home page (the running one is marked); deployments are those made between its dates. */
export type HomeEnv = { environment: string; succeeded: number; failed: number; rolled_back: number; last_status?: string | null; last_version?: string; last_at?: string | null };
export type HomeDeploys = { succeeded: number; failed: number; rolled_back: number; environments: HomeEnv[] };
export type HomeScope = { items: number; open: number; done: number; by_status: Record<string, number>; blocked: number; at_risk: number;
  blocked_share: number | null; risk_share: number | null; estimate_h: number; done_h: number; progress: number | null;
  /** Items at the top of their tree with no estimate (no hours, size or estimated parts). */ unestimated: number;
  /** Items whose effort passed their estimate beyond the tolerance (the deviation report); unexplained: no reason recorded. */
  overrun?: { items: number; hours: number; unexplained: number; reasons: { reason: string; count: number }[]; list: OverItem[] };
  effort: { estimate_h: number; spent_h: number; remaining_h: number };
  qa: { tests: Record<"passed" | "failed" | "blocked" | "skipped" | "not_run", number>; open_bugs: Record<"critical" | "high" | "medium" | "low" | "none", number>;
    pass_rate: number | null; uat?: Record<"approved" | "pending" | "rejected", number>; cases: HomeCase[]; bugs: HomeBug[] } };
export type HomePeriod = HomeScope & { id: string; kind: "quarter" | "sprint"; name: string; parent_id: string | null; status: string;
  starts_on: string | null; ends_on: string | null; days_left: number | null; running: boolean; deployments: HomeDeploys };
export type HomeProject = {
  id: string; name: string;
  runs: Partial<Record<"requirements" | "documentation", Record<string, number>>>;
  latest_run: Partial<Record<"requirements" | "documentation", { id: string; state: string; at: string }>>;
  delivery: null | (HomeScope & {
    quarter: HomePeriod | null; sprint: HomePeriod | null; periods: HomePeriod[]; deployments: HomeDeploys;
    forecast: string | null; forecast_at: string | null; decisions_waiting: number;
  });
};
/** GET /api/organisation/delivery/home */
export type HomeFigures = { as_of: string; totals: Record<string, unknown>; environments: HomeEnv[]; projects: HomeProject[]; formulas: Record<string, string> };

/** A work item whose effort passed its estimate (home page). */
export type OverItem = { id: string; key: string; title: string; kind: string; status: string; sprint: string | null; estimate_h: number; spent_h: number;
  over_h: number; over: number; reasons: { reason: string; hours: number | null; note: string }[] };
/** A test case with its latest result (home page). */
export type HomeCase = { id: string; key: string; title: string; result: string; on: string | null; environment: string | null;
  item_id: string | null; item_key: string | null; defect_id: string | null; defect_key: string | null };
/** An open bug (home page). */
export type HomeBug = { id: string; key: string; title: string; priority: string; status: string; assignee: string };
export type WaitingItem = { project_id: string; project: string; kind: "requirements" | "documentation" | "decision" | "doc_update"; part: string;
  title: string; detail: string; since: string | null; risk: string | null; href: string };
export type Waiting = { count: number; by_part: Record<string, number>; items: WaitingItem[] };
export type FirstSteps = { done: number; total: number; steps: { key: string; title: string; detail: string; done: boolean; href: string }[] };
export type MyWork = { count: number; lead: "approvals" | "work"; items: { project_id: string; project: string; key: string; title: string; kind: string;
  status: string; sprint: string | null; running: boolean; due_on: string | null; overdue: boolean; remaining_hours: number | null; href: string }[] };
export type TraceRow = { id: string; key: string; title: string; kind: string; status: string; sprint: string | null;
  requirement: { id: string; statement?: string; type?: string; run_id?: string; documents: { code: string; title: string; approved: boolean }[] } | null;
  designs: { tool: string; name: string; url: string }[];
  code: { pull_requests: number; merged: number; commits: number; latest: { kind: string; ref: string; title: string; status: string; repo: string }[] };
  builds: { total: number; succeeded: number; failed: number; latest: { status: string; url: string; pipeline: string } | null };
  tests: { cases: number; passed?: number; failed?: number; blocked?: number; skipped?: number; "not run"?: number };
  deployments: { environment: string; status: string; version: string; at: string }[];
  incidents: { key: string; title: string; severity: string; status: string }[];
  reached: string | null; gaps: string[] };
export type TraceHubData = { steps: string[]; rows: TraceRow[]; requirements_without_story: { id: string; statement: string; type: string }[];
  summary: { items: number; with_gaps: number; requirements: number; requirements_without_story: string[] } & Record<string, any> };
