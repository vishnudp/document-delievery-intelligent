"""Mock adapters. Deterministic, offline, and always labelled mock=True so nothing downstream mistakes them for evidence."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.tools import mock_data as md
from app.tools.delivery_connectors import FIXTURES as DELIVERY_FIXTURES
from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec


class MockNotFound(LookupError):
    pass


def _need(v):
    if v is None:
        raise MockNotFound("404 Not Found (mock)")
    return v


FIXTURES: dict[str, Callable[[dict[str, Any]], Any]] = {
    "jira.get_issue": lambda a: md.issue(a["key"]),
    "jira.search": lambda a: md.search(a.get("jql", ""), a.get("max_results", 50)),
    "jira.get_remote_links": lambda a: md.remote_links(a["key"]),
    "jira.download_attachment": lambda a: _need(md.download("jira", a["attachment_id"])),
    "jira.ticket_types": lambda a: _need(md.ticket_types(a["project"])),
    "jira.ticket_fields": lambda a: md.ticket_fields(a["type_id"]),
    "jira.create_issue": lambda a: md.create_issue(a["fields"]),
    "jira.attach_file": lambda a: md.attach_to_issue(a["key"], a["name"]),
    "ticket_tool.create": lambda a: md.create_ticket(a["title"], a["description"]),
    "confluence.get_page": lambda a: _need(md.page(a["page_id"])),
    "confluence.resolve_link": lambda a: _need(None),
    "confluence.search": lambda a: md.confluence_search(a["cql"], a.get("limit", 25)),
    "confluence.list_attachments": lambda a: md.attachments(a["page_id"]),
    "confluence.list_spaces": lambda a: md.spaces(a.get("key")),
    "confluence.space_operations": lambda a: {"operations": [{"operation": "create", "targetType": "page"}]},
    "confluence.find_page": lambda a: md.find_page(a["space_id"], a["title"]),
    "confluence.create_page": lambda a: md.create_page(a["space_id"], a["title"], a["body"], a.get("parent_id")),
    "confluence.update_page": lambda a: _need(md.update_page(a["page_id"], a["title"], a["body"], a["version"])),
    "confluence.attach_file": lambda a: md.attach_file(a["page_id"], a["name"]),
    "confluence.download_attachment": lambda a: _need(md.download("confluence", a["download_path"])),
    "git.get_repo": lambda a: md.repo(a["repo"]),
    "git.list_branches": lambda a: md.branches(a["repo"]),
    "git.branch_heads": lambda a: md.branch_heads(a["repo"]),
    "git.get_commit": lambda a: _need(md.commit(a["repo"], a["ref"])),
    "git.list_dir": lambda a: _need(md.list_dir(a.get("path", ""))),
    "git.last_commit_for_path": lambda a: md.last_commit(a["path"]),
    "git.get_tree": lambda a: _need(md.tree(a["repo"], a["ref"])),
    "git.get_file": lambda a: _need(md.file(a["repo"], a["path"], a.get("ref"))),
    "git.compare": lambda a: _need(md.compare(a["repo"], a["base"], a["head"])),
    "git.list_commits": lambda a: md.list_commits(a["repo"], a["sha"], a.get("since"), a.get("path")),
    "git.get_pull": lambda a: _need(md.get_pull(a["repo"], a["number"])),
    "git.pull_files": lambda a: _need(md.pull_files(a["repo"], a["number"])),
    "git.create_tree": lambda a: md.create_tree(a["repo"], a["base_tree"], a["files"]),
    "git.create_commit": lambda a: md.create_commit(a["repo"], a["message"], a["tree"], a["parent"]),
    "git.create_ref": lambda a: md.create_ref(a["repo"], a["branch"], a["sha"]),
    "git.create_pull": lambda a: md.create_pull(a["repo"], a["title"], a["head"], a["base"], a["body"]),
    "postman.get_collection": lambda a: md.collection(a["collection_uid"]),
    **DELIVERY_FIXTURES,
}


class MockIntegration(Integration):
    mock = True

    def __init__(self, name: str, reason: str, tool_specs: list[ToolSpec]):
        self.name = name
        self.reason = reason
        self._specs = tool_specs

    async def health(self) -> HealthResult:
        return HealthResult(integration=self.name, ok=True, mode="mock",
                            detail=f"mock adapter in use ({self.reason}); results are not real evidence")

    def tools(self) -> list[Tool]:
        def make(spec: ToolSpec):
            async def handler(**args) -> ToolResult:
                fixture = FIXTURES.get(spec.name)
                if fixture is None:
                    return ToolResult(ok=True, mock=True, source_ref=f"MOCK:{spec.name}",
                                      data={"mock": True, "note": "No mock data for this tool."})
                try:
                    data = fixture(args)
                except (MockNotFound, ValueError) as e:
                    return ToolResult(ok=False, mock=True, error=str(e))
                return ToolResult(ok=True, mock=True, source_ref=f"MOCK:{spec.name}", data=data)
            # nothing that can change under simulation is cached for long
            ttl = 0 if ("download" in spec.name or not spec.read_only or spec.name in ("git.get_pull",)) else 2
            return Tool(spec, handler, cache_ttl=ttl)
        return [make(s) for s in self._specs]
