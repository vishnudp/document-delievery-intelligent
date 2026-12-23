"""Step 14: Cross-document validation. Draws the diagrams that are not drawn yet (app/pipeline/render.py), then checks.

Deterministic checks across every latest document of every feature:
* every selected document exists; every citation resolves to approved evidence;
* requirement IDs in text exist in the approved baseline and were not rejected;
* API operations in text exist in the analysed code;
* the SRS lists every approved requirement;
* the API reference and the LLD list the same endpoints; diagrams rendered; unknown parts counted.
A document that was written from some repositories only may also name what the Swagger file says and the code of these does not.
Errors fail the step and name the documents to regenerate; warnings are carried to Gate D.
"""
from __future__ import annotations

import asyncio

from sqlalchemy import select

from app.domain import code as cd
from app.domain import code_choice, master, openapi
from app.domain.baselines import approved
from app.domain.catalog import GAP
from app.domain.code import normalize_path
from app.domain.validate_docs import API_REF, markdown_issues
from app.models import Analysis, DocumentVersion, Feature, GapCode, SourceDocument
from app.pipeline.context import StageContext, StageFailed, StageOutcome
from app.pipeline import render
from app.domain.issues import jira_keys
from app.pipeline.handlers.stage11_analysis import operations
from app.pipeline.handlers.stage13_generate import PASTED, chosen_for


def known_ids(db, run_id, fid, versions) -> set[str]:
    ids = set()
    for d in db.scalars(select(SourceDocument).where(SourceDocument.run_id == run_id, SourceDocument.feature_id == fid)):
        ids |= {s["id"] for s in d.sections}
    for g in db.scalars(select(GapCode).where(GapCode.run_id == run_id, GapCode.feature_id == fid)):
        ids |= {s["id"] for s in g.sections}
    a = db.scalar(select(Analysis).where(Analysis.run_id == run_id, Analysis.feature_id == fid))
    if a:
        ids |= {f"API:{e['method']} {e['path']}" for e in [*a.endpoints, *openapi.described(a)]} | {f"MODEL:{m['name']}" for m in a.data_models}
        ids |= {f"REPO:{r['repo'].split('/')[-1]}" for r in a.repos}
    for v in versions.values():
        ids |= {f"DOC:{v.code}/{s['key']}" for s in v.content.get("sections", [])}
    return ids


def told_by_swagger(db, run_id, f: Feature, a: Analysis, names: list[str]) -> list[dict]:
    """The operations that a document from these repositories takes from the Swagger file, because their code has none."""
    src = approved(db, run_id, "source")
    fs = next((x for x in src.snapshot["features"] if x["feature_id"] == f.id), None) if src else None
    if fs is None:
        return []
    return openapi.described(code_choice.cut(a, names, operations(db, fs, cd.terms_for(f.name, *jira_keys(f)), master.is_topic(db, f)), f.name or ""))


