"""The API reference and the catalogue of reusable agents, models and tools, for signed-in people (Help → API and agents reference).

/api/reference/openapi is the server's own OpenAPI schema. It is not public: in password mode /openapi.json and /docs are off, and
this route needs a signed-in account like every other route outside auth.OPEN.

/api/reference/agents is read from the registries the application runs on, so it cannot drift from the code:
  * delivery agents          app/delivery/agents (AGENTS): deterministic analyses of a project, no model
  * prompt templates         app/prompts/templates (PromptRegistry): every model task of the Documentation Pipeline, with its model route
  * model calls              app/delivery/ai.py and app/assistant/engine.py: the other model tasks (PURPOSES in app/domain/metrics.py)
  * assistant capabilities   app/assistant/capabilities.py (CAPABILITIES): what the assistant can answer or do
  * connector tools          app/tools (ToolRegistry): read-only calls to Jira, Confluence, GitHub ...; they already carry a JSON schema
  * models and routes        app/llm/llm_config.yaml: model aliases and the fallback chain of each task
Every entry carries `mcp`: the tool an MCP server would offer for it, with its input schema and the HTTP call it wraps.
System prompts and secrets are never part of it; only names, descriptions and schemas.
"""
from __future__ import annotations

import ast
import copy
import inspect
import re
import sys
import textwrap
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.routing import APIRoute

from app.api.deps import get_container
from app.container import Container

router = APIRouter(prefix="/api/reference", tags=["reference"])

# Where each prompt template is used: the step or screen that runs it (from the code that names it).
TEMPLATE_USE = {
    "system.model_readiness_probe": ("docs", "Pipeline step Start (readiness check): checks that each chosen model answers", "POST /api/runs/{run_id}/stages/1/start"),
    "agent.tool_use": ("docs", "Pipeline step Source discovery: the agent that picks connector tools (Jira, Confluence, Git) to find evidence for a feature", "POST /api/runs/{run_id}/stages/6/start"),
    "requirements.extract": ("docs", "Pipeline step Requirement consolidation: reads the requirements out of each source of a feature", "POST /api/runs/{run_id}/stages/9/start"),
    "requirements.consolidate": ("docs", "Pipeline step Requirement consolidation: merges the requirements of all sources and removes duplicates", "POST /api/runs/{run_id}/stages/9/start"),
    "diagram.connections": ("docs", "Pipeline step Code and API analysis: the connections drawn in the architecture diagram", "POST /api/runs/{run_id}/stages/11/start"),
    "documents.section": ("docs", "Pipeline step Generation engine: writes a document one section at a time; also Quick create", "POST /api/runs/{run_id}/stages/13/start"),
    "documents.whole": ("docs", "Pipeline step Generation engine: writes a whole document in one request (models with a long context)", "POST /api/runs/{run_id}/stages/13/start"),
    "gap.classify": ("docs", "GAP analysis: classifies what the sources cover against the expected documents", "POST /api/runs/{run_id}/gap/{fid}"),
}

# Model calls outside the prompt templates: (part, where, route or note, HTTP call that starts it)
MODEL_CALLS = {
    "delivery.report_summary": ("delivery", "Reports: a short summary of a sprint or status report", "POST /api/projects/{ws_id}/delivery/reports/{report_id}/summary"),
    "delivery.meeting_actions": ("delivery", "Meetings: proposes action items from the notes or transcript", "POST /api/projects/{ws_id}/delivery/meetings/{meeting_id}/suggest"),
    "assistant.read_question": ("assistant", "Assistant: reads what a question asks (project, period, item)", "POST /api/assistant/conversations/{cid}/messages"),
    "assistant.route_question": ("assistant", "Assistant: chooses the capability that answers a question", "POST /api/assistant/conversations/{cid}/messages"),
    "assistant.phrase_answer": ("assistant", "Assistant: puts the answer, built from records, in plain words", "POST /api/assistant/conversations/{cid}/messages"),
}

