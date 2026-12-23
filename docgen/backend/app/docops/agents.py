"""The agents of continuous documentation, as the Agents page and the MCP tool list show them (app/api/reference.py).

Each is rule-based (no model), reads the approved evidence of the project's reference run, and at most proposes: a documentation
update proposal waits for a person with the right to handle source changes."""
from __future__ import annotations

WS = {"project_id": {"type": "string", "description": "The project (workspace) id"}}


def _schema(required: list[str] | None = None, **props) -> dict:
    return {"type": "object", "required": ["project_id", *(required or [])], "properties": {**WS, **props}}


DOCS_AGENTS = [
    {"key": "change_impact", "title": "Code change impact analysis",
     "description": "Which requirements, APIs, data models, diagrams, tests and documents a pull request or a set of changed files affects.",
     "how": ["Reads the pull request's changed files (git.pull_files) and the code at its merge commit",
             "Matches them with the files step 11 analysed; finds endpoints, calls and data models added, removed or changed",
             "Follows citations to documents and sections; matches requirements by citation or by what the endpoint does",
             "Adds test cases of Delivery Intelligence that test the stories, and test files in the change"],
     "proposes": "A documentation update proposal listing the affected documents (only when asked, or for merged pull requests)",
     "http": {"method": "POST", "path": "/api/projects/{ws_id}/docops/impact"}, "permission": "work",
     "input": _schema(["repo"], repo={"type": "string"}, number={"type": "integer"}, files={"type": "array", "items": {"type": "object"}},
                      propose={"type": "boolean"})},
    {"key": "update_proposals", "title": "Documentation update proposals",
     "description": "Merged pull requests and check findings become proposals; approving one starts an update run of only the affected documents.",
     "how": ["Merged pull requests arrive through the GitHub webhook, Delivery Intelligence's GitHub connector and the scheduled check",
             "Each pull request is analysed once; a proposal is made when documents are affected",
             "Approval (permission publish) records the change for step 19 and starts an update run",
             "The regenerated documents are reviewed at step 15 and published at step 17 as usual"],
     "proposes": "Nothing by itself: a person approves or rejects each proposal",
     "http": {"method": "GET", "path": "/api/projects/{ws_id}/docops/proposals"}, "permission": "see",
     "input": _schema(status={"type": "string", "enum": ["proposed", "approved", "rejected"]})},
    {"key": "architecture_drift", "title": "Architecture drift detection",
     "description": "Compares the code at the branch head with the approved architecture, HLD, LLD and context diagrams.",
     "how": ["Compares the pinned commit of each approved repository with its branch head",
             "Finds endpoints, calls between components, data models and dependencies the approved design does not have, or that are gone"],
     "proposes": "An update of the HLD, LLD, context diagrams or SDD that drifted",
     "http": {"method": "POST", "path": "/api/projects/{ws_id}/docops/checks/drift"}, "permission": "work", "input": _schema()},
    {"key": "api_contract", "title": "API contract monitoring",
     "description": "Compares a deployed API's OpenAPI/Swagger specification with the approved one.",
     "how": ["Reads the deployed specification from an address, an environment of Delivery Intelligence, or an upload",
             "Reports operations missing or undocumented, and changed parameters, request fields and status codes"],
     "proposes": "An update of the API documentation and the LLD of the features concerned",
     "http": {"method": "POST", "path": "/api/projects/{ws_id}/docops/checks/contract"}, "permission": "work",
     "input": _schema(url={"type": "string"}, environment={"type": "string"}, spec={"type": "string"})},
    {"key": "tech_debt", "title": "Technical debt documentation",
     "description": "Deprecated APIs, deprecated or loosely pinned libraries, and architectural weaknesses, as a register.",
     "how": ["Reads deprecations in the specification and the code, and the manifests at the pinned commit",
             "Adds open dependency findings of Delivery Intelligence's security insight",
             "Finds calls without an endpoint, undocumented endpoints, shared data stores and very large files"],
     "proposes": "An update of the HLD and SDD; the register downloads as Markdown",
     "http": {"method": "POST", "path": "/api/projects/{ws_id}/docops/checks/debt"}, "permission": "work", "input": _schema()},
    {"key": "knowledge_graph", "title": "Knowledge graph and traceability",
     "description": "Connects requirements, stories, APIs, repositories, services, tests, documents and pull requests from the evidence.",
     "how": ["Builds nodes from the approved baselines, the analysis, the documents and Delivery Intelligence",
             "Draws edges only from citations, code analysis and links the records hold",
             "Derives the traceability matrix: per requirement its stories, APIs, services, tests and documents, with gaps flagged"],
     "proposes": "Nothing: it only reads",
     "http": {"method": "GET", "path": "/api/projects/{ws_id}/docops/graph"}, "permission": "see",
     "input": _schema(focus={"type": "string"}, depth={"type": "integer"})},
]


def catalogue() -> list[dict]:
    return [{**a, "uses_model": False, "mcp": {"name": f"docs_{a['key']}", "read_only": a["http"]["method"] == "GET",
                                               "description": f"{a['title']}: {a['description']} {a['proposes']}.",
                                               "input_schema": a["input"]}} for a in DOCS_AGENTS]
