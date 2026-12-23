import json

import pytest

from app.config import Settings
from app.domain.code import analyze_repo_files, endpoints_in, models_in, normalize_path
from app.domain.openapi import build, validate
from app.domain.storage import safe_child
from app.prompts.guard import check_output
from app.prompts.registry import PromptRegistry

SPRING = """@RestController
@RequestMapping("/api/tutor")
public class TutorController {
  @GetMapping("/sessions/{id}")
  public Session get(@PathVariable String id) { return service.get(id); }
  @PostMapping("/sessions")
  public ResponseEntity<Session> start() { return ResponseEntity.status(201).build(); }
}
@Entity
class Session { private String topic; private Long learnerId; }
"""
FASTAPI = """from fastapi import APIRouter
router = APIRouter(prefix="/api/forum")

@router.get("/threads")
def threads():
    return {"items": []}

@router.post("/threads/{thread_id}/replies", status_code=201)
def reply(thread_id: str):
    return {"ok": True}
"""
NEST = """@Controller('passbook')
export class PassbookController {
  @Get(':userId')
  get() {}
  @Patch(':userId/competencies')
  update() {}
}
"""


def test_spring_fastapi_nest_endpoints():
    sp = {(e["method"], e["path"]) for e in endpoints_in("src/TutorController.java", SPRING)}
    assert sp == {("GET", "/api/tutor/sessions/{id}"), ("POST", "/api/tutor/sessions")}
    fa = {(e["method"], e["path"]) for e in endpoints_in("app/forum.py", FASTAPI)}
    assert fa == {("GET", "/api/forum/threads"), ("POST", "/api/forum/threads/{thread_id}/replies")}
    ne = {(e["method"], e["path"]) for e in endpoints_in("src/passbook.controller.ts", NEST)}
    assert ne == {("GET", "/passbook/{userId}"), ("PATCH", "/passbook/{userId}/competencies")}
    assert [m["name"] for m in models_in("x.java", SPRING)] == ["Session"]


def test_irrelevant_files_are_not_used():
    files = [{"path": "src/routes/billing.js", "text": "router.get('/api/billing', h)", "why": "API folder"},
             {"path": "src/routes/tutor.js", "text": "router.get('/api/tutor', h)", "why": "API folder"}]
    r = analyze_repo_files("o/r", "backend", files, ["tutor"])
    assert [f["path"] for f in r["files"]] == ["src/routes/tutor.js"]


def test_postman_only_requests_are_reported_not_added():
    eps = [{"method": "GET", "path": "/api/events", "repo": "o/r", "file": "a.js", "line": 3, "statuses": ["200"],
            "handler": "", "framework": "express"}]
    pm = [{"name": "List", "method": "GET", "url": "{{baseUrl}}/api/events?dept=x", "folder": "", "description": "",
           "body": ""},
          {"name": "Old export", "method": "GET", "url": "{{baseUrl}}/api/events/export", "folder": "", "description": "",
           "body": ""}]
    spec, rec = build("Event Hub", eps, pm, "v")
    assert list(spec["paths"]) == ["/api/events"] and validate(spec) == []
    assert spec["paths"]["/api/events"]["get"]["parameters"][0]["name"] == "dept"
    assert [x["path"] for x in rec["only_in_postman"]] == ["/api/events/export"]
    assert normalize_path("{{baseUrl}}/api/events/:id?x=1") == normalize_path("/api/events/{eventId}")


def test_literal_guard_catches_invented_numbers_and_paths():
    t = PromptRegistry(Settings().prompts_dir).get("documents.section")
    src = {"REQ:X-FR-001": "Learners are notified within 5 minutes."}

    def reply(stmt):
        return json.dumps({"paragraphs": [{"kind": "paragraph", "statement": stmt, "citations": ["REQ:X-FR-001"],
                                           "confidence": "high"}], "open_questions": []})
    assert check_output(reply("Learners are notified within 5 minutes."), t, set(src), src)[1].ok
    rep = check_output(reply("Learners are notified within 10 minutes."), t, set(src), src)[1]
    assert not rep.ok and "'10'" in rep.errors[0]
    rep = check_output(reply("Notifications use POST /api/notify."), t, set(src), src)[1]
    assert not rep.ok and "/api/notify" in rep.errors[0]


@pytest.mark.asyncio
async def test_publishing_safety(make_container):
    c = make_container()
    from app.tools.base import ToolPermissionError
    sha = "a" * 40
    with pytest.raises(ToolPermissionError):  # write tools need explicit approval
        await c.tools.call("git.create_ref", {"repo": "mock-org/igot-docs", "branch": "docs/x", "sha": sha})
    bad = await c.tools.call("git.create_ref", {"repo": "mock-org/igot-docs", "branch": "main", "sha": sha},
                             allow_write=True)
    assert not bad.ok and "invalid arguments" in bad.error  # only new docs/ branches, never main
    with pytest.raises(ValueError):
        safe_child(__import__("pathlib").Path("/tmp"), "../etc/passwd")