def check_feature(db, run_id, fid, req_feature) -> dict[str, list[dict]]:
    f = db.get(Feature, fid)
    versions = {v.code: v for v in db.scalars(select(DocumentVersion).where(
        DocumentVersion.run_id == run_id, DocumentVersion.feature_id == fid, DocumentVersion.is_latest.is_(True)))}
    a = db.scalar(select(Analysis).where(Analysis.run_id == run_id, Analysis.feature_id == fid))
    endpoints = {(e["method"], normalize_path(e["path"])) for e in (a.endpoints if a else [])}
    reqs = {r["req_id"] for r in req_feature.get("requirements", [])}
    rejected = set(req_feature.get("rejected", []))
    ids = known_ids(db, run_id, fid, versions) | {f"REQ:{r}" for r in reqs}
    out: dict[str, list[dict]] = {}
    for code in f.documents:
        v = versions.get(code)
        if v is None:
            out[code] = [{"severity": "error", "check": "missing", "message": "This document was not generated."}]
            continue
        told = told_by_swagger(db, run_id, f, a, chosen_for(v)) if a and chosen_for(v) else []
        issues = markdown_issues(v.markdown, reqs, rejected, endpoints | {(x["method"], normalize_path(x["path"])) for x in told}, bool(a and a.endpoints))
        own = ids | {f"API:{x['method']} {x['path']}" for x in told}
        for cid in v.citations:
            if cid in own:
                continue
            if cid.startswith("DOC:"):     # that document was deleted, or written again with other sections, after this one
                other = cid[4:].split("/")[0]
                issues.append({"severity": "warning", "check": "citations",
                               "message": f"Refers to a part of {versions[other].title if other in versions else 'a document'} that no longer exists. Write this document again to bring it up to date."})
            else:
                issues.append({"severity": "error", "check": "citations",
                               "message": f"Cites {cid}, which is not in the approved evidence."})
        if code == "C":
            missing = [r for r in reqs if f"REQ:{r}" not in v.citations]
            if missing:
                issues.append({"severity": "error", "check": "coverage",
                               "message": f"The SRS does not list {len(missing)} approved requirement(s): {', '.join(sorted(missing)[:5])}."})
        if code == "FR":        # Requirement Intelligence: the FRS is where every approved requirement is traced
            missing = [r for r in reqs if f"REQ:{r}" not in v.citations]
            if missing:
                issues.append({"severity": "warning", "check": "coverage",
                               "message": f"The FRS does not list {len(missing)} approved requirement(s): {', '.join(sorted(missing)[:5])}."})
        if code == GAP:
            covered = {g["requirement"] for g in v.content.get("gap", [])}
            missing = [r for r in reqs if f"REQ:{r}" not in covered]
            if missing:
                issues.append({"severity": "warning", "check": "coverage",
                               "message": f"GAP analysis does not cover {', '.join(sorted(missing)[:5])}."})
        for d in v.diagrams:
            if d.get("status") == "failed":
                issues.append({"severity": "warning", "check": "diagrams",
                               "message": f"Diagram '{d['title']}' failed to render: {d.get('error')}"})
        if code == GAP or v.inputs_fingerprint == PASTED:     # kept from before, or brought by a person, who reviews it in step 15
            issues = [{**i, "severity": "warning"} for i in issues]
        out[code] = issues
    if "D" in versions and "G" in versions:
        def ops(md):
            return {(m, normalize_path(p)) for m, p in API_REF.findall(md)}
        if ops(versions["D"].markdown) != ops(versions["G"].markdown):
            alike = chosen_for(versions["D"]) == chosen_for(versions["G"])
            out.setdefault("G", []).append({"severity": "error" if alike and not chosen_for(versions["D"]) else "warning", "check": "consistency",
                                            "message": "The LLD and the API documentation list different endpoints."
                                            + ("" if alike else " They were written from different repositories.")})
    with_issues = {k: v for k, v in out.items()}
    if any(code in versions and versions[code].origin == "human" for code in ("D", "G")):
        for i in with_issues.get("G", []):
            if i["check"] == "consistency":
                i["severity"] = "warning"
    for code, issues in with_issues.items():
        if code in versions:
            versions[code].issues = issues
    return out


async def run(ctx: StageContext) -> StageOutcome:
    c = ctx.container
    with c.session_factory() as db:
        req = approved(db, ctx.run_id, "requirement")
        src = approved(db, ctx.run_id, "source")
        feats = src.snapshot["features"]
        req_snap = req.snapshot
    diagrams, notes = await render.draw(ctx)
    ctx.progress(f"Checking the documents of {len(feats)} feature(s)", pct=40)
    results, errors, warnings_n = {}, [], 0
    for fs in feats:
        ctx.item(fs["feature_id"], fs["label"], "queued")
    for i, fs in enumerate(feats, 1):
        ctx.item(fs["feature_id"], fs["label"], "working", "checking documents")
        await asyncio.sleep(0)     # database work only, well under a second: let the server answer others in between
        rf = next((x for x in req_snap["features"] if x["feature_id"] == fs["feature_id"]), {})
        with c.session_factory() as db:
            issues = check_feature(db, ctx.run_id, fs["feature_id"], rf)
            db.commit()  # commit before reporting progress: SQLite allows one writer at a time
        n_err = sum(1 for v in issues.values() for x in v if x["severity"] == "error")
        n_warn = sum(1 for v in issues.values() for x in v if x["severity"] == "warning")
        warnings_n += n_warn
        results[fs["feature_id"]] = {"label": fs["label"], "documents": issues}
        for code, v in issues.items():
            if any(x["severity"] == "error" for x in v):
                errors.append({"feature_id": fs["feature_id"], "code": code, "label": fs["label"]})
        ctx.item(fs["feature_id"], fs["label"], "failed" if n_err else ("warning" if n_warn else "done"),
                 f"{n_err} error(s), {n_warn} warning(s)" if n_err or n_warn else "all checks passed",
                 pct=40 + 58 * i / len(feats))
    out = {"features": results, "errors": errors, "warning_count": warnings_n, "diagrams": diagrams}
    if errors:
        raise StageFailed(f"{len(errors)} document(s) have errors. Write them again (the button below sends only those "
                          "back to step 13), then run the later steps again.", out)
    return StageOutcome(output=out, warnings=notes + ([f"{warnings_n} warning(s) are carried to Gate D for the reviewers."]
                                                         if warnings_n else []))
