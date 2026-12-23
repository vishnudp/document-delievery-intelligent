"""Signing in to a portal from the app: a person sees the portal's own sign-in page as a picture and uses it.

The person does the sign-in, also "I'm not a robot" and one-time codes. What is typed goes to the portal only. It is never logged or
stored; what is kept is the session that the portal gives, in a file on the server that only the server's user can read."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from app.domain.portals import Portal
from app.domain.swagger import check_address
from app.domain.ui_check import SIGN_IN, clean
from app.tools.playwright_mcp import Browser, BrowserError

log = logging.getLogger("docgen.playwright")
MOST, IDLE_S, TOTAL_S = 3, 120, 15 * 60
KEYS = {"Enter", "Tab", "Shift+Tab", "Backspace", "Delete", "Escape", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "Control+A"}

# The picture, and whether the page still asks for a sign-in. The newest tab counts, because some sign-ins open one.
_LOOK = r"""
  const page = context.pages().at(-1) ?? page0;
  await page.waitForLoadState('domcontentloaded', { timeout: 8000 }).catch(() => {});
  const seen = await page.evaluate(() => {
    const on = (e) => e.getClientRects().length > 0;
    const all = (s) => [...document.querySelectorAll(s)].filter(on);
    return { password: all('input[type=password]').length > 0,
      link: all('a, button, [role=button]').some((e) => /^(log ?-?in|sign ?-?in)$/i.test((e.innerText || '').trim())) };
  }).catch(() => ({ password: false, link: false }));
  const img = (await page.screenshot({ type: 'jpeg', quality: 70, timeout: 15000 })).toString('base64');
  return { url: page.url(), title: await page.title().catch(() => ''), ...seen, img };