# In plain words, for Help → Agents: how each delivery agent works, where it runs and what it may propose (from the module docstrings).
AGENT_HOW = {
    "data_health": {
        "how": ["Reads every work item, worklog and period of the project in the hub.",
                "Scores five checks with fixed weights: completeness, actual effort recorded, freshness, duplicates (same kind and title) and dependencies.",
                "Shows each check with its formula and the records behind it; below the minimum sample it says 'insufficient data' and gives no score."],
        "runs": ["Overview → Check the data", "Workflows: Period start, Quarter planning", "Assistant: 'How healthy is our data?'"],
        "proposes": "Optionally that the data is accepted as the basis for this period's analyses (a person decides)."},
    "plan_check": {
        "how": ["Sprint: adds the estimates of the stories and tasks in the sprint and compares them with the sprint's capacity.",
                "Quarter: sizes the epics of the quarter by T-shirt size and compares them with the capacity of its sprints.",
                "Reports the load (committed ÷ capacity) and the share of work without an estimate."],
        "runs": ["Workflows: Quarter planning, Sprint planning"],
        "proposes": "Advice, for example 'take about 40 h out of Sprint 4' when the load is above capacity."},
    "delivery_review": {
        "how": ["After a sprint or quarter, compares what was committed with what was done.",
                "Lists spill-over, unplanned work that came in, recorded effort against the estimate, and the share of effort that was QA.",
                "Uses the same plan as the Plan screen, so the figures match."],
        "runs": ["Workflows: Sprint review (then closes the sprint after approval), Quarter review"],
        "proposes": "Closing the period, through the workflow's approval step."},
    "estimation_review": {
        "how": ["For each T-shirt size, takes the finished items of that size with recorded effort.",
                "Compares their median effort with the sizing table (setting estimation.tshirt_hours), and development effort with QA effort.",
                "Where a size has enough items and is off by more than the tolerance, works out a new table."],
        "runs": ["Plan → Estimation review", "Workflow: Quarter review", "Assistant: 'How good were our estimates?'"],
        "proposes": "estimation.calibrate: a new sizing table for this project only; always needs a person with Approve estimation."},
    "delivery_forecast": {
        "how": ["Velocity = the estimate of the work finished in each of the last closed sprints (setting forecast.velocity_sprints).",
                "Remaining hours ÷ average velocity, with best and worst sprint for a range; a seeded Monte Carlo draw gives 50%, 85% and 95% dates.",
                "Green, amber, red against the end date; grey when there are fewer than two closed sprints or too much unestimated work.",
                "What-if: take items out, or change a person's time, and see the new range."],
        "runs": ["Forecast screen (and its what-if)", "Assistant: 'When will we finish?'"],
        "proposes": "Advice in the Decisions register when the forecast is amber or red."},
    "test_progress": {
        "how": ["Takes the test cases linked to the work items of the sprint (and their children), grouped by feature: the epic above each story.",
                "For the chosen day, counts each case with its latest result on or before that day, recorded since the sprint started.",
                "Works out executed (passed + failed), pass rate and pending (not run, blocked or failed), the change since the day before, and the share of the sprint gone by.",
                "Marks each feature blocked, behind, on track or done, and lists the blockers: blocked tests, open defects and blocked items."],
        "runs": ["Quality and testing → Daily test progress (any day)", "Overview → Testing today", "Assistant: 'How much of this sprint's testing is done?'",
                 "Every morning after the Jira test cases connector, with the Teams digest"],
        "proposes": "Optionally (propose=true) advice in the register when features are behind or blocked; it never changes a result."},
    "release_readiness": {
        "how": ["Checks the quality gates of a release (settings qa.gate_*): latest test results, open blocking defects, UAT sign-offs and code quality.",
                "Shows each gate as passed or failed with the records behind it."],
        "runs": ["DevOps and release → Release readiness"],
        "proposes": "release.approve when every gate passes; always needs a person with Approve releases to production, and is refused as stale if a gate changed since."},
}

ASK_SCHEMA = {"type": "object", "required": ["text"], "properties": {
    "text": {"type": "string", "minLength": 1, "maxLength": 2000, "description": "The question, in plain words"},
    "page": {"type": "object", "description": "Where the person is", "properties": {"project_id": {"type": ["string", "null"]}, "page": {"type": "string"}}},
    "style": {"type": ["string", "null"], "enum": ["standard", "executive", "vendor", None]}}}


def _step_name(http: str) -> str:
    """'POST /api/runs/{run_id}/stages/6/start' → 'Source discovery'; the GAP analysis call → 'GAP analysis'."""
    from app.pipeline.stages import STAGE_BY_NO
    m = re.search(r"/stages/(\d+)/", http)
    return STAGE_BY_NO[int(m.group(1))].title if m else "GAP analysis" if "/gap/" in http else ""


