import { useEffect, useMemo, useState, type ReactNode } from "react";
import { request } from "./api";
import { Fold, Folds } from "./components/Folds";
import { matches, SearchBox, usePaged } from "./components/Listing";
import "./reference.css";

/*
 * Help → Platform: "Agents: who does what" (#agents) and "API reference and MCP" (#api-reference).
 * Both are read from the server (/api/reference/agents and /api/reference/openapi, app/api/reference.py), so they follow the code.
 */

type Json = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
interface Mcp { name: string; read_only: boolean; description: string; input_schema: Json }
interface DeliveryAgent { key: string; title: string; description: string; about: string; module: string; uses_model: boolean; timeout_s: number;
  params: Json; how: string[]; runs: string[]; proposes: string; http: { method: string; path: string; permission: string; list: string; result: string }; mcp: Mcp }
/** An agent of continuous documentation (app/docops): rules, no model; findings become update proposals. */
interface DocsAgent { key: string; title: string; description: string; how: string[]; proposes: string; http: { method: string; path: string }; mcp: Mcp }
interface Prompt { step: string; id: string; version: string; description: string; part: string; where: string; http: string; in_process: string; route: string; chain: string[]; local_chain: string[];
  grounding: { require_citations: boolean; quote_field: string | null; check_literals: boolean }; temperature: number; max_tokens: number; output_schema: Json; mcp: Mcp }
interface ModelCall { purpose: string; label: string; part: string; where: string; http: string }
interface Capability { key: string; title: string; area: string; kind: string; module: string | null; permission: string | null; classification: string; needs_project: boolean; visitor: boolean; description: string; examples: string[] }
interface Tool { name: string; description: string; input_schema: Json; read_only: boolean; integration: string; mcp: Mcp }
interface Model { alias: string; provider: string; model: string; locality: "local" | "online"; context_window: number; structured_output: string; routes: string[] }
interface Catalogue {
  models: Model[]; routes: { route: string; chain: string[]; local_chain: string[] }[]; online_allowed: boolean;
  delivery_agents: DeliveryAgent[]; docs_agents?: DocsAgent[]; prompts: Prompt[]; model_calls: ModelCall[]; capabilities: Capability[]; tools: Tool[];
  assistant?: { http: { method: string; path: string; first: string }; mcp: Mcp };
  counts: Record<string, number>;
}

const PART: Record<string, string> = { delivery: "Delivery Intelligence", docs: "Documentation Pipeline", assistant: "Assistant" };

function useLoad<T>(path: string): { data: T | null; error: string | null } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { request<T>(path).then(setData, (e: Error) => setError(e.message)); }, [path]);
  return { data, error };
}

function Hero({ title, lede, kind }: { title: string; lede: string; kind: string }) {
  return <header className={`hero hero--platform hero--${kind} panel__head`}><div><h1>{title}</h1><p className="lede">{lede}</p></div></header>;
}

function Copy({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  if (!navigator.clipboard) return null;
  return <button type="button" className="link ref-copy" onClick={() => navigator.clipboard.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); })}>{done ? "Copied" : label}</button>;
}

function Code({ children, lang }: { children: string; lang?: string }) {
  return <div className="ref-code"><div className="ref-code__bar"><span>{lang ?? "json"}</span><Copy text={children} /></div><pre><code>{children}</code></pre></div>;
}

// ------------------------------------------------------------------------------------------------ schemas: types and examples

function deref(root: Json, s: Json | undefined): Json {
  let x = s ?? {};
  for (let i = 0; i < 8 && x.$ref; i++) x = x.$ref.split("/").slice(1).reduce((o: Json, k: string) => o?.[k], root) ?? {};
  return x;
}

function typeOf(root: Json, s: Json | undefined, depth = 0): string {
  if (!s) return "any";
  if (s.$ref) return s.$ref.split("/").pop();
  const alt = s.anyOf ?? s.oneOf;
  if (alt) return alt.map((a: Json) => typeOf(root, a, depth + 1)).join(" | ");
  if (s.allOf?.length === 1) return typeOf(root, s.allOf[0], depth + 1);
  if (s.enum) return s.enum.map((e: unknown) => JSON.stringify(e)).join(" | ");
  if (s.type === "array") return `${typeOf(root, s.items, depth + 1)}[]`;
  if (Array.isArray(s.type)) return s.type.join(" | ");
  return s.format ? `${s.type} (${s.format})` : s.type ?? (s.properties ? "object" : "any");
}

function example(root: Json, s: Json | undefined, seen: Set<string> = new Set(), depth = 0): unknown {
  if (!s || depth > 6) return null;
  if (s.$ref) {
    if (seen.has(s.$ref)) return {};
    return example(root, deref(root, s), new Set([...seen, s.$ref]), depth + 1);
  }
  if (s.example !== undefined) return s.example;
  if (s.default !== undefined) return s.default;
  if (s.enum) return s.enum[0];
  const alt = s.anyOf ?? s.oneOf;
  if (alt) return example(root, alt.find((a: Json) => a.type !== "null") ?? alt[0], seen, depth + 1);
  if (s.allOf) return Object.assign({}, ...s.allOf.map((a: Json) => example(root, a, seen, depth + 1)));
  const t = Array.isArray(s.type) ? s.type.find((x: string) => x !== "null") : s.type;
  if (t === "array") return [example(root, s.items, seen, depth + 1)];
  if (t === "object" || s.properties) {
    const o: Json = {};
    for (const [k, v] of Object.entries<Json>(s.properties ?? {})) o[k] = example(root, v, seen, depth + 1);
    return o;
  }
  if (t === "integer") return s.minimum ?? 0;
  if (t === "number") return s.minimum ?? 0;
  if (t === "boolean") return false;
  if (t === "string") return s.format === "date-time" ? "2026-12-21T10:00:00Z" : s.format === "date" ? "2026-12-21" : s.format === "binary" ? "<file>" : s.title ? `<${s.title.toLowerCase()}>` : "string";
  return null;
}

