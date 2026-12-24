import { useState } from "react";
import { useLoad } from "../components/useLoad";
import { di, when, type Connector, type ConnectorIn, type ImportRun } from "./client";
import { useAct } from "./common";

const HINT: Record<string, Record<string, string>> = {
  sonarqube: { component: "Project key in SonarQube, e.g. learn-app", release_id: "" },
  cicd: { repo: "owner/repository", workflow: "Workflow file (optional), e.g. deploy.yml", environments: "Optional: run name = environment, e.g. deploy-stg=staging" },
  github_issues: { repo: "owner/repository", labels: "Only these labels (optional), e.g. sprint", state: "all, open or closed" },
  azure_devops: { project: "Azure DevOps project", wiql: "WIQL query (optional; default: every work item of the project)" },
  servicenow: { table: "incident, change_request or problem", query: "Encoded query (optional), e.g. active=true^assignment_group=Learn" },
  jenkins: { job: "Job name, folders as a/b, e.g. learn/deploy", environment: "Optional: one environment for every build, e.g. staging", environments: "Optional: build name = environment, e.g. deploy-stg=staging" },
  gitlab: { project: "group/project", environment: "Optional: only this environment" },
  hr_leave: { weeks_ahead: "Weeks ahead to pull (default 13)" },
  jira_tests: { jql: "JQL of the test issues, e.g. project = LEARN AND issuetype = Test AND sprint in openSprints()", environment: "Environment of the results (default qa)" },
};
/** The name shown above each setting of a connector; a setting not listed here shows its name in words. */
const LABEL: Record<string, string> = {
  component: "Project key", repo: "Repository", repository: "Repository", workflow: "Workflow", environment: "Environment", environments: "Environments by run name",
  labels: "Labels", state: "State", project: "Project", project_key: "Project key", wiql: "WIQL query", table: "Table", query: "Query", job: "Job",
  weeks_ahead: "Weeks ahead", jql: "JQL query", base: "Default branch", branches: "Branches", build: "Build", days: "Days", folder: "Folder",
  label_selector: "Label selector", selector: "Label selector", metrics: "Metrics", minutes: "Minutes", namespaces: "Namespaces", service: "Service",
  service_map: "Services by name", services: "Services", tags: "Tags",
};
const labelOf = (k: string) => LABEL[k] ?? (k.charAt(0).toUpperCase() + k.slice(1)).replace(/_/g, " ");
const EVERY = [[0, "By hand only"], [15, "Every 15 minutes"], [60, "Every hour"], [360, "Every 6 hours"], [1440, "Every day"], [10080, "Every week"]] as const;
const empty = (kind = "sonarqube"): ConnectorIn & { id: string } => ({ id: "", name: "", kind, settings: {}, schedule_minutes: 0, missing_policy: "keep", active: true });