def _paths(app) -> set[tuple[str, str]]:
    return {(m, getattr(r, "path", "")) for r in app.routes for m in getattr(r, "methods", ()) or ()}


# The groups of the API (OpenAPI tags), with proper names and one line each. Tags not listed keep their own name.
GROUPS = {
    "workspaces": ("Projects (pipeline)", "Create, read and change projects of the Documentation Pipeline."),
    "projects": ("Projects", "The project list, archive, delete and the settings both parts share."),
    "members": ("Project members", "Who is in a project and with which roles."),
    "roles": ("Roles and permissions", "The roles of the organisation and of each project, and what each may do."),
    "pipeline": ("Pipeline runs", "Start a run, read its steps, start, reopen or stop a step, and approve or reject a gate."),
    "workflow": ("Pipeline workflow", "The 19 steps of the pipeline and the order they run in."),
    "step 2: import": ("Bulk import of features", "Paste feature names, Jira keys or links, or pick features from Jira (pipeline step Bulk import)."),
    "steps 3-5: features": ("Features: resolve, action and documents", "Remove duplicates, choose Create, Update or Skip per feature, and pick the documents (steps Parse and resolve, Action per feature, Document selection)."),
    "step 6: sources": ("Sources of a feature", "Find, add, upload and approve the Jira issues, Confluence pages, files and code a feature is documented from (steps Source discovery and Gate A)."),
    "steps 8-10": ("Extraction and requirements", "Text read from the sources, the requirement inventory, conflicts and open questions (steps Extract and normalize, Requirement consolidation, Gate B)."),
    "steps 11-15": ("Analysis, generation and approval", "Code and API analysis, writing the documents, cross-document checks and document approval (steps 11 to 15)."),
    "steps 16-19": ("Preview, publish and monitor", "Publication preview, publishing through a pull request, completion and watching the sources for changes."),
    "feature master and documents": ("Features and documents", "The feature library: every feature of a project, its documents and their versions."),
    "single documents and prompts": ("Quick create and writing instructions", "Write one document without a full run, and the project's own writing instructions."),
    "GAP analysis": ("GAP analysis", "What the code does against what was asked, per requirement."),
    "GAP tickets": ("GAP tickets", "Turn GAP findings into Jira tickets, after approval."),
    "Playwright": ("User manual and UI checks", "Screens captured with Playwright for the user manual and the UI part of the GAP analysis."),
    "docs site": ("Docs site", "The published documentation site of a project: versions, pages and search."),
    "public site": ("Public docs site", "What visitors may read without an account."),
    "confluence": ("Confluence", "Spaces, pages and publishing to Confluence."),
    "integrations": ("Integrations", "The connections of a project (Jira, Confluence, GitHub, Postman) and their health."),
    "llm": ("Models of a project", "Which models a project may use, and the readiness check."),
    "models": ("Models of the platform", "Models added on this installation and released to organisations."),
    "metrics": ("Usage and cost", "Tokens, requests and cost by part, project, feature and document."),
    "organisation": ("Organisation", "The organisation's profile, logo, limits, connections and activity."),
    "platform": ("Platform", "Organisations, administrators and limits of the whole installation (platform administrators)."),
    "people and sign-in": ("People and sign-in", "Log in and out, passwords, accounts and single sign-on."),
    "delivery": ("Delivery Intelligence", "Periods, work items, effort, estimates, forecast, quality, meetings, reports, finance, decisions, workflows and agents of a project, and the organisation's delivery settings."),
    "assistant": ("Assistant", "Ask questions, conversations, confirmations, and the assistant's settings, usage and audit."),
    "reference": ("Reference", "This reference: the OpenAPI schema and the catalogue of agents."),
}

