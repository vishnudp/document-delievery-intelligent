"""How real Jira, Confluence and GitHub behave and the mocks do not: limits, outages, refused tokens, and a docs repository that others change too.
A made-up server answers; nothing here touches the network."""
import argparse
import asyncio

import httpx
import pytest

from app import check_access
from app.tools import http as h
from app.tools.base import ToolResult
from app.tools.http import HttpClient, RateLimited, wait_of


@pytest.fixture
def waits(monkeypatch):
    out = []

    async def sleep(s):
        out.append(s)
    monkeypatch.setattr(h.asyncio, "sleep", sleep)
    return out


def client(*answers):
    """Gives these answers one after the other. An exception is raised."""
    asked = []

    def answer(request):
        asked.append(request)
        a = answers[min(len(asked), len(answers)) - 1]
        if isinstance(a, Exception):
            raise a
        return httpx.Response(a[0], headers=a[1] if len(a) > 1 else {}, text=a[2] if len(a) > 2 else "{}")
    return HttpClient("https://jira.example", transport=httpx.MockTransport(answer)), asked


def test_a_limit_is_waited_for_and_a_long_one_is_said(waits):
    c, asked = client((429, {"retry-after": "7"}), (200,))
    assert asyncio.run(c.get("/x")).status_code == 200 and len(asked) == 2 and 7 <= waits[0] < 8
    c, asked = client((429, {"retry-after": "900"}))
    with pytest.raises(RateLimited) as e:
        asyncio.run(c.get("/x"))
    assert len(asked) == 1 and "jira.example limits how often" in str(e.value) and not any(x in str(e.value) for x in ("401", "403", "404", "429"))
    c, asked = client((429,))
    with pytest.raises(RateLimited):
        asyncio.run(c.send("POST", "/x", {}))      # it was refused, so asking again cannot do it twice
    assert len(asked) == h.TRIES


def test_the_ways_to_say_how_long():
    r = lambda code, headers=None, text="": httpx.Response(code, headers=headers or {}, text=text)  # noqa: E731
    now = 1_700_000_000
    assert wait_of(r(403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(now + 30)}), now) == 30
    assert wait_of(r(403, text="You have exceeded a secondary rate limit."), now) == 60
    assert wait_of(r(429, {"retry-after": "Tue, 14 Nov 2023 22:13:40 GMT"}), now) == 20
    assert wait_of(r(429, {"x-ratelimit-reset": "2023-11-14T22:13:50Z"}), now) == 30
    assert wait_of(r(403, text="Resource not accessible by personal access token"), now) is None and wait_of(r(404), now) is None


def test_an_outage_is_asked_again_only_for_reading(waits):
    c, asked = client((503,), httpx.ConnectError("away"), (200,))
    assert asyncio.run(c.get("/x")).status_code == 200 and len(asked) == 3
    for failure, kind in (((503,), httpx.HTTPStatusError), (httpx.ReadTimeout("no answer"), httpx.ReadTimeout)):
        c, asked = client(failure)
        with pytest.raises(kind):
            asyncio.run(c.send("POST", "/x", {}))
        assert len(asked) == 1
    c, asked = client((401,))
    with pytest.raises(httpx.HTTPStatusError, match="401"):
        asyncio.run(c.get("/x"))
    assert len(asked) == 1
    c, asked = client((502,), (200, {"content-type": "application/pdf"}, "%PDF"))
    assert asyncio.run(c.get_bytes("/f")) == (b"%PDF", "application/pdf")


def test_the_check_of_the_real_systems_only_reads(monkeypatch, settings, capsys):
    methods, body = [], {
        "/myself": {"displayName": "Docs"}, "/user": {"login": "docs"}, "/rate_limit": {"resources": {"core": {"limit": 5000, "remaining": 4990}}},
        "/repos/org/docs": {"private": True, "permissions": {"push": False}}}

    def answer(request):
        methods.append(request.method)
        for path, data in body.items():
            if request.url.path.endswith(path):
                return httpx.Response(200, json=data)
        return httpx.Response(404, json={})
    real = httpx.AsyncClient
    monkeypatch.setattr(h.httpx, "AsyncClient", lambda **k: real(**{**k, "transport": httpx.MockTransport(answer)}))
    s = settings.model_copy(update={"jira_base_url": "https://x.example", "jira_email": "a", "jira_api_token": "very-secret-1", "github_token": "very-secret-2"})
    n = asyncio.run(check_access.check(s, argparse.Namespace(issue="ABC-1", page=None, space=None, repo="org/docs", tickets=None)))
    out = capsys.readouterr().out
    assert n == 1 and set(methods) == {"GET"} and "very-secret" not in out
    assert "ok    sign-in: connected as Docs" in out and "FAIL  an issue" in out and "FAIL  the account may push" in out and "skip  not set up" in out


# ------------------------------------------------------------------ a docs repository that others change too

def test_a_file_changed_by_somebody_else_is_not_overwritten():
    from app.domain.publication import moved_since

    class Tools:
        def __init__(self, r):
            self.r = r

        async def call(self, name, args):
            assert name == "git.compare" and args["base"] == "a" and args["head"] == "b"
            return self.r
    files = lambda *p: ToolResult(ok=True, data={"files": [{"path": x} for x in p]})  # noqa: E731
    ask = lambda r, now="b": asyncio.run(moved_since(Tools(r), "o/d", "a", now, ["features/x/srs.md"]))  # noqa: E731
    assert ask(None, now="a") == ([], None)
    assert ask(files("README.md")) == ([], None)
    assert ask(files("README.md", "features/x/srs.md")) == (["features/x/srs.md"], None)
    assert ask(ToolResult(ok=False, error="gone")) == ([], "gone")
    assert "300" in ask(files(*map(str, range(300))))[1]
