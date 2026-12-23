"""FastAPI entrypoint: `uvicorn app.main:app --reload` from the backend directory."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app import correlation
from app.api import (added_models, auth, reference, confluence, documents, features, gap, gap_actions, imports, integrations, library, llm, members, metrics, organisations, outputs, projects, public_site, publication, roles, runs,
                     site, sources, ui, ui_sign_in, workflow, workspaces, writing)
from app import langfuse, shutdown
from app.auth import guard
from app.config import env_changed, settings
from app.delivery import api as delivery_api, orchestrator as delivery_orchestrator
from app.container import Container, build_container
from app.domain import public_site as domain_public_site
from app.pipeline import engine
from app.pipeline.ui_sign_in import SignIns
from app.scheduler import monitor_loop

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s [%(request_id)s]: %(message)s")
correlation.install_logging()


class PublicFiles(StaticFiles):
    """The folder appears when the public site is written for the first time. Until then every address is simply not found."""

    async def check_config(self) -> None:
        return

    async def get_response(self, path: str, scope):
        if path == "." and not (Path(self.directory) / "index.html").exists():
            return HTMLResponse(domain_public_site.front_page([]))
        return await super().get_response(path, scope)


def schedules(c) -> list:
    """The loops that run on a schedule: projects to check, Langfuse, delivery connectors. One process runs them: every web process
    (RUN_LOOPS, the default) or one `python -m app.worker`."""
    from app.delivery import connectors as delivery_connectors
    return [monitor_loop(c), langfuse.loop(c), delivery_connectors.loop(c)]


def create_app(container: Container | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        c = container or build_container(settings)
        app.state.container = c
        app.state.sign_ins = SignIns()
        shutdown.watch()
        with c.session_factory() as db:
            n = engine.recover_interrupted(db)
            n += delivery_orchestrator.recover_interrupted(db)
            db.commit()
        if n:
            logging.getLogger("docgen").warning("marked %d interrupted step(s) as failed", n)
        loops = [asyncio.create_task(x) for x in schedules(c)] if c.settings.run_loops else []
        yield
        for t in loops:
            t.cancel()
        await app.state.sign_ins.stop()
        await c.jobs.stop()
        c.workers.shutdown()

    s = container.settings if container else settings
    closed = {"docs_url": None, "redoc_url": None, "openapi_url": None} if s.auth_mode == "password" else {}
    app = FastAPI(title="Documentation Pipeline", version="1.0.0", lifespan=lifespan, dependencies=[Depends(guard)], **closed)
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"], expose_headers=["X-Request-ID"])
    app.add_middleware(correlation.Middleware)      # outermost: every response, errors included, carries its X-Request-ID
    for r in (workspaces.router, members.router, runs.router, workflow.router, imports.router, features.router,
              gap.router, gap_actions.router, ui.router, ui_sign_in.router, sources.router, outputs.router, documents.router, publication.router, llm.router,
              integrations.router, library.router, writing.router, projects.router, site.router, public_site.router, confluence.router, metrics.router, auth.router,
              organisations.router, organisations.platform, roles.organisation, roles.project, added_models.platform, added_models.organisation, reference.router):
        app.include_router(r)
    from app.requirements import api as requirements_api       # Requirement Intelligence: summary, backlog proposals, meetings
    app.include_router(requirements_api.router)
    app.include_router(requirements_api.runs)
    from app.docops import api as docops_api       # continuous documentation: change impact, proposals, checks, knowledge graph
    for r in (docops_api.router, docops_api.hooks):
        app.include_router(r)
    from app.delivery.intel import prod_observability as alert_hooks; app.include_router(alert_hooks.hooks)  # noqa: E702  monitoring tools push alerts (checks ALERT_WEBHOOK_SECRET)
    if s.delivery_intelligence:
        for r in (delivery_api.project, delivery_api.organisation, delivery_api.platform):
            app.include_router(r)
    if s.assistant:
        from app.assistant import api as assistant_api
        for r in (assistant_api.public, assistant_api.me, assistant_api.organisation, assistant_api.project, assistant_api.platform):
            app.include_router(r)

    @app.get("/api/health")
    def health():
        """Is the server up. Needs no account. Returns ok, and env_changed: true when the .env file changed since the server started."""
        return {"ok": True, "env_changed": env_changed()}

    @app.get("/api/health/ready")
    def ready(request: Request):
        """Can this process serve: database and schema (503 when not). Counts and yes/no only (app/core/monitor.py)."""
        from app.core import monitor
        ok, checks = monitor.readiness(request.app.state.container)
        return JSONResponse({"ready": ok, **checks}, status_code=200 if ok else 503)

    @app.get("/metrics", include_in_schema=False)
    def prometheus_metrics(request: Request):
        """Prometheus text format. Off without METRICS_TOKEN; then only with "Authorization: Bearer <METRICS_TOKEN>"."""
        import hmac

        from app.core import monitor
        token = request.app.state.container.settings.metrics_token
        given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not token:
            raise HTTPException(404, "Not found")
        if not hmac.compare_digest(given.encode(), token.encode()):
            raise HTTPException(401, "A bearer token is needed.")
        return PlainTextResponse(monitor.prometheus(request.app.state.container), media_type="text/plain; version=0.0.4")

    # Files that everybody may read: the public site as it was last written, and the program of the app itself
    app.mount("/public", PublicFiles(directory=domain_public_site.folder(s) / "current", html=True, check_dir=False), name="public")
    if s.frontend_dir:
        app.mount("/", StaticFiles(directory=s.frontend_dir, html=True), name="app")

    return app


app = create_app()