# Path parameters that recur, in words.
PARAMS = {
    "ws_id": "The project id (shown in the address as #ws-<id>)", "run_id": "The id of a pipeline run of a project",
    "stage_no": "The number of a pipeline step, 1 to 19", "fid": "The id of a feature", "feature_id": "The id of a feature",
    "doc_id": "The id of a document", "document_id": "The id of a document", "cid": "The id of an assistant conversation",
    "message_id": "The id of an assistant message", "decision_id": "The id of a decision in the register", "item_id": "The id of a work item",
    "period_id": "The id of a quarter, sprint, release or phase", "agent_key": "The key of a delivery agent, for example data_health",
    "run_id_": "The id of an agent run", "meeting_id": "The id of a meeting", "report_id": "The id of a report", "org_id": "The id of an organisation",
    "tenant_id": "The id of an organisation", "user": "The user name of an account", "source_id": "The id of a source", "batch_id": "The id of an import",
    "version": "A version number", "key": "A key, as listed by the matching GET call", "code": "The code of a document, A to J",
}

_VERB = {"start": "Start", "stop": "Stop", "reopen": "Reopen", "approve": "Approve", "reject": "Reject", "confirm": "Confirm", "propose": "Propose",
         "publish": "Publish", "archive": "Archive", "restore": "Restore", "close": "Close", "suggest": "Ask the local model to suggest", "summary": "Write the summary of",
         "preview": "Preview", "check": "Check", "test": "Test", "sync": "Synchronise", "export": "Export", "import": "Import", "upload": "Upload",
         "review": "Review", "decide": "Decide", "rerun": "Run again", "cancel": "Cancel", "login": "Log in", "logout": "Log out", "runs": "Run"}


def _words(seg: str) -> str:
    return seg.replace("-", " ").replace("_", " ")


def _scope(path: str) -> str:
    if path.startswith("/api/projects/{ws_id}/delivery"):
        return " of a project, in Delivery Intelligence"
    if path.startswith("/api/projects/{ws_id}/assistant"):
        return " of a project's assistant"
    if path.startswith(("/api/projects/{ws_id}", "/api/workspaces/{ws_id}")):
        return " of a project"
    if path.startswith("/api/runs/{run_id}"):
        return " of a pipeline run"
    if path.startswith("/api/organisation"):
        return " of the organisation"
    if path.startswith("/api/platform"):
        return " of the platform"
    if path.startswith("/api/assistant"):
        return " of your assistant"
    return ""


def explain(method: str, path: str) -> str:
    """A sentence for a route that has no docstring, from its method and path."""
    segs = [x for x in path.split("/") if x and x != "api"]
    last = segs[-1] if segs else ""
    one = last.startswith("{")
    names = [x for x in segs if not x.startswith("{")]
    thing = _words(names[-1]) if names else "resource"
    scope = _scope(path)
    if not one and last in _VERB and len(names) > 1:
        what = _words(names[-2])
        return f"{_VERB[last]} {'the' if path.count('{') else ''} {what.rstrip('s') if path.endswith('}/' + last) or segs[-2].startswith('{') else what}{scope}.".replace("  ", " ")
    if method == "get":
        return f"Read one {thing.rstrip('s')}{scope}." if one else f"List or read the {thing}{scope}."
    if method == "post":
        return f"Add a {thing.rstrip('s')}{scope}." if not one else f"Act on one {thing.rstrip('s')}{scope}."
    if method in ("put", "patch"):
        return f"Change {'one' if one else 'the'} {thing.rstrip('s') if one else thing}{scope}."
    if method == "delete":
        return f"Delete {'one' if one else 'the'} {thing.rstrip('s') if one else thing}{scope}."
    return ""


def _returns(fn) -> list[str]:
    """The keys of the dicts a handler returns, read from its code; empty when it returns something else."""
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):
        return []
    keys: list[str] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Return) and isinstance(n.value, ast.Dict):
            for k in n.value.keys:
                if isinstance(k, ast.Constant) and isinstance(k.value, str) and k.value not in keys:
                    keys.append(k.value)
    return keys


def _access(route, src: str, path: str) -> list[str]:
    from app import roles
    names: set[str] = set()
    stack = [route.dependant]
    while stack:
        d = stack.pop()
        for x in d.dependencies:
            names.add(getattr(x.call, "__name__", ""))
            stack.append(x)
    out = []
    if path in auth_open():
        out.append("Anyone, without signing in")
    if "platform_admin" in names:
        out.append("Platform administrators")
    elif "organisation_admin" in names:
        out.append("Organisation administrators")
    for perm in dict.fromkeys(re.findall(r"require\(db, [\w.\[\]\"']+, \w+, \"(\w+)\"", src)):
        out.append(f"Project permission: {roles.TEXT.get(perm, perm)} ({perm})")
    if not out:
        out.append("A member of the project" if "{ws_id}" in path or "{run_id}" in path else "Anyone signed in")
    return out


