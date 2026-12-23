"""Integration of test automation intelligence (app/delivery/intel/eng_tests.py): BrowserStack Automate. It only reads.

* browserstack.builds: the latest builds of the account (name, status, when).
* browserstack.sessions: the sessions of one build (each a test on one browser or device), with status, reason, browser, OS, device and
  the links to the public session page and its video. Without a build, the latest build is read.

Live when BROWSERSTACK_USERNAME and BROWSERSTACK_ACCESS_KEY exist on the server, otherwise a labelled mock that answers with a fixed
demonstration build: four sessions on two devices, one of them failed.
"""
from __future__ import annotations

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.engineering import Engineering, add
from app.tools.http import HttpClient
from app.tools.jira import obj

BUILD = {"type": "string", "pattern": "^[A-Za-z0-9_.\\-]{0,100}$"}
LIMIT = {"type": "integer", "minimum": 1, "maximum": 500}


def session(s: dict) -> dict:
    """One Automate session in the shape the connector and the upload read (the REST answer wraps it in automation_session)."""
    s = s.get("automation_session") if isinstance(s.get("automation_session"), dict) else s
    return {k: s.get(k) for k in ("hashed_id", "name", "status", "reason", "duration", "browser", "browser_version", "os", "os_version", "device",
                                  "build_name", "build_hashed_id", "project_name", "public_url", "browser_url", "video_url", "logs", "created_at")}


class BrowserStackIntegration(Integration):
    name = "browserstack"

    def __init__(self, username: str, access_key: str):
        self.http = HttpClient("https://api.browserstack.com", auth=(username, access_key))

    async def health(self) -> HealthResult:
        d = (await self.http.get("/automate/plan.json")).json()
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"BrowserStack Automate ({d.get('automate_plan', 'plan')})")

    async def builds(self, limit: int = 20) -> ToolResult:
        rows = (await self.http.get("/automate/builds.json", params={"limit": min(limit, 100)})).json()
        out = [(b.get("automation_build") or b) for b in rows if isinstance(b, dict)]
        return ToolResult(ok=True, source_ref="BROWSERSTACK:builds", data={"builds": out[:limit]})

    async def sessions(self, build: str = "", limit: int = 100) -> ToolResult:
        info: dict = {}
        if not build:
            latest = (await self.http.get("/automate/builds.json", params={"limit": 1})).json()
            if not latest:
                return ToolResult(ok=True, source_ref="BROWSERSTACK:none", data={"build": {}, "sessions": []})
            info = latest[0].get("automation_build") or latest[0]
            build = info.get("hashed_id") or ""
        rows = (await self.http.get(f"/automate/builds/{build}/sessions.json", params={"limit": min(limit, 100)})).json()
        out = [session(s) for s in rows if isinstance(s, dict)]
        return ToolResult(ok=True, source_ref=f"BROWSERSTACK:{build}", data={"build": {"hashed_id": build, "name": info.get("name", "")}, "sessions": out[:limit]})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="browserstack.builds", integration=self.name, description="The latest BrowserStack Automate builds.",
                              input_schema=obj([], limit=LIMIT)), self.builds, cache_ttl=60),
                Tool(ToolSpec(name="browserstack.sessions", integration=self.name,
                              description="The sessions (tests per browser or device) of a BrowserStack Automate build; the latest build when none is given.",
                              input_schema=obj([], build=BUILD, limit=LIMIT)), self.sessions, cache_ttl=60)]


# ------------------------------------------------------------------ demonstration data

MOCK_BUILD = {"hashed_id": "demo-build-42", "name": "web regression #42", "status": "failed", "duration": 412}
MOCK_SESSIONS = [  # name, status, reason, browser, version, os, os version, device, seconds
    ("checkout > pays with a saved card", "passed", "", "chrome", "120.0", "Windows", "11", None, 41),
    ("checkout > pays with a saved card", "failed", "Expected 'Payment confirmed' to be visible", "safari", "17", "ios", "17", "iPhone 15", 63),
    ("search > finds a course by title", "passed", "", "chrome", "120.0", "Windows", "11", None, 22),
    ("search > finds a course by title", "passed", "", "safari", "17", "ios", "17", "iPhone 15", 30),
]


def _builds(a: dict) -> dict:
    return {"builds": [MOCK_BUILD], "mock": True}


def _sessions(a: dict) -> dict:
    out = []
    for n, (name, status, reason, br, ver, os_, osv, dev, sec) in enumerate(MOCK_SESSIONS, start=1):
        sid = f"demo{n:04d}"
        out.append({"hashed_id": sid, "name": name, "status": status, "reason": reason, "duration": sec, "browser": br, "browser_version": ver,
                    "os": os_, "os_version": osv, "device": dev, "build_name": MOCK_BUILD["name"], "build_hashed_id": MOCK_BUILD["hashed_id"],
                    "project_name": "learning-portal", "public_url": f"https://automate.browserstack.example.invalid/builds/{MOCK_BUILD['hashed_id']}/sessions/{sid}",
                    "video_url": f"https://automate.browserstack.example.invalid/sessions/{sid}/video", "created_at": "2026-12-21T09:00:00Z"})
    return {"build": {"hashed_id": MOCK_BUILD["hashed_id"], "name": MOCK_BUILD["name"]}, "sessions": out[: a.get("limit", 100)], "mock": True}


add(Engineering("browserstack",
                lambda s: BrowserStackIntegration(s.browserstack_username, s.browserstack_access_key)
                if getattr(s, "browserstack_username", None) and getattr(s, "browserstack_access_key", None) else None,
                lambda: BrowserStackIntegration("x", "x").tools(), {"browserstack.builds": _builds, "browserstack.sessions": _sessions}))
