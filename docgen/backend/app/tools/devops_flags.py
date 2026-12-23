"""LaunchDarkly, for feature flag intelligence (app/delivery/intel/devops_release.py). Read only: the platform never switches a flag.

Integration "launchdarkly", one tool:
* launchdarkly.flags (project_key, environments optional): the flags of a LaunchDarkly project with their state in each environment.
  GET {base}/api/v2/flags/{projectKey}?summary=0&limit=50&offset=… (and env=<key> for each environment asked for), with the header
  Authorization: <settings.launchdarkly_token> (an API access token with the Reader role). Base: settings.launchdarkly_base_url when it
  is set, else https://app.launchdarkly.com.

Bounds: 50 flags a page and at most 2 pages, so at most 100 flags a call; `truncated` says when LaunchDarkly has more (its totalCount),
and then nothing is marked as removed upstream.

What one flag becomes (the same shape the mock answers with):
    {key, name, description, tags, temporary, created_at (ISO), environments: {env_key: {on, rollout, changed_at}}}
* on: the environment's "on" switch (targeting).
* rollout: the share of users served the NEW variation, 0–1. The new variation is `true` for a boolean flag, else every variation other
  than the off variation. When the flag is off it serves its off variation, so rollout = 0. When on, the fallthrough decides: a fixed
  variation gives 1 (new) or 0 (old); a percentage rollout gives the sum of the weights of the new variations ÷ 100,000 (LaunchDarkly's
  weights add up to 100,000). Individual targets and rules are not counted: rollout is about everybody else.
* changed_at: the environment's lastModified (milliseconds since 1970) as an ISO time.

Without a token the integration answers with fixed demonstration data (marked mock): eight flags across development, qa, uat, staging and
production, named after the demonstration stories (DDMD-n), with one stale flag, one flag on in production but off in staging and one
flag that names no story. Only GET requests are made.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.engineering import Engineering, add
from app.tools.http import HttpClient
from app.tools.jira import obj

KEY = {"type": "string", "pattern": "^[A-Za-z0-9_.\\-]{1,100}$"}
ENVS = {"type": "array", "items": KEY, "maxItems": 20}
PAGE = 50
PAGES = 2


def _iso_ms(v: Any) -> str | None:
    """LaunchDarkly times (milliseconds since 1970) → ISO 8601 in UTC; None when there is none."""
    try:
        return datetime.fromtimestamp(int(v) / 1000, timezone.utc).isoformat(timespec="seconds") if v not in (None, "") else None
    except (TypeError, ValueError, OverflowError):
        return None


def _new_variations(flag: dict, env: dict) -> set[int]:
    """Indexes of the variations that count as the new behaviour: `true` for a boolean flag, else every variation but the off one."""
    values = [v.get("value") if isinstance(v, dict) else v for v in flag.get("variations") or []]
    if values and all(isinstance(v, bool) for v in values):
        return {i for i, v in enumerate(values) if v is True}
    off = env.get("offVariation")
    return {i for i in range(len(values)) if i != off}


def rollout_of(flag: dict, env: dict) -> float:
    """The share of users served the new variation in one environment (see the module's rules)."""
    if not env.get("on"):
        return 0.0
    new = _new_variations(flag, env)
    ft = env.get("fallthrough") or {}
    if isinstance(ft.get("variation"), int):
        return 1.0 if ft["variation"] in new else 0.0
    weights = ((ft.get("rollout") or {}).get("variations")) or []
    if weights:
        share = sum(int(w.get("weight") or 0) for w in weights if w.get("variation") in new) / 100_000
        return round(max(0.0, min(1.0, share)), 4)
    return 1.0


def normalise(flag: dict) -> dict:
    """One flag of LaunchDarkly's answer in the shape of this tool."""
    envs = {}
    for k, e in (flag.get("environments") or {}).items():
        if isinstance(e, dict):
            envs[str(k)] = {"on": bool(e.get("on")), "rollout": rollout_of(flag, e), "changed_at": _iso_ms(e.get("lastModified"))}
    return {"key": str(flag.get("key") or ""), "name": str(flag.get("name") or ""), "description": str(flag.get("description") or "")[:2000],
            "tags": [str(t) for t in flag.get("tags") or []][:30], "temporary": bool(flag.get("temporary", True)),
            "created_at": _iso_ms(flag.get("creationDate")), "environments": envs}


class LaunchDarklyIntegration(Integration):
    name = "launchdarkly"

    def __init__(self, token: str, base_url: str = "https://app.launchdarkly.com"):
        self.http = HttpClient(base_url, headers={"Authorization": token})

    async def health(self) -> HealthResult:
        d = (await self.http.get("/api/v2/projects", params={"limit": 1})).json()
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"LaunchDarkly, {d.get('totalCount', 'some')} project(s) readable")

    async def flags(self, project_key: str, environments: list[str] | None = None) -> ToolResult:
        out: list[dict] = []
        total = None
        for page in range(PAGES):
            params: list[tuple[str, Any]] = [("summary", 0), ("limit", PAGE), ("offset", page * PAGE)]
            params += [("env", e) for e in environments or []]
            d = (await self.http.get(f"/api/v2/flags/{project_key}", params=params)).json()   # type: ignore[arg-type]
            items = d.get("items") or []
            total = d.get("totalCount", total)
            out += [normalise(f) for f in items if isinstance(f, dict) and f.get("key")]
            if len(items) < PAGE or not ((d.get("_links") or {}).get("next")):
                break
        out = out[:PAGE * PAGES]
        truncated = bool(total and int(total) > len(out))
        return ToolResult(ok=True, source_ref=f"LAUNCHDARKLY:{project_key}/flags",
                          data={"project_key": project_key, "flags": out, "total": total if total is not None else len(out), "truncated": truncated,
                                "environments": list(environments or [])})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="launchdarkly.flags", integration=self.name,
                              description="Feature flags of a LaunchDarkly project with their state (on, rollout share, last change) in each environment. Read only.",
                              input_schema=obj(["project_key"], project_key=KEY, environments=ENVS)), self.flags, cache_ttl=60)]


