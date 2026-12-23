import json

import pytest

from app.llm.router import WorkspaceLLMPolicy
from app.tools.base import ToolPermissionError


@pytest.mark.asyncio
async def test_mock_tools_validate_and_label(make_container):
    c = make_container()
    bad = await c.tools.call("jira.get_issue", {"key": "not a key"})
    assert not bad.ok and "invalid arguments" in bad.error
    good = await c.tools.call("jira.get_issue", {"key": "KB-9854"})
    assert good.ok and good.mock
    again = await c.tools.call("jira.get_issue", {"key": "KB-9854"})
    assert again.cached
    with pytest.raises(ToolPermissionError):
        await c.tools.call("jira.get_issue", {"key": "KB-1"}, allowed={"confluence.search"})


@pytest.mark.asyncio
async def test_agent_calls_tool_then_cites_observation(make_container):
    script = iter([
        json.dumps({"action": "call_tool", "tool": "jira.get_issue", "args": {"key": "KB-9854"},
                    "reason": "need the epic", "result": None}),
        json.dumps({"action": "final", "reason": "done", "tool": None, "args": None,
                    "result": {"findings": [{"statement": "Issue KB-9854 was fetched (mock data).",
                                             "citations": ["TOOL:1"], "confidence": "low"}],
                               "open_questions": []}}),
    ])
    c = make_container(responder=lambda alias, req: next(script))
    res = await c.agent.run("Describe KB-9854", {"jira.get_issue"}, WorkspaceLLMPolicy())
    assert res.findings[0]["citations"] == ["TOOL:1"]
    assert res.used_mock_data and res.steps[0].tool == "jira.get_issue"
