"""Agent loop: the model picks one allowed tool per step; observations become citable SOURCES; the final answer
goes through the same output guard as every other prompt. Used from stage 6 (source discovery) onward."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from app.llm.router import WorkspaceLLMPolicy
from app.prompts.runner import PromptRunner
from app.tools.base import ToolRegistry, ToolResult

MAX_OBSERVATION_CHARS = 6000


@dataclass
class AgentStep:
    n: int
    action: str
    tool: str | None
    args: dict | None
    reason: str
    ok: bool | None = None
    source_id: str | None = None
    error: str | None = None


@dataclass
class AgentResult:
    findings: list[dict]
    open_questions: list[str]
    steps: list[AgentStep] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    used_mock_data: bool = False


class AgentRunner:
    def __init__(self, prompts: PromptRunner, tools: ToolRegistry, max_steps: int = 6):
        self.prompts = prompts
        self.tools = tools
        self.max_steps = max_steps

    async def run(self, goal: str, allowed_tools: set[str], policy: WorkspaceLLMPolicy,
                  context: dict[str, Any] | None = None, seed_sources: list[dict] | None = None,
                  model_override: str | None = None, on_call=None) -> AgentResult:
        sources: list[dict] = list(seed_sources or [])
        steps: list[AgentStep] = []
        used_mock = False
        specs = self.tools.specs(allowed_tools)
        for n in range(1, self.max_steps + 1):
            inputs = {"goal": goal, "context": context or {}, "step": n, "max_steps": self.max_steps,
                      "must_finish": n == self.max_steps}
            res = await self.prompts.run("agent.tool_use", inputs, sources, policy,
                                         model_override=model_override, tools=specs, on_call=on_call)
            d = res.data
            step = AgentStep(n, d["action"], d.get("tool"), d.get("args"), d["reason"])
            steps.append(step)
            if d["action"] == "final" or n == self.max_steps:
                result = d.get("result") or {"findings": [], "open_questions": ["Agent stopped without a result."]}
                return AgentResult(result["findings"], result["open_questions"], steps, sources, used_mock)
            tr: ToolResult = await self.tools.call(d.get("tool") or "", d.get("args") or {}, allowed=allowed_tools)
            step.ok, step.error = tr.ok, tr.error
            used_mock = used_mock or tr.mock
            sid = f"TOOL:{n}"
            step.source_id = sid
            text = json.dumps(tr.data if tr.ok else {"error": tr.error}, ensure_ascii=False, default=str)
            sources.append({"id": sid, "title": f"{d.get('tool')} {json.dumps(d.get('args'))}",
                            "ref": tr.source_ref, "mock": tr.mock, "text": text[:MAX_OBSERVATION_CHARS]})
        raise RuntimeError("unreachable")