/** SonarQube, CI/CD (GitHub Actions, Jenkins, GitLab), GitHub Issues, Azure DevOps, ServiceNow and HR leave: add, edit, schedule, pull and delete. */
export function Connectors({ ws, may, onRun }: { ws: string; may: boolean; onRun: (r: ImportRun) => void }) {
  const list = useLoad(() => di.connectors(ws), [ws]);
  const { act, banner, busy } = useAct(list.reload);
  const [f, setF] = useState<(ConnectorIn & { id: string }) | null>(null);
  const kinds = list.data?.kinds ?? [];
  const rows = list.data?.connectors ?? [];     // Jira sources are listed for their schedule; they are edited in the Jira section
  const edit = (c: Connector) => setF({ id: c.id, name: c.name, kind: c.kind, settings: { ...c.settings }, schedule_minutes: c.schedule_minutes, missing_policy: c.missing_policy, active: c.active });
  async function pull(c: Connector) {
    const r = await act(() => di.pullConnector(ws, c.id), (r) => {
      const mock = r.mock ? " (demonstration data)" : "";
      if (r.measures) return `${Object.keys(r.measures).length} measure(s) recorded${mock}.`;
      if (r.deployments) return `${r.deployments.length} deployment(s) recorded, ${r.skipped ?? 0} run(s) left out (no environment, cancelled or already recorded)${mock}.`;
      if (r.tests) return `Test results: ${Object.entries(r.tests).map(([k, n]) => `${n} ${k}`).join(", ") || "nothing new"}${mock}. See Quality and release → Daily test progress.`;
      if (r.summary) return `${r.summary}${mock}`;
      if (r.leave) return `Leave: ${r.leave.added} added, ${r.leave.updated} changed, ${r.leave.removed} removed${r.leave.unmatched.length ? `; not in the team: ${r.leave.unmatched.join(", ")}` : ""}${mock}.`;
      return `Pulled and previewed${mock}. Check the rows, then propose.`;
    });
    if (r?.run) onRun(r.run);
  }
  function test(c: Connector) {
    void act(() => di.testConnector(ws, c.id), (r) => {
      const how = r.mode === "live" ? "Connected" : r.mode === "mock" ? "Demonstration data" : "Off";
      const read = r.read_ok ? `read works, ${r.records} record(s) seen` : "could not read";
      return `${c.name}: ${how}; ${r.reachable ? "reachable" : "not reachable"}, ${read} (${r.ms} ms). ${r.detail}`;
    });
  }
  const ids = kinds.find((k) => k.kind === f?.kind);
  return (
    <section>
      <h2 className="settings__h">Connectors</h2>
      <p className="muted small">Read only. SonarQube brings quality measures, and CI/CD (GitHub Actions, Jenkins, GitLab) brings deployments straight away. The HR system brings approved leave, which lowers sprint capacity. Xray and Zephyr Scale bring test cases and their latest results; Figma and Miro link design frames and board items to the stories they name. GitHub Issues, Azure DevOps and ServiceNow bring work items, which are previewed like a spreadsheet and applied only after approval. A schedule pulls on its own; a scheduled pull of work items only prepares the preview.</p>
      {banner}
      {kinds.length > 0 && <p className="small">{kinds.map((k) => <span key={k.kind} className={`pill ${k.mode === "live" ? "pill--ok" : ""}`} title={k.mode === "live" ? "Connected" : "No credentials on the server: demonstration data"}>{k.title}: {k.mode}</span>)}</p>}
      {rows.length > 0 && <table className="small"><thead><tr><th>Name</th><th>System</th><th>Settings</th><th>Schedule</th><th>Last pull</th><th>Next</th><th /></tr></thead>
        <tbody>{rows.map((c) => <tr key={c.id}><td><strong>{c.name}</strong>{!c.active && <span className="muted"> (off)</span>}</td><td>{c.title}</td>
          <td><code>{c.kind === "jira" ? String(c.defaults.jql ?? "") : Object.entries(c.settings).map(([k, v]) => `${labelOf(k)}: ${v}`).join(" · ")}</code></td>
          <td>{may ? <select aria-label={`Schedule of ${c.name}`} value={c.schedule_minutes} onChange={(e) => void act(() => di.scheduleConnector(ws, c.id, Number(e.target.value)), "Schedule saved.")}>
            {EVERY.map(([m, t]) => <option key={m} value={m}>{t}</option>)}{!EVERY.some(([m]) => m === c.schedule_minutes) && <option value={c.schedule_minutes}>Every {c.schedule_minutes} min</option>}</select>
            : EVERY.find(([m]) => m === c.schedule_minutes)?.[1] ?? `${c.schedule_minutes} min`}</td>
          <td>{when(c.last_pulled_at)}</td><td>{c.next_pull_at ? when(c.next_pull_at) : "–"}</td>
          <td>{may && <><button type="button" disabled={busy} onClick={() => void pull(c)}>Pull now</button>{" "}
            <button type="button" disabled={busy} title="Check the credentials and that reading works, without bringing anything in" onClick={() => test(c)}>Test</button>{" "}
            {c.kind !== "jira" && <><button type="button" className="di-editbtn" onClick={() => edit(c)}>Edit</button>{" "}
            <button type="button" className="link" onClick={() => { if (confirm(`Delete the connector ${c.name}? What it brought stays.`)) void act(() => di.deleteConnector(ws, c.id), "Deleted."); }}>Delete</button></>}</>}</td></tr>)}</tbody></table>}
      {rows.length === 0 && <p className="muted small">No connector yet. Add one to bring work, builds, deployments, code quality or leave from Jira, Azure DevOps, GitHub, SonarQube, Jenkins and others. It only reads: what it brings is previewed and applied after approval.</p>}
      {may && !f && <button type="button" onClick={() => setF(empty())}>Add a connector</button>}
      {may && f && <form className="panel" onSubmit={(e) => { e.preventDefault(); const { id, ...body } = f;
        void act(() => (id ? di.changeConnector(ws, id, body) : di.addConnector(ws, body)), "Connector saved. Press Pull now, or wait for its schedule.").then((r) => r && setF(null)); }}>
        <div className="di-fields">
          <label className="field"><span>System</span><select value={f.kind} disabled={!!f.id} onChange={(e) => setF({ ...f, kind: e.target.value, settings: {} })}>{kinds.map((k) => <option key={k.kind} value={k.kind}>{k.title}</option>)}</select></label>
          <label className="field"><span>Name</span><input value={f.name} required maxLength={120} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          {Object.entries(HINT[f.kind] ?? ids?.fields ?? {}).filter(([k]) => k !== "release_id").map(([k, hint]) => <label key={k} className="field"><span>{labelOf(k)}{ids?.needs.includes(k) && " *"}</span>
            <input value={f.settings[k] ?? ""} placeholder={hint} required={ids?.needs.includes(k)} onChange={(e) => setF({ ...f, settings: { ...f.settings, [k]: e.target.value } })} /></label>)}
          <label className="field"><span>Schedule</span><select value={f.schedule_minutes} onChange={(e) => setF({ ...f, schedule_minutes: Number(e.target.value) })}>{EVERY.map(([m, t]) => <option key={m} value={m}>{t}</option>)}</select></label>
          {ids?.brings === "items" && <label className="field"><span>Items no longer found</span><select value={f.missing_policy} onChange={(e) => setF({ ...f, missing_policy: e.target.value })}>{["keep", "mark_missing", "archive"].map((k) => <option key={k}>{k}</option>)}</select></label>}
          <label className="field"><span>Active</span><input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} /></label>
        </div>
        <div className="di-inline"><button type="submit" className="primary" disabled={busy}>Save</button><button type="button" className="link" onClick={() => setF(null)}>Cancel</button></div>
      </form>}
    </section>
  );
}