# ------------------------------------------------------------------ demonstration data (keys of the demo project DDMD)

ENVIRONMENTS = ("development", "qa", "uat", "staging", "production")

# key, name, temporary, tags, created days ago, {env: (on, rollout, changed days ago)}
DEMO_FLAGS: list[tuple[str, str, bool, list[str], int, dict[str, tuple[bool, float, int]]]] = [
    ("ddmd-3-otp-sign-in", "Sign in with OTP", True, ["auth"], 40,
     {"development": (True, 1.0, 30), "qa": (True, 1.0, 25), "uat": (True, 1.0, 12), "staging": (True, 1.0, 9), "production": (True, 0.25, 2)}),
    ("ddmd-5-password-reset-v2", "New password reset", True, ["auth"], 20,
     {"development": (True, 1.0, 15), "qa": (True, 1.0, 10), "uat": (True, 1.0, 6), "staging": (True, 1.0, 4), "production": (False, 0.0, 4)}),
    ("ddmd-7-document-upload", "Document upload", True, ["documents"], 30,
     {"development": (True, 1.0, 25), "qa": (True, 1.0, 20), "uat": (True, 1.0, 14), "staging": (True, 1.0, 10), "production": (True, 1.0, 1)}),
    ("ddmd-9-payment-gateway", "Payment gateway", True, ["payments"], 25,
     {"development": (True, 1.0, 20), "qa": (True, 1.0, 18), "uat": (False, 0.0, 5), "staging": (False, 0.0, 5), "production": (False, 0.0, 5)}),
    ("ddmd-2-new-profile-page", "New profile page", True, ["profile"], 120,         # stale: temporary, 100% on in production for 60 days
     {"development": (True, 1.0, 100), "qa": (True, 1.0, 95), "uat": (True, 1.0, 80), "staging": (True, 1.0, 70), "production": (True, 1.0, 60)}),
    ("ddmd-11-audit-export", "Audit export", True, ["audit"], 15,                   # on in production, off in staging
     {"development": (True, 1.0, 10), "qa": (True, 1.0, 8), "uat": (True, 1.0, 6), "staging": (False, 0.0, 3), "production": (True, 1.0, 2)}),
    ("ddmd-13-accessibility-mode", "Accessibility mode", True, ["a11y"], 10,
     {"development": (True, 1.0, 9), "qa": (False, 0.0, 9), "uat": (False, 0.0, 9), "staging": (False, 0.0, 9), "production": (False, 0.0, 9)}),
    ("dark-mode", "Dark mode", False, ["ui"], 200,                                  # names no story
     {"development": (True, 1.0, 150), "qa": (True, 1.0, 150), "uat": (True, 1.0, 150), "staging": (True, 1.0, 150), "production": (True, 0.5, 90)}),
]


def demo_flags(now: datetime | None = None) -> list[dict]:
    """The demonstration flags in the tool's shape, dated relative to the start of today (UTC), so two pulls on one day answer the same."""
    now = now or datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    for key, name, temporary, tags, created, envs in DEMO_FLAGS:
        out.append({"key": key, "name": name, "description": f"Demonstration flag: {name}.", "tags": list(tags), "temporary": temporary,
                    "created_at": (now - timedelta(days=created)).isoformat(),
                    "environments": {e: {"on": on, "rollout": r, "changed_at": (now - timedelta(days=ago)).isoformat()} for e, (on, r, ago) in envs.items()}})
    return out


def _mock(a: dict) -> dict:
    flags = demo_flags()
    want = [e for e in a.get("environments") or []]
    if want:
        flags = [{**f, "environments": {k: v for k, v in f["environments"].items() if k in want}} for f in flags]
    return {"project_key": a.get("project_key") or "default", "flags": flags, "total": len(flags), "truncated": False, "environments": want, "mock": True}


add(Engineering("launchdarkly", lambda s: LaunchDarklyIntegration(s.launchdarkly_token, getattr(s, "launchdarkly_base_url", None) or "https://app.launchdarkly.com")
                if getattr(s, "launchdarkly_token", None) else None,
                lambda: LaunchDarklyIntegration("x").tools(), {"launchdarkly.flags": _mock}))