def auth_open() -> set[str]:
    from app.auth import OPEN
    return set(OPEN)


def enrich(app) -> dict[str, Any]:
    spec = copy.deepcopy(app.openapi())
    for r in app.routes:
        if not isinstance(r, APIRoute) or not r.include_in_schema:
            continue
        try:
            src = inspect.getsource(r.endpoint)
        except (OSError, TypeError):
            src = ""
        mod = r.endpoint.__module__.replace(".", "/") + ".py"
        for m in r.methods:
            op = spec["paths"].get(r.path_format, {}).get(m.lower())
            if op is None:
                continue
            if not op.get("description"):
                op["description"] = explain(m.lower(), r.path_format)
                op["x-described"] = "from the path"
            op["x-access"] = _access(r, src, r.path_format)
            op["x-returns"] = _returns(r.endpoint)
            op["x-handler"] = f"{mod}: {r.endpoint.__name__}"
            for prm in op.get("parameters", []):
                if not prm.get("description") and prm.get("name") in PARAMS:
                    prm["description"] = PARAMS[prm["name"]]
    used = {t for i in spec["paths"].values() for o in i.values() if isinstance(o, dict) for t in o.get("tags", [])}
    spec["tags"] = [{"name": t, "x-title": GROUPS.get(t, (t.capitalize(), ""))[0], "description": GROUPS.get(t, ("", ""))[1]} for t in sorted(used)]
    return spec


@router.get("/openapi")
def openapi(request: Request) -> dict[str, Any]:
    """The OpenAPI 3 schema of this server: every route, its parameters, request body and responses. Each operation also carries
    x-access (who may call it), x-returns (the fields of its answer, read from the code), x-handler (where it is written), and a
    description made from its path where the code has none (x-described)."""
    return enrich(request.app)


def _source(a) -> str:
    """The code of an agent's class; an insight's agent is made from its definition (app/delivery/insights.py), so read its compute function."""
    for obj in (getattr(getattr(a, "insight", None), "compute", None), type(a)):
        if obj is None:
            continue
        try:
            return inspect.getsource(obj)
        except (OSError, TypeError):
            continue
    return ""


