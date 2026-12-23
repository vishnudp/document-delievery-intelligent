"""The background job that opens the running portal for one feature (rules in app/domain/ui_check.py). It belongs to no step."""
from __future__ import annotations

import asyncio
import hashlib
import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import code as cd
from app.domain import gap, ui_check
from app.domain.issues import jira_keys
from app.domain.portals import FeatureConfig, Portal, Role, Step, chosen, config_of
from app.domain.project import ProjectSettings
from app.domain.storage import run_dir
from app.domain.swagger import check_address
from app.models import Feature, MasterFeature, PipelineRun, UiExploration, Workspace, utcnow
from app.tools.playwright_mcp import Browser, BrowserError, error_text, why_not

log = logging.getLogger("docgen.playwright")
TOTAL_S = 20 * 60
_one_at_a_time = asyncio.Semaphore(1)      # each browser needs several hundred MB


def job_key(run_id: str, fid: str) -> str:
    return f"{run_id}:ui:{fid}"


def row_of(db: Session, run_id: str, fid: str) -> UiExploration | None:
    return db.scalar(select(UiExploration).where(UiExploration.run_id == run_id, UiExploration.feature_id == fid))


def portals_of(ws: Workspace) -> list[Portal]:
    return ProjectSettings(**(ws.settings or {})).portals


def sign_in_file(settings, role: Role) -> Path | None:
    return Path(settings.playwright_sign_ins).resolve() / f"{role.sign_in}.json" if role.sign_in else None


def config_for(db: Session, f: Feature) -> FeatureConfig:
    m = db.get(MasterFeature, f.master_id) if f.master_id else None
    return config_of(m.playwright if m else None)


def blocked(settings, cfg: FeatureConfig, portals: list[Portal], purpose: str | None = None) -> str | None:
    """Why the portal cannot be opened for this feature, in words. None: it can."""
    if why := why_not(settings):
        return why
    if not portals:
        return "This project has no portal yet. Add its address in the project settings, under Portals."
    if not cfg.enabled:
        return "Playwright is off for this feature."
    if purpose and not getattr(cfg, purpose):
        return {"gapAnalysis": "Playwright is not used for the GAP analysis of this feature.", "userManual": "Playwright is not used for the User Manual of this feature."}[purpose]
    where = chosen(cfg, portals)
    if not where:
        return "The chosen portals or roles no longer exist. Choose them again."
    for p, roles in where:
        for r in roles:
            if (file := sign_in_file(settings, r)) and not file.exists():
                return f"Nobody has signed in yet as {r.name} on {p.name}. Sign in, or open the portal as a visitor."
    return None


async def explore(base, run_id: str, fid: str, then=None) -> bool:
    """Open the portals and keep what they show. `then`: called with a session when it worked. Returns whether it worked."""
    try:
        async with _one_at_a_time:
            await asyncio.wait_for(_explore(base, run_id, fid), TOTAL_S)
        if then:
            with base.session_factory() as db:
                then(db)
                db.commit()
    except asyncio.CancelledError:
        _finish(base, run_id, fid, "stopped")
        raise
    except asyncio.TimeoutError:
        _finish(base, run_id, fid, "failed", "The portal was too slow: not finished after 20 minutes. Choose fewer pages or roles.")
    except (BrowserError, ValueError) as e:
        _finish(base, run_id, fid, "failed", str(e))
    except Exception as e:
        log.exception("Opening the portal failed")
        _finish(base, run_id, fid, "failed", f"{type(e).__name__}: {e}"[:400])
    else:
        _finish(base, run_id, fid, "done")
        return True
    return False


def _finish(c, run_id: str, fid: str, status: str, error: str | None = None) -> None:
    with c.session_factory() as db:
        if row := row_of(db, run_id, fid):
            row.status, row.error, row.progress = status, error, {}
            db.commit()


