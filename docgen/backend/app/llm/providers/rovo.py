"""Atlassian Rovo through its command line tool (`acli rovodev`, or its successor `rovo`).

Rovo has no web address that takes a prompt and returns a text. Its command line tool can carry out one instruction without
a person: `acli rovodev run "<instruction>"`. It is started in an empty folder that holds the request as a file, and writes
its answer to a file there. The settings file made for each request lets it read that folder, Jira and Confluence, and
refuses everything else: no commands, no changes in Jira or Confluence. The answer is checked like that of every other model.

The tool is installed by the person who runs the server (README, "Writing with Rovo"). With ROVO_EMAIL and ROVO_API_TOKEN in
backend/.env this app signs the tool in before the first request, and again when the token changes; otherwise the person signs
in. The token goes to the tool through standard input, so it is in no command line, log or database.
"""
from __future__ import annotations

import asyncio
import os
import re
import shlex
import shutil
import signal
import tempfile
import time
from pathlib import Path

import httpx
import yaml

from app.llm.config import ModelConfig, _env
from app.llm.providers.base import LLMProvider, LLMRequest, LLMResponse, ProviderError

INSTRUCTION = ("Read the file request.md in this folder and do exactly what it asks. Write your complete answer, one JSON object and nothing "
               "else, to a new file named answer.json in this folder. Do not create or change any other file.")
READ = ["open_files", "expand_code_chunks", "expand_folder", "grep", "getJiraIssue", "getConfluencePage"]
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
SIGN_IN = re.compile(r"auth|log ?in|unauthori[sz]ed|401|403|credential|token", re.I)


def settings_for(model: ModelConfig, folder: Path) -> dict:
    return {"version": 1,
            "agent": {"modelId": model.model, "temperature": 0, "streaming": False},
            "sessions": {"persistenceDir": str(folder / "sessions")},
            "console": {"outputFormat": "raw", "showToolResults": False},
            "toolPermissions": {"default": "deny", "tools": {**{t: "allow" for t in READ}, "create_file": "allow"},
                                **{t: "allow" for t in READ}, "create_file": "allow",
                                "bash": {"default": "deny", "commands": []}, "allowedExternalPaths": []}}


REFUSED_S = 1800       # after "switched off", the own model does the work for this long without asking Rovo again


def reason(out: str) -> str:
    """What the tool says is wrong. Its last line is often only "failed to execute the command"."""
    lines = [ln.strip(" ─\t") for ln in out.splitlines()]
    if re.search(r"can.t access Rovo Dev|not enabled|ask your administrator to enable", out, re.I):
        return "Rovo Dev is switched off for this Atlassian organisation. An administrator of it has to switch it on"
    if "BILLING_CLOUD_ID" in out or "Billing site not set" in out:
        return "Rovo does not know which Atlassian site pays for the requests. Set ROVO_SITE_URL in backend/.env, for example https://your-site.atlassian.net"
    return next((ln for ln in reversed(lines) if ln and not re.search(r"failed to execute the command", ln)), "")[:300]


