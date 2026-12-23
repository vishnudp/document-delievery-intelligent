"""Change detection: a merged pull request (or any set of changed files) becomes an impact analysis and, when documents are affected,
a documentation update proposal.

Pull requests reach here in three ways: the GitHub webhook of the project (POST /api/hooks/github/{project}), the merged pull requests
Delivery Intelligence already pulls from GitHub (its github_code connector), and the scheduled check, which looks at both. Each pull
request is analysed once: the DocCheck of kind "impact" with target "<repo>#<number>" records that it was.
"""
from __future__ import annotations

import hashlib
import hmac
import logging

from sqlalchemy import select

from app.docops import core, impact, proposals
from app.docops.models import DocCheck

log = logging.getLogger("docgen.docops")


def check_view(c: DocCheck, full: bool = False) -> dict:
    out = {"id": c.id, "kind": c.kind, "target": c.target, "status": c.status, "summary": c.summary, "run_id": c.run_id,
           "created_at": c.created_at.isoformat() if c.created_at else None, "created_by": c.created_by, "proposal_id": c.proposal_id}
    if full:
        out["result"] = c.result
    return out


async def analyse_files(container, workspace_id: str, repo: str, files: list[dict], ref: str | None, title: str, source_ref: str,
                        propose: bool, actor: str, evidence: dict | None = None, item_keys: list[str] | None = None,
                        run_id: str | None = None, fallback: str | None = None) -> dict:
    """Impact of these changed files on the approved documents; records the check and, if asked and documents are affected, a proposal."""
    with container.session_factory() as db:
        run = core.base_run(db, workspace_id, run_id)
        if run is None:
            return {"check": None, "impact": None, "proposal": None,
                    "note": "No run of this project has analysed code yet (step 11), so there is nothing to compare with."}
        facts = core.load(db, run)
        res = await impact.for_change(container, db, facts, repo, files, ref, item_keys, fallback)
        status = "findings" if res["documents"] else "ok"
        chk = DocCheck(workspace_id=workspace_id, run_id=run.id, kind="impact", target=source_ref or repo, status=status,
                       summary=res["summary"], result={**res, "evidence": evidence or {}}, created_by=actor)
        db.add(chk)
        db.flush()
        p = None
        if propose and res["documents"]:
            p = proposals.propose(db, workspace_id, run.id, "pull_request" if "#" in source_ref else "manual", title,
                                  res["summary"], res["documents"], impact=res, evidence={**(evidence or {}), "check_id": chk.id},
                                  source_ref=source_ref, severity=res["severity"], key=source_ref or None, actor=actor)
            if p:
                db.flush()
                chk.proposal_id = p.id
        db.commit()
        return {"check": check_view(chk), "impact": res, "proposal": proposals.view(db, p) if p else None}


async def pull_request(container, workspace_id: str, repo: str, number: int, actor: str, propose: bool = True) -> dict:
    """Reads a pull request and analyses the files it changed, at its merge commit."""
    r = await container.tools.call("git.pull_files", {"repo": repo, "number": number})
    if not r.ok:
        return {"check": None, "impact": None, "proposal": None, "note": f"The pull request could not be read: {r.error}"}
    d = r.data
    title = f"{repo.split('/')[-1]}#{number}: {d.get('title') or 'pull request'}"
    keys = sorted(set(_keys(d.get("title", "")) + _keys(d.get("body", ""))))
    ev = {"url": d.get("url"), "author": d.get("author"), "merged_at": d.get("merged_at"), "state": d.get("state"),
          "merge_sha": d.get("merge_sha"), "base": d.get("base"), "files": d.get("files", []), "item_keys": keys}
    return await analyse_files(container, workspace_id, repo, d.get("files", []), d.get("merge_sha"), title,
                               f"{repo}#{number}", propose, actor, ev, keys, fallback=d.get("base"))


def _keys(text: str) -> list[str]:
    import re
    return re.findall(r"\b[A-Z][A-Z0-9]+-\d+\b", text or "")


def seen(db, workspace_id: str, target: str) -> bool:
    return db.scalar(select(DocCheck.id).where(DocCheck.workspace_id == workspace_id, DocCheck.kind == "impact",
                                               DocCheck.target == target).limit(1)) is not None


async def scan(container, workspace_id: str, actor: str = "system", limit: int = 20) -> dict:
    """Merged pull requests of the project's repositories that Delivery Intelligence knows of and that were not analysed yet."""
    with container.session_factory() as db:
        run = core.base_run(db, workspace_id)
        if run is None:
            return {"checked": [], "proposals": 0, "note": "No run of this project has analysed code yet (step 11)."}
        repos = core.load(db, run).repos
        todo = []
        try:
            from app.delivery.models import DiCodeChange
            rows = db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == workspace_id, DiCodeChange.kind == "pull_request",
                                                         DiCodeChange.status == "merged"))
            for c in rows:
                repo = next((r for r in repos if r == c.repo or r.split("/")[-1] == c.repo.split("/")[-1]), None)
                num = str(c.ref).lstrip("#")
                if repo and num.isdigit() and not seen(db, workspace_id, f"{repo}#{num}"):
                    todo.append((repo, int(num)))
        except Exception:   # Delivery Intelligence is optional
            log.debug("no delivery code changes", exc_info=True)
    checked, made = [], 0
    for repo, num in todo[:limit]:
        res = await pull_request(container, workspace_id, repo, num, actor)
        checked.append(f"{repo}#{num}")
        made += res.get("proposal") is not None
    note = (f"{len(checked)} merged pull request(s) analysed, {made} proposal(s) created." if checked
            else "No merged pull request waits for analysis. Pull requests arrive through the GitHub webhook or "
                 "Delivery Intelligence's GitHub connector.")
    return {"checked": checked, "proposals": made, "note": note}


def signature_ok(secret: str, body: bytes, header: str | None) -> bool:
    if not secret or not header or not header.startswith("sha256="):
        return False
    want = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header.split("=", 1)[1])