/** The fields of an object schema as rows: name, type, required, description. */
function Fields({ root, schema }: { root: Json; schema: Json }) {
  const s = deref(root, schema);
  const props = Object.entries<Json>(s.properties ?? {});
  if (!props.length) return <p className="small muted">Type: <code>{typeOf(root, schema)}</code></p>;
  const req = new Set<string>(s.required ?? []);
  return (
    <table className="small ref-fields">
      <thead><tr><th>Field</th><th>Type</th><th>Description</th></tr></thead>
      <tbody>{props.map(([k, v]) => <tr key={k}><td><code>{k}</code>{req.has(k) && <span className="ref-req" title="Required">*</span>}</td><td><code>{typeOf(root, v)}</code></td>
        <td>{v.description ?? deref(root, v).description ?? ""}{v.default !== undefined && <span className="muted"> Default: <code>{JSON.stringify(v.default)}</code></span>}</td></tr>)}</tbody>
    </table>
  );
}

// ------------------------------------------------------------------------------------------------ the API reference

const METHODS = ["get", "post", "put", "patch", "delete"] as const;
type Method = (typeof METHODS)[number];
interface Op { method: Method; path: string; tag: string; op: Json }


function Operation({ root, o }: { root: Json; o: Op }) {
  const [open, setOpen] = useState(false);
  const op = o.op;
  const params: Json[] = (op.parameters ?? []).map((p: Json) => deref(root, p));
  const body = op.requestBody && deref(root, op.requestBody);
  const bodyType = body && Object.keys(body.content ?? {})[0];
  const bodySchema = body?.content?.[bodyType]?.schema;
  const payload = bodySchema && bodyType === "application/json" ? JSON.stringify(example(root, bodySchema), null, 2) : null;
  const curl = `curl -X ${o.method.toUpperCase()} "$BASE${o.path}" \\\n  -b cookies.txt${payload ? ` \\\n  -H "Content-Type: application/json" \\\n  -d '${JSON.stringify(example(root, bodySchema))}'` : ""}`;
  return (
    <div className={`ref-op ref-op--${o.method} ${open ? "ref-op--open" : ""}`}>
      <button type="button" className="ref-op__head" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className={`ref-method ref-method--${o.method}`}>{o.method.toUpperCase()}</span>
        <code className="ref-op__path">{o.path}</code>
        <span className="ref-op__summary">{op.summary}</span>
        {op.deprecated && <span className="chip-static">Deprecated</span>}
      </button>
      {open && <div className="ref-op__body">
        <h4>What it does</h4>
        <p className="ref-op__desc">{op.description ? op.description.replace(/\n(?!\n)/g, " ").replace(/\n+/g, "\n\n") : <span className="muted">No description.</span>}</p>
        <dl className="ref-dl ref-op__facts">
          <dt>Who may call</dt><dd>{(op["x-access"] ?? []).join(" · ") || "Anyone signed in"}</dd>
          <dt>Returns</dt><dd>{op["x-returns"]?.length ? <>An object with {op["x-returns"].map((k: string, i: number) => <span key={k}>{i > 0 && ", "}<code>{k}</code></span>)}</> : "JSON (see the response below)"}</dd>
          <dt>Written in</dt><dd><code>{op["x-handler"]}</code></dd>
        </dl>
        <h4>Parameters</h4>
        {params.length ? <table className="small ref-fields"><thead><tr><th>Name</th><th>In</th><th>Type</th><th>Description</th></tr></thead>
          <tbody>{params.map((p) => <tr key={`${p.in}-${p.name}`}><td><code>{p.name}</code>{p.required && <span className="ref-req" title="Required">*</span>}</td><td>{p.in}</td>
            <td><code>{typeOf(root, p.schema)}</code></td><td>{p.description ?? p.schema?.description ?? ""}{p.schema?.default !== undefined && <span className="muted"> Default: <code>{JSON.stringify(p.schema.default)}</code></span>}</td></tr>)}</tbody></table>
          : <p className="small muted">None.</p>}
        {bodySchema && <>
          <h4>Request body <span className="small muted">{bodyType}{body.required ? ", required" : ""}</span></h4>
          <Fields root={root} schema={bodySchema} />
          {payload && <Code>{payload}</Code>}
        </>}
        <h4>Responses</h4>
        <div className="ref-responses">{Object.entries<Json>(op.responses ?? {}).map(([code, r0]) => {
          const r = deref(root, r0), sc = r.content?.["application/json"]?.schema;
          const ex = sc && Object.keys(deref(root, sc)).length ? JSON.stringify(example(root, sc), null, 2) : null;
          return <div key={code} className="ref-response"><span className={`ref-code-chip ref-code-chip--${code[0]}`}>{code}</span> <span>{r.description}</span>
            {sc && <span className="small muted"> · <code>{typeOf(root, sc)}</code></span>}{ex && ex !== "{}" && ex !== "null" && <Code>{ex}</Code>}</div>;
        })}</div>
        <h4>Try it from a terminal</h4>
        <Code lang="shell">{curl}</Code>
      </div>}
    </div>
  );
}