async def _explore(base, run_id: str, fid: str) -> None:
    s = base.settings
    with base.session_factory() as db:
        f, ws = db.get(Feature, fid), db.get(Workspace, db.get(PipelineRun, run_id).workspace_id)
        cfg, portals = config_for(db, f), portals_of(ws)
        if why := blocked(s, cfg, portals):
            raise ValueError(why)
        terms = [t for t in cd.terms_for(f.name, *jira_keys(f)) if len(t) > 2]
    where = chosen(cfg, portals)
    private = {h.strip().lower() for h in s.playwright_private_hosts.split(",") if h.strip()}
    for p, _ in where:
        await check_address(p.url, private, "PLAYWRIGHT_PRIVATE_HOSTS", "")
    pages: list[dict] = []
    total = sum(len(roles) for _, roles in where) * cfg.max_pages + len(cfg.steps)

    def tick(now: str) -> None:
        with base.session_factory() as db:
            row = row_of(db, run_id, fid)
            if row is None:
                raise ValueError("The feature was replaced by a new run of step 3.")
            row.progress = {"opened": len(pages), "most": total, "now": now}
            db.commit()

    for i, (portal, roles) in enumerate(where):
        for k, role in enumerate(roles):
            tick(f"{portal.name}, {role.name}")
            async with Browser(s, sign_in_file(s, role)) as b:
                v = Visit(b, portal, role, cfg, terms, run_dir(run_id, "diagrams"), fid, private)
                async for page in v.pages(with_steps=i == 0 and k == 0):      # the steps of a person are done once, as the first role
                    pages.append(page)
                    tick(f"{portal.name}, {role.name}: {ui_check.title_of(page)}")
    if not ui_check.opened(pages):
        why = next((x for p in pages for x in p["problems"]), "nothing was shown")
        raise ValueError(f"No page could be read: {why}")
    with base.session_factory() as db:
        row = row_of(db, run_id, fid)
        row.pages, row.config, row.read_at = pages, cfg.model_dump(), utcnow()
        db.commit()


