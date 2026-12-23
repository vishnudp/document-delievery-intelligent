"""Checks the real Jira, Confluence and GitHub with the tokens of backend/.env, before a project depends on them.

    python -m app.check_access --issue ABC-123 --page 123456 --space KEY --repo owner/name --tickets PROJECT

It only reads: nothing is created or changed. Every argument is optional; the more are given, the more is checked. Tokens are never printed.
What cannot be known without writing is listed in docs/documentation-pipeline/enterprise-readiness.md.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timezone

from app.cache import build_cache
from app.config import Settings, settings
from app.security import redact
from app.tools.factory import build_tool_registry
from app.tools.github import GitHubIntegration


class Report:
    def __init__(self):
        self.bad = 0

    def line(self, ok: bool | None, what: str, detail: str = "") -> None:
        """`ok` None: not checked."""
        self.bad += ok is False
        print(f"  {'ok  ' if ok else 'skip' if ok is None else 'FAIL'}  {what}{': ' + str(redact(detail)) if detail else ''}")


async def github(out: Report, gh: GitHubIntegration, repo: str | None) -> None:
    r = await gh.http.get("/rate_limit")
    core = r.json().get("resources", {}).get("core", {})
    out.line(core.get("limit", 0) >= 5000, "requests for each hour", f"{core.get('remaining')} of {core.get('limit')} left")
    if end := r.headers.get("github-authentication-token-expiration"):
        out.line(True, "the token ends", end)
    if not repo:
        return out.line(None, "docs or code repository", "give --repo owner/name")
    d = (await gh.http.get(f"/repos/{repo}")).json()
    out.line(True, f"can read {repo}", "private" if d.get("private") else "public")
    may = d.get("permissions", {}).get("push")
    out.line(may if may is not None else None, "the account may push to it (needed for step 17 only)", "" if may else "a fine-grained token can still lack \"Contents\" and \"Pull requests: write\"")


async def check(s: Settings, a: argparse.Namespace) -> int:
    out, t = Report(), build_tool_registry(s.model_copy(update={"use_mock_integrations": False}), build_cache(None, 60, ""))
    print(f"Checked at {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC. Nothing is written.")

    async def read(what: str, tool: str, args: dict | None, flag: str):
        if args is None:
            return out.line(None, what, f"give {flag}")
        r = await t.call(tool, args, refresh=True)
        out.line(r.ok, what, r.error or "")
        return r.data if r.ok else None

    for name, integ in t.integrations().items():
        print(name)
        if integ.mock:
            out.line(None, "not set up in backend/.env")
            continue
        h = await t.health(name)
        out.line(h.ok, "sign-in", h.detail)
        if not h.ok:
            continue
        if name == "jira":
            await read("an issue with its documents", "jira.get_issue", {"key": a.issue} if a.issue else None, "--issue ABC-123")
            if d := await read("the project for tickets", "jira.ticket_types", {"project": a.tickets} if a.tickets else None, "--tickets PROJECT"):
                out.line(d["may_create"], f"the account may create issues in {d['key']} (needed for tickets from the GAP analysis only)", ", ".join(t["name"] for t in d["types"]))
        elif name == "confluence":
            await read("a page", "confluence.get_page", {"page_id": a.page} if a.page else None, "--page 123456")
            if found := await read("a space", "confluence.list_spaces", {"key": a.space} if a.space else None, "--space KEY"):
                rows = found.get("results") or []
                out.line(bool(rows), f"space {a.space} is there")
                if rows and (ops := await read("the rights in it", "confluence.space_operations", {"space_id": str(rows[0]["id"])}, "")):
                    may = any(o.get("operation") == "create" and o.get("targetType") == "page" for o in ops.get("operations") or [])
                    out.line(may, "the account may create pages (needed to write documents to Confluence only)")
        elif name == "github":
            try:
                await github(out, integ, a.repo)
            except Exception as e:
                out.line(False, "repository", f"{type(e).__name__}: {e}")
    print("All checks passed." if not out.bad else f"{out.bad} check(s) failed.")
    return 1 if out.bad else 0


def main() -> int:
    p = argparse.ArgumentParser(description="Checks the real Jira, Confluence and GitHub. It only reads.")
    for flag in ("issue", "page", "space", "repo", "tickets"):
        p.add_argument(f"--{flag}")
    return asyncio.run(check(settings, p.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