function Endpoints({ root }: { root: Json }) {
  const info: Record<string, { title: string; description: string }> = Object.fromEntries((root.tags ?? []).map((t: Json) => [t.name, { title: t["x-title"] ?? t.name, description: t.description ?? "" }]));
  const tagTitle = (t: string) => info[t]?.title ?? t.charAt(0).toUpperCase() + t.slice(1);
  const [q, setQ] = useState("");
  const [method, setMethod] = useState("");
  const [tag, setTag] = useState("");
  const ops = useMemo<Op[]>(() => Object.entries<Json>(root.paths ?? {}).flatMap(([path, item]) =>
    METHODS.filter((m) => item[m]).map((m) => ({ method: m, path, tag: item[m].tags?.[0] ?? "other", op: item[m] }))), [root]);
  const tags = useMemo(() => [...new Set(ops.map((o) => o.tag))].sort((a, b) => tagTitle(a).localeCompare(tagTitle(b))), [ops]);
  const shown = ops.filter((o) => (!method || o.method === method) && (!tag || o.tag === tag) && matches(q, o.path, o.op.summary, o.op.description, o.method, o.tag, tagTitle(o.tag)));
  const groups = tags.map((t) => [t, shown.filter((o) => o.tag === t)] as const).filter(([, l]) => l.length);
  const filtered = !!(q.trim() || method || tag);
  return (
    <>
      <SearchBox value={q} onChange={setQ} placeholder="Search a path, a word of the summary…" label="Search the endpoints" found={shown.length} total={ops.length}>
        <select aria-label="Method" value={method} onChange={(e) => setMethod(e.target.value)}><option value="">Every method</option>{METHODS.map((m) => <option key={m} value={m}>{m.toUpperCase()}</option>)}</select>
        <select aria-label="Group" value={tag} onChange={(e) => setTag(e.target.value)}><option value="">Every group</option>{tags.map((t) => <option key={t} value={t}>{tagTitle(t)}</option>)}</select>
      </SearchBox>
      <div className="ref-legend small">{METHODS.map((m) => <span key={m}><span className={`ref-method ref-method--${m}`}>{m.toUpperCase()}</span> {m === "get" ? "read" : m === "post" ? "create or run" : m === "delete" ? "remove" : "change"}</span>)}
        <span><span className="ref-req">*</span> required</span></div>
      {!groups.length && <p className="muted">No endpoint matches.</p>}
      <Folds key={filtered ? `f-${q}-${method}-${tag}` : "all"} label="Groups of endpoints" noun="groups" initial={filtered ? "all" : "first"}>
        {groups.map(([t, list]) => <Fold key={t} id={`tag-${t}`} title={tagTitle(t)} note={`${list.length} endpoint${list.length === 1 ? "" : "s"}`}>
          {info[t]?.description && <p className="ref-intro">{info[t].description}</p>}
          <div className="ref-ops">{list.map((o) => <Operation key={`${o.method} ${o.path}`} root={root} o={o} />)}</div>
        </Fold>)}
      </Folds>
    </>
  );
}

// ------------------------------------------------------------------------------------------------ MCP

function mcpTools(c: Catalogue, groups: Set<string>) {
  const tool = (m: Mcp, calls: string) => ({ name: m.name, description: m.description, inputSchema: m.input_schema, annotations: { readOnlyHint: m.read_only }, "x-calls": calls });
  return [
    ...(groups.has("agents") ? [...c.delivery_agents, ...(c.docs_agents ?? [])].map((a) => tool(a.mcp, `${a.http.method} ${a.http.path}`)) : []),
    ...(groups.has("assistant") && c.assistant ? [tool(c.assistant.mcp, `${c.assistant.http.method} ${c.assistant.http.path}`)] : []),
    ...(groups.has("prompts") ? c.prompts.map((p) => tool(p.mcp, p.http)) : []),
    ...(groups.has("tools") ? c.tools.map((t) => tool(t.mcp, `in process: tools.call("${t.name}", args)`)) : []),
  ];
}

const MCP_GROUPS: [string, string, string][] = [
  ["agents", "Delivery agents", "Data health, plan check, reviews, estimation, forecast, release readiness; and the continuous documentation checks. Read the project; proposals go to Decisions or to update proposals."],
  ["assistant", "The assistant", "One tool that asks the shared assistant; it uses every capability the account's roles allow."],
  ["prompts", "Model tasks", "The grounded prompt templates of the pipeline (requirements, documents, GAP). Run inside pipeline steps."],
  ["tools", "Connector tools", "Jira, Confluence, Git and more. Some write (create issue, update page); mark them carefully in your MCP client."],
];

function McpPanel({ c }: { c: Catalogue }) {
  const [groups, setGroups] = useState(new Set(["agents", "assistant"]));
  const tools = mcpTools(c, groups);
  const text = JSON.stringify({ name: "docgen-platform", version: "1.0.0", tools }, null, 2);
  const download = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "application/json" }));
    a.download = "mcp-tools.json"; a.click(); URL.revokeObjectURL(a.href);
  };
  return (
    <div className="ref-mcp">
      <section className="ref-steps">
        <h2>How an MCP server would use these</h2>
        <ol>
          <li><strong>One account for the server.</strong> Create a person in Organisation → People with only the roles its tools need. The MCP server signs in with <code>POST /api/auth/login</code> and keeps the session cookie. Every call is checked against that account's roles, as for a person.</li>
          <li><strong>One MCP tool per agent or capability.</strong> Each tool below names the HTTP call it wraps (<code>x-calls</code>). Delivery agents return a result with findings, metrics with formulas, proposals, data quality and confidence.</li>
          <li><strong>Changes stay governed.</strong> Agents and the assistant never change anything by themselves: what they propose waits in Decisions for a person with the right role.</li>
          <li><strong>Models stay local.</strong> Model tasks run on this server's routes, local models first. Nothing an MCP client sends is passed to an online model unless the organisation allows it.</li>
        </ol>
      </section>
      <fieldset className="ref-groups"><legend>Tools to include</legend>
        {MCP_GROUPS.map(([k, t, d]) => <label key={k}><input type="checkbox" checked={groups.has(k)} onChange={() => setGroups((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; })} />
          <span><strong>{t}</strong> <span className="small muted">({k === "agents" ? c.delivery_agents.length + (c.docs_agents?.length ?? 0) : k === "assistant" ? (c.assistant ? 1 : 0) : k === "prompts" ? c.prompts.length : c.tools.length})</span><br /><span className="small muted">{d}</span></span></label>)}
      </fieldset>
      <div className="ref-mcp__bar"><span className="small muted">{tools.length} tools · {tools.filter((t) => !t.annotations.readOnlyHint).length} may change data</span>
        <button type="button" className="primary" data-icon="download" onClick={download} disabled={!tools.length}>Download mcp-tools.json</button></div>
      <table className="small ref-fields">
        <thead><tr><th>MCP tool</th><th>Effect</th><th>Calls</th></tr></thead>
        <tbody>{tools.map((t) => <tr key={t.name}><td><code>{t.name}</code></td><td>{t.annotations.readOnlyHint ? <span className="ref-chip ref-chip--read">Reads</span> : <span className="ref-chip ref-chip--write">May change data</span>}</td><td><code>{t["x-calls"]}</code></td></tr>)}</tbody>
      </table>
      <Code>{text}</Code>
    </div>
  );
}