class RovoProvider(LLMProvider):
    _refused: tuple[float, str] | None = None      # when the organisation said no, and why
    _cloud: tuple[str, str] | None = None          # the address of the site, and its id
    _signed_in: tuple[str, str] | None = None      # the email and token the tool was signed in with by this process

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._lock = asyncio.Lock()

    @property
    def command(self) -> list[str]:
        """The tool is also found in ~/.local/bin, which is often not in the PATH of a server."""
        first, *rest = shlex.split(self.cfg.command) or [""]
        return [shutil.which(first) or shutil.which(first, path=str(Path.home() / ".local" / "bin")) or first, *rest] if first else []

    def setup(self) -> dict:
        """What is there and what is missing, for the settings page. Never the token itself."""
        installed = self._installed()
        return {"installed": installed, "refused": self.unavailable() if installed else None, "email_set": bool(_env("ROVO_EMAIL")), "token_set": bool(_env("ROVO_API_TOKEN"))}

    async def _sign_in(self) -> None:
        email, token = _env("ROVO_EMAIL"), _env("ROVO_API_TOKEN")
        if not token:
            return          # signed in by hand, or not at all: the tool says so itself
        if not email:
            raise ProviderError("rovo: ROVO_EMAIL is missing in backend/.env. It is the email of the Atlassian account that the token belongs to.")
        if self._signed_in == (email, token):
            return
        code, out = await self._run(["auth", "login", "--email", email, "--token"], None, 60, stdin=token + "\n")
        if code:
            last = next((ln for ln in reversed(out.splitlines()) if ln.strip()), f"exit code {code}").replace(token, "***")[:300]
            raise ProviderError(f"rovo: could not sign in with ROVO_EMAIL and ROVO_API_TOKEN: {last}")
        self._signed_in = (email, token)

    def _installed(self) -> bool:
        return bool(self.command and shutil.which(self.command[0]))

    def unavailable(self) -> str | None:
        if not self._installed():
            return "the Rovo command line tool is not installed"
        if self._refused and time.monotonic() - self._refused[0] < REFUSED_S:
            return self._refused[1]
        return None

    async def _site(self) -> dict[str, str]:
        """Without a person at the terminal, the tool has to be told which site's credits are used: ROVO_SITE_URL, or the Jira site."""
        if cloud := _env("BILLING_CLOUD_ID"):
            return {"BILLING_CLOUD_ID": cloud}
        url = (_env("ROVO_SITE_URL") or _env("JIRA_BASE_URL") or "").rstrip("/")
        if not re.match(r"https://[\w-]+\.atlassian\.net$", url):
            return {}
        if not self._cloud or self._cloud[0] != url:
            try:
                async with httpx.AsyncClient(timeout=15) as client:
                    self._cloud = (url, (await client.get(f"{url}/_edge/tenant_info")).raise_for_status().json()["cloudId"])
            except (httpx.HTTPError, ValueError, KeyError):
                return {}       # the tool then says what is missing
        return {"BILLING_CLOUD_ID": self._cloud[1]}

    async def _run(self, args: list[str], cwd: str | None, timeout: float, stdin: str | None = None, env: dict[str, str] | None = None) -> tuple[int, str]:
        try:
            proc = await asyncio.create_subprocess_exec(*self.command, *args, cwd=cwd, stdin=asyncio.subprocess.DEVNULL if stdin is None else asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                        stderr=asyncio.subprocess.STDOUT, start_new_session=True, env={**os.environ, **(env or {})})
        except OSError as e:
            raise ProviderError(f"rovo: could not start {self.command[0]}: {e}") from e
        try:
            out, _ = await asyncio.wait_for(proc.communicate(None if stdin is None else stdin.encode()), timeout)
        except BaseException as e:      # too slow, or the step was stopped: the tool and everything it started end too
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()
            if isinstance(e, asyncio.TimeoutError):
                raise ProviderError(f"rovo: no answer within {int(timeout // 60)} minutes") from e
            raise
        return proc.returncode or 0, _ANSI.sub("", out.decode(errors="replace")).strip()

    async def complete(self, model: ModelConfig, req: LLMRequest, on_tokens=None) -> LLMResponse:
        if why := self.unavailable():
            raise ProviderError(f"rovo: {why}")
        async with self._lock:
            await self._sign_in()
        t0 = time.perf_counter()
        text = "\n\n".join([req.system, *(m["content"] if m["role"] == "user" else f"YOUR PREVIOUS REPLY:\n{m['content']}" for m in req.messages)])
        with tempfile.TemporaryDirectory(prefix="docgen-rovo-") as d:
            folder = Path(d)
            work = folder / "work"
            work.mkdir()
            (work / "request.md").write_text(text, encoding="utf-8")
            (folder / "config.yml").write_text(yaml.safe_dump(settings_for(model, folder), sort_keys=False), encoding="utf-8")
            code, out = await self._run(["run", "--config-file", str(folder / "config.yml"), INSTRUCTION], str(work), self.cfg.timeout_s, env=await self._site())
            answer = work / "answer.json"
            got = answer.read_text(encoding="utf-8", errors="replace") if answer.is_file() else out if "{" in out else ""
        if not got.strip():
            last = reason(out) or f"exit code {code}"
            if "switched off" in last:
                self._refused = (time.monotonic(), last)
                raise ProviderError(f"rovo: {last}")
            if "ROVO_SITE_URL" in last:
                raise ProviderError(f"rovo: {last}")
            if SIGN_IN.search(out):
                self._signed_in = None      # sign in again before the next request
            hint = " Check ROVO_EMAIL and ROVO_API_TOKEN in backend/.env." if SIGN_IN.search(out) and _env("ROVO_API_TOKEN") else f" Sign in with `{self.cfg.command} auth login` as the user who runs the backend." if SIGN_IN.search(out) else ""
            raise ProviderError(f"rovo: {last}{hint}")
        self._refused = None
        return LLMResponse(text=got, model=model.model, provider="rovo", latency_ms=int((time.perf_counter() - t0) * 1000))

    async def health(self, model: ModelConfig) -> tuple[bool, str]:
        """Asks one tiny question. Being signed in is not enough: the organisation can have Rovo Dev switched off."""
        if not self._installed():
            return False, 'the Rovo command line tool is not installed. See README, "Writing with Rovo"'
        self._refused, self._signed_in = None, None      # test the token and the access as they are now
        ask = LLMRequest(system="This is a connection test. No source is needed.", messages=[{"role": "user", "content": 'Answer with {"ok": true}.'}],
                         json_schema={}, temperature=0, max_tokens=50)
        try:
            await self.complete(model, ask)
        except ProviderError as e:
            return False, str(e).removeprefix("rovo: ")
        return True, "Rovo answered a test question"