class Visit:
    """One portal, as one role."""

    def __init__(self, b: Browser, portal: Portal, role: Role, cfg: FeatureConfig, terms: list[str], folder: Path, fid: str, private: set[str]):
        self.private = private
        self.b, self.portal, self.role, self.cfg, self.terms, self.folder, self.fid = b, portal, role, cfg, terms, folder, fid

    async def pages(self, with_steps: bool):
        if with_steps and self.cfg.steps:
            async for p in self._steps():
                yield p
        starts = []
        for path in self.cfg.paths or [self.portal.url]:
            try:
                starts.append(ui_check.same_page(ui_check.address(self.portal, path)))
            except ValueError as e:      # a start page of another portal
                if len(self.cfg.paths) == 1:
                    raise ValueError(str(e)) from e
        queue, done = list(dict.fromkeys(starts)), set()
        below = starts if self.cfg.paths else []
        while queue and len(done) < self.cfg.max_pages:
            url = queue.pop(0)
            if url in done:
                continue
            done.add(url)
            if ui_check.origin(url) != ui_check.origin(self.portal.url):
                await check_address(ui_check.origin(url), self.private, "PLAYWRIGHT_PRIVATE_HOSTS", "")
            r = await self.b.call("browser_navigate", url=url)
            if r.failed:
                yield self._page(url, None, [f"The page did not open: {error_text(r.text)}"])
                continue
            page = await self._look(url)
            more = ui_check.follow(page, page["url"], self.portal, self.terms, below) if page["ok"] else []
            for ln in page["links"]:
                ln["about"] = bool(ln["url"]) and ui_check.same_page(ui_check.urljoin(page["url"], ln["url"])) in more
            queue += [u for u in more if u not in done and u not in queue]
            done.add(ui_check.same_page(page["url"]))
            yield self._small(page)

    def _page(self, url: str, step: Step | None, problems: list[str]) -> dict:
        u = ui_check.urlsplit(url)
        return {"url": url, "path": ui_check.clean(u.path + (f"#{u.fragment}" if u.fragment else "")) or "/", "portal": self.portal.name, "role": self.role.name, "title": "", "ok": False,
                "headings": [], "buttons": [], "fields": [], "links": [], "text": [], "svg": None, "problems": problems, "calls": [], "step": step.model_dump() if step else None}

    def _small(self, p: dict) -> dict:
        """What is kept in the database."""
        return {**{k: v for k, v in p.items() if k != "refs"}, "buttons": p["buttons"][:60], "fields": p["fields"][:60], "links": [{k: ln.get(k) for k in ("name", "url", "about")} for ln in p["links"][:80]],
                "text": p["text"][:120], "headings": p["headings"][:40], "calls": p["calls"][:100]}

    async def _look(self, url: str, step: Step | None = None) -> dict:
        """Read the page that is open now, after it stopped changing."""
        tree, size, still = "", -1, 0
        for _ in range(12):
            await self.b.call("browser_wait_for", time=1)
            r = await self.b.call("browser_snapshot")
            tree = ui_check.tree_of(r.text)
            still = still + 1 if len(tree) == size and size > 80 else 0
            if still == 2:      # a page that loads in parts stands still for a moment in between
                break
            size = len(tree)
        m = ui_check.meta(r.text)
        seen = ui_check.read(tree)
        page = {**self._page(m["url"] or url, step, []), **seen, "title": m["title"]}
        password = bool(step is None and any("password" in f["name"].lower() for f in seen["fields"]))
        if ui_check.sign_in_asked(page["url"], self.portal, seen, password):
            page["problems"].append(f"The portal asks {self.role.name} to sign in." + (" Press “Sign in” for this role, or choose start pages that visitors can see." if not self.role.sign_in else " The saved sign-in has probably ended; sign in again."))
            return {**page, "headings": [], "buttons": [], "fields": [], "links": [], "text": [], "refs": []}
        net = (await self.b.call("browser_network_requests", static=False)).text
        calls = ui_check.calls_of(net, ui_check.origin(page["url"]))
        main = next((c for c in calls if c["path"] == ui_check.urlsplit(page["url"]).path), None)
        if main and main["status"] and main["status"] >= 400:
            page["problems"].append(f"The page answered with error {main['status']}.")
        page["ok"] = not page["problems"] and bool(seen["headings"] or seen["buttons"] or seen["text"] or seen["links"])
        if not page["ok"] and not page["problems"]:
            page["problems"].append("The page stayed empty.")
        if self.cfg.uiValidation:
            bad = [c for c in calls if c["status"] and c["status"] >= 400 and c is not main]
            if bad:
                page["problems"].append(f"{len(bad)} request(s) of the page failed, for example {bad[0]['method']} {ui_check.clean(bad[0]['path'])} with {bad[0]['status']}.")
            if n := ui_check.console_errors((await self.b.call("browser_console_messages", level="error")).text):
                page["problems"].append(f"The browser reported {n} error(s) on this page.")
        if self.cfg.networkCapture:
            page["calls"] = ui_check.api_calls(calls)
        if self.cfg.screenshotCapture and page["ok"]:
            page["svg"] = await self._picture()
        return page

    async def _picture(self) -> str | None:
        shot = await self.b.call("browser_take_screenshot", type="jpeg")
        if shot.failed or not shot.images:
            return None
        data = shot.images[0]
        name = f"screen-{self.fid[:8]}-{hashlib.sha1(data).hexdigest()[:12]}"
        (self.folder / f"{name}.svg").write_text(ui_check.as_svg(data), encoding="utf-8")
        png = await self.b.call("browser_take_screenshot", type="png")      # Confluence shows SVG files unreliably
        if png.images:
            (self.folder / f"{name}.png").write_bytes(png.images[0])
        return f"{name}.svg"

    async def _steps(self):
        """The steps a person wrote, exactly. The first one that cannot be done ends them."""
        page: dict | None = None
        if self.cfg.steps[0].do != "open":
            r = await self.b.call("browser_navigate", url=ui_check.address(self.portal, (self.cfg.paths or [self.portal.url])[0]))
            if r.failed:
                yield self._page(self.portal.url, self.cfg.steps[0], [f"The page did not open: {error_text(r.text)}"])
                return
            page = await self._look(self.portal.url)
        for st in self.cfg.steps:
            at = page["url"] if page else self.portal.url
            if st.do == "open":
                r = await self.b.call("browser_navigate", url=ui_check.address(self.portal, st.on))
            else:
                hit = ui_check.find(page, st)
                if hit is None:
                    yield self._page(at, st, [f"“{ui_check.clean(st.on)}” is not on the page, so the steps end here."])
                    return
                what = {"element": hit["name"], "target": hit["ref"]}
                r = await (self.b.call("browser_click", **what) if st.do == "click" else self.b.call("browser_type", **what, text=st.value) if st.do == "type"
                           else self.b.call("browser_select_option", **what, values=[st.value]))
            if r.failed:
                yield self._page(at, st, [f"The step could not be done: {error_text(r.text)}"])
                return
            page = await self._look(at, st)
            yield self._small(page)
            if not page["headings"] and not page["refs"]:
                return


# ------------------------------------------------------------------ for the GAP analysis

async def for_gap(base, run_id: str, fid: str, reqs: list[dict], feature: dict, actor: str) -> dict:
    """Open the portal and look the requirements up on its screens. A failure is told in the result; the analysis goes on without it."""
    out = {"used": True, "at": utcnow().isoformat(), "screens": 0, "results": {}, "error": None}
    with base.session_factory() as db:
        row = row_of(db, run_id, fid)
        if row and row.status == "running":
            return {**out, "error": "The portal was being opened for this feature at that moment."}
        row = row or UiExploration(run_id=run_id, feature_id=fid, pages=[], config={})
        row.status, row.error, row.started_by, row.progress = "running", None, actor, {}
        db.add(row)
        db.commit()
    ok = await explore(base, run_id, fid)
    with base.session_factory() as db:
        row = row_of(db, run_id, fid)
        if not ok or row is None:
            return {**out, "error": (row.error if row else None) or "The portal could not be opened."}
        common = gap.stems(" ".join(str(feature.get(k) or "") for k in ("name", "label")))
        return {**out, "screens": len(ui_check.opened(row.pages)), "results": ui_check.on_screen(reqs, row.pages, common)}