"""
_ACT = {
    "look": "",
    "start": r"""const l = page.locator('a:visible, button:visible').filter({ hasText: /^\s*(log ?-?in|sign ?-?in)\s*$/i }).first();
      if (!(await page.locator('input[type=password]:visible').count()) && await l.count()) { await l.click({ timeout: 4000 }).catch(() => {}); await page.waitForTimeout(2500); }""",
    "click": "await page.mouse.click(a.x, a.y); await page.waitForTimeout(350);",
    "scroll": "await page.mouse.move(a.x, a.y); await page.mouse.wheel(0, a.y2); await page.waitForTimeout(200);",
    "text": "await page.keyboard.type(a.text);",
    "key": "await page.keyboard.press(a.text); await page.waitForTimeout(200);",
    "back": "await page.goBack({ timeout: 8000 }).catch(() => {});",
    "reload": "await page.reload({ timeout: 15000 }).catch(() => {});",
    # The password field, and the last text field before it. A page that asks for the name first gets only the name.
    "fill": r"""const at = await page.evaluate(() => {
        const list = [...document.querySelectorAll('input')], on = (e) => e.getClientRects().length > 0 && !e.disabled && !e.readOnly;
        const pw = list.findIndex((e) => e.type === 'password' && on(e));
        const names = list.map((e, i) => [e, i]).filter(([e, i]) => on(e) && ['text', 'email', 'tel', 'number'].includes(e.type) && (pw < 0 || i < pw)).map(([, i]) => i);
        return { pw, name: pw < 0 ? names[0] ?? -1 : names.at(-1) ?? -1 };
      });
      const put = async (i, v) => { const e = page.locator('input').nth(i); await e.fill(''); await e.pressSequentially(v, { delay: 8 }); };
      if (a.user && at.name >= 0) await put(at.name, a.user);
      if (a.password && at.pw >= 0) await put(at.pw, a.password);
      filled = { user: at.name >= 0, password: at.pw >= 0 };""",
}
_STATE = "async (page) => page.context().storageState({ indexedDB: true })"


def code(act: str, args: dict) -> str:
    return (f"async (page0) => {{ const context = page0.context(); const a = {json.dumps(args)}; let filled = null;\n"
            f"{{ const page = context.pages().at(-1) ?? page0; {_ACT[act]} }}\nconst out = await (async () => {{ {_LOOK} }})(); return {{ ...out, filled }}; }}")


def result(text: str) -> dict:
    m = re.search(r"### Result\n(.*?)(?=\n### |\Z)", text, re.S)
    try:
        return json.loads(m.group(1)) if m else {}
    except ValueError:
        return {}


def has_screen() -> bool:
    """Whether a window can be opened on the computer where the app runs."""
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


@dataclass
class Open:
    id: str
    ws_id: str
    portal: Portal
    role: str
    actor: str
    browser: Browser
    window: bool
    private: set[str]
    started: float = field(default_factory=time.monotonic)
    used: float = field(default_factory=time.monotonic)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    hosts: set[str] = field(default_factory=set)
    last: dict = field(default_factory=dict)
    watch: asyncio.Task | None = None


class SignIns:
    """The sign-ins that are open now. They live in memory and end by themselves."""

    def __init__(self) -> None:
        self.open: dict[str, Open] = {}

    async def start(self, settings, ws_id: str, portal: Portal, role: str, actor: str, window: bool) -> tuple[Open, dict]:
        if window and not has_screen():
            raise ValueError("The computer where the app runs has no screen for a window. Sign in here in the app.")
        for o in [o for o in self.open.values() if o.actor == actor]:      # one for each person
            await self.close(o.id)
        if len(self.open) >= MOST:
            raise ValueError("Other people are signing in to a portal right now. Try again in a few minutes.")
        private = {h.strip().lower() for h in settings.playwright_private_hosts.split(",") if h.strip()}
        await check_address(portal.url, private, "PLAYWRIGHT_PRIVATE_HOSTS", "")
        b = Browser(settings, window=window)
        await b.__aenter__()
        o = Open(secrets.token_urlsafe(18), ws_id, portal, role, actor, b, window, private)
        self.open[o.id] = o
        o.watch = asyncio.create_task(self._watch(o))
        try:
            r = await b.call("browser_navigate", url=portal.url)
            if r.failed:
                raise BrowserError("The portal did not open. Check its address.")
            await b.call("browser_wait_for", time=2)
            return o, await self.act(o, "start")
        except BaseException:
            await self.close(o.id)
            raise

    def get(self, sid: str, ws_id: str, actor: str) -> Open | None:
        o = self.open.get(sid)
        return o if o and o.ws_id == ws_id and o.actor == actor else None

    async def act(self, o: Open, act: str, **args) -> dict:
        async with o.lock:
            o.used = time.monotonic()
            r = await o.browser.call("browser_run_code_unsafe", code=code(act, args))
            if "modal state" in r.text.lower():
                await o.browser.call("browser_handle_dialog", accept=True)
                r = await o.browser.call("browser_run_code_unsafe", code=code("look", {}))
            v = result(r.text)
            if not v.get("img"):      # never the answer itself: it can repeat what was typed
                if o.window and o.last:
                    raise BrowserError("The window was closed before the sign-in was saved. Open it again, sign in, and press “Save the sign-in” here.")
                raise BrowserError("The page did not react. Try it again.")
            if o.window and v["url"] == "about:blank" and o.last:
                raise BrowserError("The window was closed before the sign-in was saved. Open it again, sign in, and press “Save the sign-in” here.")
            await self._host(o, v["url"])
            o.last = v
        return self.view(o)

    async def _host(self, o: Open, url: str) -> None:
        u = urlsplit(url)
        if u.scheme in ("http", "https") and u.hostname not in o.hosts:
            await check_address(f"{u.scheme}://{u.netloc.rpartition('@')[2]}", o.private, "PLAYWRIGHT_PRIVATE_HOSTS", "")
            o.hosts.add(u.hostname)

    def view(self, o: Open) -> dict:
        v, u = o.last, urlsplit(o.last["url"])
        asks = ("password" if v["password"] else "page" if SIGN_IN.search(v["url"]) else "link" if v["link"] else None)
        return {"id": o.id, "window": o.window, "host": u.netloc.rpartition("@")[2], "title": clean(v["title"]), "asks": asks, "filled": v.get("filled"),
                "image": v["img"], "seen": hashlib.sha1(v["img"].encode()).hexdigest()[:16]}

    async def save(self, o: Open, file: Path) -> None:
        async with o.lock:
            r = await o.browser.call("browser_run_code_unsafe", code=_STATE)
        state = result(r.text)
        if not isinstance(state.get("cookies"), list) or not (state["cookies"] or state.get("origins")):
            raise BrowserError("The portal has not given a session yet. Finish the sign-in first.")
        file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        new = file.with_suffix(f".{secrets.token_hex(4)}.new")
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(new, file)

    async def close(self, sid: str) -> None:
        o = self.open.pop(sid, None)
        if o is None:
            return
        if o.watch and o.watch is not asyncio.current_task():
            o.watch.cancel()
        await o.browser.__aexit__(None, None, None)

    async def _watch(self, o: Open) -> None:
        while (now := time.monotonic()) - o.started < TOTAL_S and now - o.used < IDLE_S:
            await asyncio.sleep(5)
        await self.close(o.id)

    async def stop(self) -> None:
        for sid in list(self.open):
            await self.close(sid)