const ERRORS: [string, string][] = [
  ["400", "The request cannot be read, for example a file of the wrong kind."],
  ["401", "Not signed in, or the session ended. Log in again."],
  ["403", "Signed in, but the account's role does not allow it, or the request came from another site."],
  ["404", "Not found, or not visible to this account (another project or organisation looks the same as a missing one)."],
  ["409", "Not possible now: for example a step that cannot start yet, or a decision that went stale. The detail says why."],
  ["422", "A field is missing or not valid. The detail names it."],
  ["429", "Too many attempts, for example failed log-ins. Wait and try again."],
];

function BeforeYouStart({ count, version }: { count: number; version: string }) {
  const base = window.location.origin;
  return (
    <section className="ref-start">
      <div className="ref-start__card"><h2>Address</h2>
        <p><code>{base}</code>. Every path below starts with <code>/api</code>. {count} endpoints, OpenAPI {version}.</p></div>
      <div className="ref-start__card"><h2>Sign in</h2>
        <p>Log in once and keep the session cookie. Every call is checked against the roles of that account, exactly as for a person on screen.</p>
        <Code lang="shell">{`curl -c cookies.txt -X POST "${base}/api/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"user": "<user>", "password": "<password>"}'`}</Code>
        <p className="small muted">A program on a server sends no <code>Origin</code> header (or this server's own). A browser page of another site is refused for anything but reading.</p></div>
      <div className="ref-start__card"><h2>Conventions</h2>
        <ul>
          <li>JSON in and out; files are sent as <code>multipart/form-data</code>.</li>
          <li>Ids are strings. A project id is the part after <code>#ws-</code> in the address.</li>
          <li>Times are ISO 8601 in UTC, for example <code>2026-12-21T10:00:00Z</code>.</li>
          <li>Changes that matter are proposed, not done: they return a decision that waits in Decisions.</li>
        </ul></div>
      <div className="ref-start__card ref-start__card--wide"><h2>Errors</h2>
        <p className="small muted">Every error is JSON: <code>{`{"detail": "what went wrong, in words"}`}</code></p>
        <table className="small ref-fields"><tbody>{ERRORS.map(([c, t]) => <tr key={c}><td><span className={`ref-code-chip ref-code-chip--${c[0]}`}>{c}</span></td><td>{t}</td></tr>)}</tbody></table></div>
    </section>
  );
}

export function ApiReference() {
  const spec = useLoad<Json>("/api/reference/openapi");
  const count = spec.data ? Object.values<Json>(spec.data.paths ?? {}).reduce((n, i) => n + METHODS.filter((m) => i[m]).length, 0) : 0;
  return (
    <main className="main reference">
      <Hero kind="api" title="API reference" lede="Every endpoint of this server: what it does, who may call it, its parameters, request payload and responses, with a ready-to-run example. Read from the running server, so it is always current." />
      {spec.error && <div className="notice notice--error" role="alert">{spec.error}</div>}
      {spec.data ? <><BeforeYouStart count={count} version={spec.data.openapi} /><h2 className="ref-h2">Endpoints</h2><Endpoints root={spec.data} /></>
        : !spec.error && <p className="muted">Reading the API…</p>}
      <p className="small muted ref-foot">To use the agents from other tools, see <a href="#mcp">MCP: use the agents elsewhere</a>.</p>
    </main>
  );
}

const ELSEWHERE: [string, string, string][] = [
  ["Your editor", "VS Code, Cursor, JetBrains or Claude Code: ask \"is Sprint 4 at risk?\" or \"which defects block release 1.2?\" while you code.", "delivery_delivery_forecast, delivery_release_readiness, assistant_ask"],
  ["A desktop AI assistant", "Any assistant that speaks MCP (for example Claude Desktop) can answer about your projects with this platform's own figures.", "assistant_ask, delivery agents"],
  ["The QA team's morning report", "The daily test progress of the sprint (executed, passed, pending, blockers by feature) posted to the team channel or read out by an assistant at stand-up, without anyone consolidating sheets and Jira.", "delivery_test_progress, assistant_ask"],
  ["CI/CD pipelines", "Before a deployment, run Release readiness; post the gates on the pull request and stop the job when a gate fails.", "delivery_release_readiness"],
  ["Team chat", "A Teams or Slack bot posts the data health on Monday and the forecast after each sprint; people ask the assistant from the channel.", "delivery_data_health, delivery_delivery_forecast, assistant_ask"],
  ["Your own agents", "Agent frameworks with MCP support (Claude Agent SDK, LangGraph, Semantic Kernel and others) use the agents as tools in larger flows, for example a weekly PMO report across projects.", "every tool"],
  ["Jira and Confluence automation", "An automation rule calls the API when a sprint closes, so the review and the estimation check run without anyone pressing a button.", "delivery_delivery_review, delivery_estimation_review"],
  ["Portfolio and PMO tools", "Dashboards outside the platform read the same figures (data health, forecast, maturity) instead of computing their own.", "delivery agents, API"],
];

const SERVER_SAMPLE = (base: string) => `# A small MCP server for this platform (Python, the official "mcp" package: pip install mcp httpx).
# It signs in once with a service account and turns each agent into an MCP tool.
import os, httpx
from mcp.server.fastmcp import FastMCP

BASE = os.environ.get("DOCGEN_URL", "${base}")
http = httpx.Client(base_url=BASE, timeout=120)
http.post("/api/auth/login", json={"user": os.environ["DOCGEN_USER"], "password": os.environ["DOCGEN_PASSWORD"]}).raise_for_status()
mcp = FastMCP("docgen-platform")

@mcp.tool()
def delivery_forecast(project_id: str) -> dict:
    """When the remaining work is likely to be done, with how sure it is. Proposals go to Decisions."""
    r = http.post(f"/api/projects/{project_id}/delivery/agents/delivery_forecast/runs", json={"params": {}})
    r.raise_for_status()
    return r.json()

@mcp.tool()
def assistant_ask(question: str, project_id: str | None = None) -> dict:
    """Ask the platform's assistant; it answers from the records this account may see."""
    cid = http.post("/api/assistant/conversations", json={"title": "MCP"}).json()["id"]
    r = http.post(f"/api/assistant/conversations/{cid}/messages", json={"text": question, "page": {"project_id": project_id}})
    r.raise_for_status()
    return r.json()

if __name__ == "__main__":
    mcp.run()   # stdio; add it to your MCP client's configuration`;

const CLIENTS: [string, string, string, string][] = [
  ["Claude Desktop", "claude_desktop_config.json (Settings → Developer → Edit config)", "json", `{
  "mcpServers": {
    "docgen": {
      "command": "python",
      "args": ["/path/to/docgen_mcp.py"],
      "env": { "DOCGEN_URL": "<base>", "DOCGEN_USER": "mcp.service", "DOCGEN_PASSWORD": "<password>" }
    }
  }
}`],
  ["Claude Code", "one command in a terminal", "shell", `claude mcp add docgen \\
  -e DOCGEN_URL=<base> -e DOCGEN_USER=mcp.service -e DOCGEN_PASSWORD='<password>' \\
  -- python /path/to/docgen_mcp.py`],
  ["VS Code (Copilot agent mode)", ".vscode/mcp.json in the workspace", "json", `{
  "servers": {
    "docgen": {
      "type": "stdio",
      "command": "python",
      "args": ["/path/to/docgen_mcp.py"],
      "env": { "DOCGEN_URL": "<base>", "DOCGEN_USER": "mcp.service", "DOCGEN_PASSWORD": "\${input:docgen-password}" }
    }
  },
  "inputs": [{ "id": "docgen-password", "type": "promptString", "password": true, "description": "Password of mcp.service" }]
}`],
  ["Cursor", "~/.cursor/mcp.json", "json", `{
  "mcpServers": {
    "docgen": {
      "command": "python",
      "args": ["/path/to/docgen_mcp.py"],
      "env": { "DOCGEN_URL": "<base>", "DOCGEN_USER": "mcp.service", "DOCGEN_PASSWORD": "<password>" }
    }
  }
}`],
  ["Continue with a local model (Ollama)", "config.yaml of Continue; keeps answers on your own machine", "yaml", `mcpServers:
  - name: docgen
    command: python
    args: [/path/to/docgen_mcp.py]
    env:
      DOCGEN_URL: <base>
      DOCGEN_USER: mcp.service
      DOCGEN_PASSWORD: <password>`],
];

const TROUBLE: [string, string][] = [
  ["401 Sign in first", "The service account's password is wrong, or the session ended. The sample signs in when it starts; restart the MCP server."],
  ["403 another site", "The client sent an Origin header of another site. A server-side MCP server sends none; do not set one."],
  ["403 no role", "The service account has no role in that project. Give it one under the project's Settings → People and roles."],
  ["404", "Wrong project id (the part after #ws- in the address), or a project the account may not open."],
  ["409 module is off", "The agent's module is switched off for the project or the organisation's plan. An administrator switches it on under Settings."],
  ["Slow or timeouts", "Agents read the whole project; give the HTTP client 120 seconds. The assistant waits for the local model at most assistant.phrase_seconds."],
];

function Integrate() {
  const base = window.location.origin;
  const fill = (t: string) => t.replace(/<base>/g, base);
  const [client, setClient] = useState(0);
  return (
    <div className="ref-integrate">
      <ol className="ref-howto">
        <li><h3>Create a service account</h3>
          <p>An organisation administrator opens <strong>Organisation → People</strong> and adds an account, for example <code>mcp.service</code>, with a long password.
            Give it a role only in the projects the tools may read, and only the role they need: <em>read only</em> or <em>team member</em> for questions, <em>delivery manager</em> only if it must run estimation or finance.</p></li>
        <li><h3>Check that it can sign in</h3>
          <Code lang="shell">{`curl -c cookies.txt -X POST "${base}/api/auth/login" -H "Content-Type: application/json" \\\n  -d '{"user": "mcp.service", "password": "<password>"}'
curl -b cookies.txt "${base}/api/projects/<project id>/delivery/agents"`}</Code>
          <p className="small muted">The second call lists the agents of a project and whether each is switched on for it.</p></li>
        <li><h3>Choose the tools</h3>
          <p>In <strong>Tools and setup</strong>, tick the groups and download <code>mcp-tools.json</code>. Start with the delivery agents and the assistant: they read, and anything they propose waits in Decisions.</p></li>
        <li><h3>Run a small MCP server</h3>
          <p>Save this as <code>docgen_mcp.py</code> on the machine where the MCP client runs (Python 3.10 or later), then <code>pip install mcp httpx</code>. Add a tool for each entry of <code>mcp-tools.json</code> the same way.</p>
          <Code lang="python">{SERVER_SAMPLE(base)}</Code></li>
        <li><h3>Try it before connecting a client</h3>
          <Code lang="shell">{`DOCGEN_URL=${base} DOCGEN_USER=mcp.service DOCGEN_PASSWORD='<password>' \\\n  npx @modelcontextprotocol/inspector python docgen_mcp.py`}</Code>
          <p className="small muted">The MCP Inspector opens in the browser: list the tools, call <code>delivery_forecast</code> with a project id and read the answer.</p></li>
        <li><h3>Connect your client</h3>
          <div className="tabs ref-clients" role="tablist" aria-label="MCP client">{CLIENTS.map(([n], i) =>
            <button key={n} type="button" role="tab" aria-selected={client === i} onClick={() => setClient(i)}>{n}</button>)}</div>
          <p className="small muted">{CLIENTS[client][1]}. Restart the client afterwards; the tools appear under the name <code>docgen</code>.</p>
          <Code lang={CLIENTS[client][2]}>{fill(CLIENTS[client][3])}</Code>
          <p className="small muted">Keep the password out of shared files: use the client's secret input, or an environment variable set on the machine.</p></li>
        <li><h3>Keep it safe</h3>
          <ul>
            <li>Approvals stay in the platform: agents and the assistant only propose. People approve in Decisions.</li>
            <li>Change the password regularly, and deactivate the account in Organisation → People to cut access at once.</li>
            <li>Every call is in the audit trail under the service account's name.</li>
            <li>Confidential projects: use a client with a local model (Continue or Open WebUI with Ollama), as the answers are read by the client's model.</li>
          </ul></li>
      </ol>
      <h2 className="ref-h2">When something does not work</h2>
      <table className="small ref-fields"><tbody>{TROUBLE.map(([c, t]) => <tr key={c}><td><strong>{c}</strong></td><td>{t}</td></tr>)}</tbody></table>
    </div>
  );
}

type McpTab = "setup" | "where" | "integrate";
const MCP_TABS: [McpTab, string][] = [["setup", "Tools and setup"], ["where", "Where you can use them"], ["integrate", "How to integrate"]];

export function McpGuide() {
  const { data: c, error } = useLoad<Catalogue>("/api/reference/agents");
  const [tab, setTab] = useState<McpTab>("setup");
  const next = (t: McpTab) => <button type="button" className="link" onClick={() => { setTab(t); window.scrollTo({ top: 0 }); }}>{MCP_TABS.find(([k]) => k === t)![1]}</button>;
  return (
    <main className="main reference">
      <Hero kind="mcp" title="MCP: use the agents elsewhere" lede="The Model Context Protocol (MCP) lets AI tools call other systems as tools. Each agent and the assistant of this platform can become such a tool, so other applications use the same figures, rules and approvals." />
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      <div className="tabs" role="tablist" aria-label="MCP">
        {MCP_TABS.map(([k, t]) => <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{t}</button>)}
      </div>
      {tab === "setup" ? <>
        {c ? <McpPanel c={c} /> : !error && <p className="muted">Reading the agents…</p>}
        <p className="small muted ref-foot">Next: {next("where")}. Then {next("integrate")}, step by step.</p>
      </> : tab === "where" ? <>
        <p className="ref-intro">The same agents that work inside this platform can answer in the tools your teams already use. Each card names the MCP tools it would call.</p>
        <div className="ref-cards ref-cards--where">{ELSEWHERE.map(([t, d, tools]) => (
          <article key={t} className="ref-card"><header><h3>{t}</h3></header><p>{d}</p><p className="small muted">Tools: <code>{tools}</code></p></article>))}
        </div>
        <div className="notice ref-warn"><strong>Keep the data where it may go.</strong> An MCP tool's answer is read by the model of the application that called it.
          Inside this platform only local models are used. If the calling application uses an online model, the project data in the answers goes to that model's provider.
          For confidential projects, use an MCP client that runs a local model (for example Continue, Open WebUI or your own agent with Ollama), and give the service account only the projects and roles it needs.</div>
        <p className="small muted ref-foot">Next: {next("integrate")}, step by step.</p>
      </> : <>
        <Integrate />
        <p className="small muted ref-foot">Every endpoint in detail: <a href="#api-reference">API reference</a>. What each agent does: <a href="#agents">Agents: who does what</a>.</p>
      </>}
    </main>
  );
}

// ------------------------------------------------------------------------------------------------ agents: who does what

function Chain({ chain, models }: { chain: string[]; models: Model[] }) {
  return <span className="ref-chain">{chain.map((a, i) => { const m = models.find((x) => x.alias === a);
    return <span key={a}>{i > 0 && <span className="ref-chain__arrow" aria-hidden>→</span>}<span className={`ref-chip ref-chip--${m?.locality ?? "local"}`} title={m ? `${m.provider}: ${m.model || "not set"}` : a}>{a}</span></span>; })}</span>;
}

function Params({ schema }: { schema: Json }) {
  const props = Object.entries<Json>(schema.properties ?? {});
  if (!props.length) return <span className="muted">none</span>;
  return <span>{props.map(([k, v], i) => <span key={k}>{i > 0 && ", "}<code title={v.description ?? ""}>{k}</code>{(schema.required ?? []).includes(k) && <span className="ref-req">*</span>}</span>)}</span>;
}

function Section({ children, intro }: { children: ReactNode; intro: ReactNode }) {
  return <><p className="ref-intro">{intro}</p>{children}</>;
}

function Capabilities({ list }: { list: Capability[] }) {
  const [q, setQ] = useState("");
  const shown = list.filter((k) => matches(q, k.title, k.key, k.area, k.description, ...k.examples));
  const { rows, pager } = usePaged(shown, "ref-capabilities", 10);
  return <>
    <SearchBox value={q} onChange={setQ} placeholder="Search a capability or a question…" label="Search the capabilities" found={shown.length} total={list.length} />
    <div className="table-wrap"><table className="small ref-fields">
      <thead><tr><th>Capability</th><th>Kind</th><th>Needs</th><th>Ask, for example</th></tr></thead>
      <tbody>{rows.map((k) => <tr key={k.key}><td><strong>{k.title}</strong><br /><code>{k.key}</code> <span className="ref-chip">{k.area}</span></td>
        <td>{k.kind === "action" ? <span className="ref-chip ref-chip--write">action, confirmed</span> : <span className="ref-chip ref-chip--read">{k.kind}</span>}</td>
        <td>{k.permission ?? "member"}{k.module && <><br /><span className="muted">module {k.module}</span></>}<br /><span className="muted">{k.classification}</span></td>
        <td>{k.examples.length ? <ul className="ref-examples">{k.examples.map((e) => <li key={e}>{e}</li>)}</ul> : <span className="muted">{k.description}</span>}</td></tr>)}</tbody>
    </table></div>{pager}
  </>;
}

function Tools({ list }: { list: Tool[] }) {
  const [q, setQ] = useState("");
  const shown = list.filter((t) => matches(q, t.name, t.integration, t.description));
  const { rows, pager } = usePaged(shown, "ref-tools", 10);
  return <>
    <SearchBox value={q} onChange={setQ} placeholder="Search a tool or a system…" label="Search the tools" found={shown.length} total={list.length} />
    <div className="table-wrap"><table className="small ref-fields">
      <thead><tr><th>Tool</th><th>Effect</th><th>What it does</th><th>Input</th></tr></thead>
      <tbody>{rows.map((t) => <tr key={t.name}><td><code>{t.name}</code><br /><span className="muted">{t.integration}</span></td>
        <td>{t.read_only ? <span className="ref-chip ref-chip--read">Reads</span> : <span className="ref-chip ref-chip--write">Writes</span>}</td>
        <td>{t.description}</td><td><Params schema={t.input_schema} /></td></tr>)}</tbody>
    </table></div>{pager}
  </>;
}

export function AgentsGuide() {
  const { data: c, error } = useLoad<Catalogue>("/api/reference/agents");
  return (
    <main className="main reference">
      <Hero kind="agents" title="Agents: who does what" lede="Every agent, model task and assistant capability of the platform: what it does, how it works, where it runs and what it may propose. Read from the running server, so it is always current." />
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {!c ? !error && <p className="muted">Reading the agents…</p> : <>
        <div className="ref-flow" aria-label="How the pieces work together">
          {["A screen, a workflow or a question", "An agent or capability reads the records", "Rules work out the figures; a local model only reads or rewords", "Proposals go to Decisions", "A person with the right role approves"].map((s, i) =>
            <span key={s} className="ref-flow__step"><span className="ref-flow__n">{i + 1}</span>{s}</span>)}
        </div>
        <div className="ref-stats">
          {([["delivery_agents", "Delivery agents"], ["prompts", "Model tasks"], ["model_calls", "Other model calls"], ["capabilities", "Assistant capabilities"], ["tools", "Connector tools"], ["models", "Models"]] as const).map(([k, t]) =>
            <div key={k} className="ref-stat"><strong>{c.counts[k] ?? 0}</strong><span>{t}</span></div>)}
        </div>
        <Folds label="Kinds of agents" noun="kinds">
          <Fold id="agents" title="Delivery agents" note={`${c.delivery_agents.length} · rules, no model`}>
            <Section intro={<>Each agent reads the Project Data Hub and returns a result: a summary, findings with their evidence, metrics with formula and inputs, proposals, data quality and confidence.
              It never changes anything itself. Run one with <code>POST /api/projects/{"{ws_id}"}/delivery/agents/{"{key}"}/runs</code>.</>}>
              <div className="ref-cards">{c.delivery_agents.map((a) => (
                <article key={a.key} className="ref-card">
                  <header><h3>{a.title}</h3><span className="ref-chip">{a.module}</span>{a.uses_model ? <span className="ref-chip ref-chip--local">local model</span> : <span className="ref-chip ref-chip--read">no model</span>}</header>
                  <p className="ref-card__what">{a.description}.</p>
                  {a.how.length > 0 && <><h4>How it works</h4><ol>{a.how.map((h) => <li key={h}>{h}</li>)}</ol></>}
                  {a.runs.length > 0 && <><h4>Where it runs</h4><p className="ref-runs">{a.runs.map((r) => <span key={r} className="ref-chip">{r}</span>)}</p></>}
                  {a.proposes && <><h4>What it may propose</h4><p>{a.proposes}</p></>}
                  <dl className="ref-dl"><dt>Input</dt><dd><Params schema={a.params} /></dd><dt>Key</dt><dd><code>{a.key}</code></dd><dt>MCP tool</dt><dd><code>{a.mcp.name}</code></dd></dl>
                </article>))}</div>
            </Section>
          </Fold>
          {c.docs_agents && c.docs_agents.length > 0 && <Fold id="docs-agents" title="Continuous documentation" note={`${c.docs_agents.length} · rules, no model`}>
            <Section intro={<>Each agent compares the code, the deployed API or a change with the approved documents of the latest published run. What it finds becomes an update proposal;
              a person approves it, and only then does an update run regenerate the affected documents. Pipeline, <strong>+ Continuous documentation</strong>.</>}>
              <div className="ref-cards">{c.docs_agents.map((a) => (
                <article key={a.key} className="ref-card">
                  <header><h3>{a.title}</h3><span className="ref-chip ref-chip--read">no model</span></header>
                  <p className="ref-card__what">{a.description.replace(/\.$/, "")}.</p>
                  {a.how.length > 0 && <><h4>How it works</h4><ol>{a.how.map((h) => <li key={h}>{h}</li>)}</ol></>}
                  {a.proposes && <><h4>What it may propose</h4><p>{a.proposes}</p></>}
                  <dl className="ref-dl"><dt>Key</dt><dd><code>{a.key}</code></dd><dt>HTTP</dt><dd><code>{a.http.method} {a.http.path}</code></dd>
                    <dt>MCP tool</dt><dd><code>{a.mcp.name}</code> <span className="muted">({a.mcp.read_only ? "reads" : "writes"})</span></dd>
                    {a.mcp.input_schema && Object.keys(a.mcp.input_schema).length > 0 && <><dt>Input</dt><dd><Params schema={a.mcp.input_schema} /></dd></>}</dl>
                </article>))}</div>
            </Section>
          </Fold>}
          <Fold id="prompts" title="Model tasks of the Documentation Pipeline" note={`${c.prompts.length} · grounded, with citations`}>
            <Section intro="Every task a model does in the pipeline is a versioned prompt template with an output schema. Each statement must cite a source; unsupported statements are left out. The route is the order in which models are tried: local first.">
              <div className="ref-cards">{c.prompts.map((p) => (
                <article key={p.id} className="ref-card">
                  <header><h3><code>{p.id}</code></h3><span className="ref-chip">v{p.version}</span></header>
                  <p className="ref-card__what">{p.description}</p>
                  {p.where && <p className="small"><strong>Where:</strong> {p.where}</p>}
                  <h4>Models, in order</h4><Chain chain={p.chain} models={c.models} />
                  <h4>Checks</h4>
                  <p className="small">{p.grounding.require_citations ? "Cites its sources" : "No citations"}{p.grounding.quote_field && `, quotes them word for word (${p.grounding.quote_field})`}{p.grounding.check_literals && ", numbers and URL paths must be in the sources"} · temperature {p.temperature} · up to {p.max_tokens} tokens</p>
                  <dl className="ref-dl"><dt>Output</dt><dd><Params schema={p.output_schema} /></dd><dt>Runs in</dt><dd>{p.step ? <>{p.step === "GAP analysis" ? "" : "Pipeline step "}<strong>{p.step}</strong></> : "–"} <span className="muted">(<code>{p.http}</code>)</span></dd><dt>MCP tool</dt><dd><code>{p.mcp.name}</code></dd></dl>
                </article>))}</div>
            </Section>
          </Fold>
          <Fold id="calls" title="Model calls of Delivery Intelligence and the Assistant" note={`${c.model_calls.length} · local model`}>
            <Section intro="Small, checked uses of the organisation's local model. Figures always come from the records; the model only reads text or rewords. An answer with a number that is not in the records is thrown away.">
              <div className="table-wrap"><table className="small ref-fields"><thead><tr><th>Task</th><th>Part</th><th>What it does</th><th>Started by</th></tr></thead>
                <tbody>{c.model_calls.map((m) => <tr key={m.purpose}><td><strong>{m.label}</strong><br /><code>{m.purpose}</code></td><td>{PART[m.part] ?? m.part}</td><td>{m.where}</td><td><code>{m.http}</code></td></tr>)}</tbody></table></div>
            </Section>
          </Fold>
          <Fold id="capabilities" title="Assistant capabilities" note={`${c.capabilities.length} · one shared assistant`}>
            <Section intro={<>The assistant chooses one capability per question, checks the person's role, the module and the data classification, then reads the records. Actions become a card to confirm and then a decision. Ask with <code>POST /api/assistant/conversations/{"{cid}"}/messages</code>.</>}>
              <Capabilities list={c.capabilities} />
            </Section>
          </Fold>
          <Fold id="tools" title="Connector tools" note={`${c.tools.length} · Jira, Confluence, Git and more`}>
            <Section intro="What the pipeline's source agent (in the step Source discovery) may call to find evidence, and what publishing and write-back use. Each has a JSON input schema, so it maps one-to-one to an MCP tool. Without credentials a connector uses labelled demonstration data.">
              <Tools list={c.tools} />
            </Section>
          </Fold>
          <Fold id="models" title="Models and routes" note={`${c.models.filter((m) => m.locality === "local").length} local · ${c.models.filter((m) => m.locality === "online").length} online`}>
            <Section intro={<>Code never names a model: it names a route, and the route tries its models in order until one is allowed and answers. {c.online_allowed ? "Online models are configured but used only where an organisation and the data classification allow them." : "Online models are switched off on this server."}</>}>
              <div className="table-wrap"><table className="small ref-fields"><thead><tr><th>Alias</th><th>Model</th><th>Where</th><th>Context</th><th>Used by routes</th></tr></thead>
                <tbody>{c.models.map((m) => <tr key={m.alias}><td><code>{m.alias}</code></td><td>{m.model || <span className="muted">not set</span>} <span className="muted">({m.provider})</span></td>
                  <td><span className={`ref-chip ref-chip--${m.locality}`}>{m.locality}</span></td><td>{m.context_window.toLocaleString()}</td><td>{m.routes.join(", ") || <span className="muted">only when chosen</span>}</td></tr>)}</tbody></table></div>
              <h4>Routes</h4>
              <div className="table-wrap"><table className="small ref-fields"><thead><tr><th>Route</th><th>Models, in order</th></tr></thead>
                <tbody>{c.routes.map((r) => <tr key={r.route}><td><code>{r.route}</code></td><td><Chain chain={r.chain} models={c.models} /></td></tr>)}</tbody></table></div>
            </Section>
          </Fold>
        </Folds>
        <p className="small muted ref-foot">Every endpoint: <a href="#api-reference">API reference</a>. Using the agents from other tools: <a href="#mcp">MCP</a>.</p>
      </>}
    </main>
  );
}