@router.get("/agents")
def agents(request: Request, c: Container = Depends(get_container)) -> dict[str, Any]:
    """Reusable agents, model tasks, assistant capabilities, connector tools and models, each with the MCP tool it would become."""
    s = c.settings
    cfg = c.router.config
    models = [{"alias": a, "provider": m.provider, "model": m.model, "locality": m.locality, "context_window": m.context_window,
               "structured_output": m.structured_output, "routes": [r for r, chain in cfg.routes.items() if a in chain]}
              for a, m in cfg.models.items()]
    routes = [{"route": r, "chain": chain, "local_chain": [a for a in chain if cfg.models[a].locality == "local"]} for r, chain in cfg.routes.items()]

    out: dict[str, Any] = {"models": models, "routes": routes, "online_allowed": cfg.policy.allow_online,
                           "delivery_agents": [], "prompts": [], "model_calls": [], "capabilities": [], "tools": []}

    if s.delivery_intelligence:
        from app.delivery import agents as _registered, orchestrator as _o  # noqa: F401  (registers them, with those that live in their module)
        from app.delivery.agents.base import AGENTS, AgentResult
        result = AgentResult.model_json_schema()
        for a in AGENTS.values():
            doc = (sys.modules[type(a).__module__].__doc__ or "").strip().split("\n")[0]
            params = a.Params.model_json_schema()
            out["delivery_agents"].append({
                "key": a.key, "title": a.title, "description": a.description, "about": doc, "module": a.module,
                "uses_model": any(w in _source(a) for w in ("ask_json", "router.", "runner.run")),
                "timeout_s": a.timeout_s, "params": params, "result": result, **AGENT_HOW.get(a.key, {"how": list(getattr(a, "how", [])), "runs": list(getattr(a, "runs", [])), "proposes": getattr(a, "proposes", "")}),
                "reusable": {"insight": f"GET /api/projects/{{ws_id}}/delivery/insights/{a.key}", "report": f"GET /api/projects/{{ws_id}}/delivery/insights/{a.key}/report"} if hasattr(a, "insight") else None,
                "http": {"method": "POST", "path": "/api/projects/{ws_id}/delivery/agents/" + a.key + "/runs", "body": {"params": "<params>"},
                         "permission": "delivery_work", "list": "GET /api/projects/{ws_id}/delivery/agents",
                         "result": "GET /api/projects/{ws_id}/delivery/agent-runs/{run_id}"},
                "mcp": {"name": f"delivery_{a.key}", "read_only": True,
                        "description": f"{a.title}: {a.description}. Proposals go to the Decisions register; nothing is changed without approval.",
                        "input_schema": {"type": "object", "required": ["project_id"], "properties": {
                            "project_id": {"type": "string", "description": "The project (workspace) id"}, "params": params}}},
            })

    from app.docops.agents import catalogue as _docs_agents   # continuous documentation (rule-based, no model)
    out["docs_agents"] = _docs_agents()

    for p in c.prompts.list():
        t = c.prompts.get(p["id"])
        part, where, http = TEMPLATE_USE.get(p["id"], ("docs", "", ""))
        chain = cfg.routes.get(t.route, cfg.routes.get("default", []))
        out["prompts"].append({
            "id": t.id, "version": t.version, "description": t.description, "part": part, "where": where, "http": http, "route": t.route,
            "step": _step_name(http),
            "in_process": f"await container.runner.run(\"{t.id}\", inputs, sources, policy)",
            "chain": chain, "local_chain": [a for a in chain if a in cfg.models and cfg.models[a].locality == "local"],
            "grounding": t.grounding.model_dump(), "temperature": t.generation.temperature, "max_tokens": t.generation.max_tokens,
            "output_schema": t.output_schema,
            "mcp": {"name": "docs_" + t.id.replace(".", "_"), "read_only": True,
                    "description": f"{t.description} Answers carry citations to their sources; unsupported statements are left out.",
                    "input_schema": {"type": "object", "properties": {
                        "inputs": {"type": "object", "description": "The values the template reads"},
                        "sources": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}, "text": {"type": "string"}}},
                                    "description": "Evidence the answer may cite"},
                        "model": {"type": "string", "enum": [a for a in chain if a in cfg.models], "description": "A model alias of its route"}}}},
        })

    from app.domain.metrics import PURPOSES
    for key, (part, where, http) in MODEL_CALLS.items():
        out["model_calls"].append({"purpose": key, "label": PURPOSES.get(key, key), "part": part, "where": where, "http": http,
                                   "route": "the organisation's model (local first)"})

    if s.assistant:
        from app.assistant import capabilities
        for k in sorted(capabilities.load().values(), key=lambda x: (x.area, x.key)):
            out["capabilities"].append({
                "key": k.key, "title": k.title, "area": k.area, "kind": k.kind, "module": k.module, "permission": k.permission,
                "classification": k.classification, "needs_project": k.needs_project, "visitor": k.visitor,
                "description": k.description, "examples": list(k.examples[:4]) or list(k.suggestions[:3]),
            })
        out["assistant"] = {"http": {"method": "POST", "path": "/api/assistant/conversations/{cid}/messages", "body": ASK_SCHEMA,
                                     "first": "POST /api/assistant/conversations {\"title\": \"...\"} → {id}"},
                            "mcp": {"name": "assistant_ask", "read_only": False,
                                    "description": "Ask the shared assistant about projects in plain words. It answers from the records the account's roles may see; "
                                                   "actions it proposes need a confirmation (POST /api/assistant/messages/{message_id}/confirm).",
                                    "input_schema": ASK_SCHEMA}}

    for spec in c.tools.specs():
        out["tools"].append({**spec, "mcp": {"name": spec["name"].replace(".", "_"), "read_only": spec.get("read_only", True),
                                             "description": spec["description"], "input_schema": spec["input_schema"]}})

    have = _paths(request.app)
    out["counts"] = {"routes": len(have), "delivery_agents": len(out["delivery_agents"]), "docs_agents": len(out["docs_agents"]), "prompts": len(out["prompts"]),
                     "model_calls": len(out["model_calls"]), "capabilities": len(out["capabilities"]), "tools": len(out["tools"]),
                     "models": len(models)}
    return out
