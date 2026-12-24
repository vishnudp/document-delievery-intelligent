"""Step 9: Requirement consolidation.

Quick mode (default) finds requirements by rules, see domain/requirement_rules.py. It takes seconds per feature.

Thorough mode uses the model (map-reduce, grounded). Without a GPU it takes hours for a feature with many sources.
Map: snippets are sent in batches to `requirements.extract`. Each requirement must cite snippet ids and quote
its evidence word for word; the guard rejects invented citations and quotes that are not in the cited snippet,
and asks the model to correct itself.
Reduce: candidates go to `requirements.consolidate`, which may only group candidates and report conflicts.
It cannot write new wording: a merged requirement keeps the exact statement of one of its candidates.
Conflicting values are kept side by side for the product reviewer at Gate B.

All features are worked on at the same time. Quick mode spreads them over the processor's cores; thorough mode takes turns
at the model (pipeline/turns.py), so every feature moves forward. One feature failing does not stop the others; retrying redoes only
features without a result, unless the step is started with {"force": true}.
"""
from __future__ import annotations

import asyncio
import re
import time

from sqlalchemy import delete, select

from app.domain import requirement_rules
from app.domain.baselines import approved
from app.domain.features import in_scope, label
from app.imports.parser import canon_name
from app.llm.config import ModelConfig
from app.llm.router import RoutingError
from app.models import PipelineRun, Requirement, RequirementSet, SourceDocument
from app.pipeline.context import StageContext, StageFailed, StageOutcome, about
from app.pipeline.turns import Turns, together, turns_for
from app.prompts.runner import GuardFailure
from app.workers import WorkerPool

TYPE_CODE = {"business": "BR", "functional": "FR", "non_functional": "NFR", "constraint": "CON"}
CONSOLIDATE_BATCH = 60
NO_SOURCES = {"status": "no_sources", "requirements": [], "conflicts": [], "stats": {}, "models": [],
              "open_questions": ["No readable source text was found for this feature."]}
USES_REQUIREMENTS = {"C", "H"}   # documents with a requirement table


def chunk_snippets(snippets: list[dict], limit: int) -> list[list[dict]]:
    chunks, cur, size = [], [], 0
    for s in snippets:
        n = len(s["text"]) + len(s["title"]) + 40
        if cur and size + n > limit:
            chunks.append(cur)
            cur, size = [], 0
        cur.append(s)
        size += n
    if cur:
        chunks.append(cur)
    return chunks


def prefix_for(f) -> str:
    if f["jira_key"]:
        return f["jira_key"]
    return re.sub(r"[^A-Z0-9]+", "-", (f["name"] or "FEATURE").upper()).strip("-")[:20]


def number(f: dict, groups: list[list[dict]]) -> tuple[list[dict], dict[int, str]]:
    """Final requirements: wording of the first of each group; citations and evidence of every member.
    Also returns the requirement id of every candidate, by id()."""
    counters: dict[str, int] = {}
    reqs, rids = [], {}
    pre = prefix_for(f)
    for g in groups:
        rep = g[0]
        code = TYPE_CODE[rep["type"]]
        counters[code] = counters.get(code, 0) + 1
        rid = f"{pre}-{code}-{counters[code]:03d}"
        rids.update({id(m): rid for m in g})
        reqs.append({"req_id": rid, "type": rep["type"], "statement": rep["statement"],
                     "citations": list(dict.fromkeys(c2 for m in g for c2 in m["citations"])),
                     "evidence": [e for m in g for e in m["evidence"]],
                     "acceptance_criteria": [a for m in g for a in m["acceptance_criteria"]],
                     "confidence": min((m["confidence"] for m in g), key=["low", "medium", "high"].index),
                     "merged_from": len(g)})
    return reqs, rids


def add_meeting_requirements(f: dict, reqs: list[dict], conflicts: list[dict], meetings: list[dict]) -> int:
    """Thorough mode: the requirement lines of chosen meetings (found by rules, high confidence) that the model did not list already are
    added, numbered after the others, and checked against them for contradictions (same sentence, other value or the opposite), which then
    wait for a decision at Gate B like every conflict. Returns how many were added."""
    if not meetings:
        return 0
    rules = {item["citations"][0]: item for d in meetings for item in requirement_rules.from_meeting(d)}
    for r in reqs:      # the model listed a requirement line of a meeting: the rules give its wording (without speaker and MoSCoW word)
        item = rules.get(r["citations"][0]) if r["citations"] else None
        if item is not None:
            r["statement"], r["confidence"] = item["statement"], "high"
            r["acceptance_criteria"] = r["acceptance_criteria"] or item["acceptance_criteria"]
    have_names = {canon_name(r["statement"]) for r in reqs}
    cited = {c for r in reqs for c in r["citations"]}
    counters: dict[str, int] = {}
    for r in reqs:
        m = re.search(r"-([A-Z]+)-(\d+)$", r["req_id"])
        if m:
            counters[m.group(1)] = max(counters.get(m.group(1), 0), int(m.group(2)))
    pre, new = prefix_for(f), []
    for item in rules.values():
        if canon_name(item["statement"]) in have_names or item["citations"][0] in cited:
            continue
        code = TYPE_CODE[item["type"]]
        counters[code] = counters.get(code, 0) + 1
        r = {"req_id": f"{pre}-{code}-{counters[code]:03d}", "type": item["type"], "statement": item["statement"], "citations": item["citations"],
             "evidence": item["evidence"], "acceptance_criteria": item["acceptance_criteria"], "confidence": "high", "merged_from": 1}
        have_names.add(canon_name(item["statement"]))
        reqs.append(r)
        new.append(r)
    ids = {id(r) for r in new}
    for a, b in requirement_rules.conflicts(reqs):
        if id(a) in ids or id(b) in ids:
            conflicts.append({"statement": f"The sources disagree: “{a['statement']}” and “{b['statement']}”",
                              "citations": [a["citations"][0], b["citations"][0]], "requirements": sorted({a["req_id"], b["req_id"]}),
                              "confidence": "medium", "resolution": None, "note": ""})
    return len(new)


async def quick_feature(ctx: StageContext, f: dict, _: Turns | None) -> dict:
    c = ctx.container
    started = time.monotonic()
    ctx.item(f["id"], f["label"], "working", "reading sources")
    with c.session_factory() as db:
        docs = [{"code": d.code, "title": d.title, "kind": d.kind, "doc_type": d.doc_type, "sections": d.sections}
                for d in db.scalars(select(SourceDocument).where(
                    SourceDocument.feature_id == f["id"], SourceDocument.status.in_(("extracted", "needs_review")))
                    .order_by(SourceDocument.code)) if d.sections]
    if not docs:
        return NO_SOURCES
    found = await c.workers.run_cpu(requirement_rules.extract, docs, c.settings.requirement_limit)
    # one source can say a thing several times: the criteria and quotes of a requirement are listed once
    reqs, rids = number(f, found["groups"])
    for r, g in zip(reqs, found["groups"]):
        r["confidence"] = g[0]["confidence"]      # the same sentence in a weaker source does not weaken it
        r["evidence"] = list({(e["snippet"], e["quote"]): e for e in r["evidence"]}.values())
        r["acceptance_criteria"] = list({canon_name(a["statement"]): a for a in reversed(r["acceptance_criteria"])}.values())[::-1]
    conflicts = [{"statement": f"The sources disagree: “{a['statement']}” and “{b['statement']}”",
                  "citations": [a["citations"][0], b["citations"][0]], "requirements": sorted({rids[id(a)], rids[id(b)]}),
                  "confidence": "medium", "resolution": None, "note": ""} for a, b in found["conflicts"]]
    questions = [] if reqs else ["No sentence in the sources states a requirement in so many words. "
                                 "Run this step in thorough mode, or add a requirements document in step 6."]
    questions += [q for d in docs if d["doc_type"] == "meeting" for q in requirement_rules.meeting_questions(d)]
    stats = {"mode": "quick", "seconds": round(time.monotonic() - started, 1), "documents": len(docs), "read": found["read"],
             "skipped": found["skipped"], "left_out": found["left_out"], "snippets": sum(len(d["sections"]) for d in docs),
             "candidates": found["candidates"], "requirements": len(reqs), "conflicts": len(conflicts)}
    return {"status": "done", "requirements": reqs, "conflicts": conflicts, "open_questions": questions,
            "stats": stats, "models": []}


WHOLE_CHUNK = 60_000     # characters of sources in one request to a model that is asked as rarely as possible


async def consolidate_feature(ctx: StageContext, f: dict, turns_for_model) -> dict:
    c = ctx.container
    lbl = f["label"]
    with c.session_factory() as db:
        docs = list(db.scalars(select(SourceDocument).where(SourceDocument.feature_id == f["id"],
                                                           SourceDocument.status.in_(("extracted", "needs_review")))
                               .order_by(SourceDocument.code)))
        snippets = [{"id": sec["id"], "title": f"{d.title}{' / ' + sec['heading'] if sec['heading'] else ''}"
                     + (f" (page {sec['page']})" if sec.get("page") else "")
                     + (" [OCR, may contain errors]" if sec.get("ocr") or d.extractor == "tesseract-ocr" else ""),
                     "text": sec["text"]} for d in docs for sec in d.sections]
    if not snippets:
        return NO_SOURCES

    feature_input = {"feature": {"name": f["name"], "jira_key": f["jira_key"]}}
    candidates: list[dict] = []
    questions: list[str] = []
    models: set[str] = set()

    async def read_all(m: ModelConfig) -> tuple[list, int]:
        """Every source read by one model, in pieces that suit it. A model that is paid for each request gets large ones."""
        turns = await turns_for_model(m)
        chunks = chunk_snippets(snippets, min(m.source_chars or 0, WHOLE_CHUNK) if m.whole_document else c.settings.requirement_chunk_chars)
        started = 0

        async def read(i: int, ch: list[dict]):
            nonlocal started
            async with turns.take(f["id"]):
                started += 1
                ctx.item(f["id"], lbl, "working", f"{m.alias} is reading sources, batch {started} of {len(chunks)}")
                try:
                    with about(f["id"], section="Reading the sources"):
                        res = await c.runner.run("requirements.extract", feature_input, ch, ctx.policy,
                                                 model_override=m.alias, on_call=ctx.log_call,
                                                 on_tokens=ctx.token_meter(f"{lbl}, batch {i}/{len(chunks)}"))
                    if started < len(chunks) and turns.others_wait(f["id"]):
                        ctx.item(f["id"], lbl, "queued", f"batch {started} of {len(chunks)} is read; waiting for the model")
                    return res
                except GuardFailure as e:
                    ctx.progress(f"{lbl}: batch {i} was dropped because the model could not ground it "
                                 f"({e.report.errors[0] if e.report.errors else 'invalid reply'})", level="warning")

        if turns.full:
            ctx.item(f["id"], lbl, "queued", "waiting for the model")
        return await together(read(i, ch) for i, ch in enumerate(chunks, 1)), len(chunks)

    writers = c.router.resolve("requirements", ctx.policy, ctx.model_override).candidates
    for m in writers:
        try:
            replies, n_chunks = await read_all(m)
            break
        except RoutingError as e:
            if m is writers[-1]:
                raise
            ctx.progress(f"{lbl}: {m.alias} does not answer ({str(e).split(': ', 1)[-1]}). The next model reads the sources", level="warning")
    turns = await turns_for_model(m)
    rejected_chunks = sum(r is None for r in replies)
    for res in filter(None, replies):
        models.add(res.model_alias)
        candidates.extend(res.data["requirements"])
        questions.extend(res.data["open_questions"])

    # exact duplicates (same statement) are merged without asking the model
    uniq: dict[str, dict] = {}
    for cand in candidates:
        k = canon_name(cand["statement"])
        if k in uniq:
            u = uniq[k]
            u["citations"] = list(dict.fromkeys(u["citations"] + cand["citations"]))
            u["evidence"].append({"snippet": cand["citations"][0], "quote": cand["evidence_quote"]})
            u["acceptance_criteria"] += cand["acceptance_criteria"]
        else:
            uniq[k] = {**cand, "evidence": [{"snippet": cand["citations"][0], "quote": cand["evidence_quote"]}]}
    cands = list(uniq.values())
    for n, cand in enumerate(cands, 1):
        cand["cid"] = f"C{n}"

    groups: list[list[dict]] = []
    conflicts: list[dict] = []
    if len(cands) > 1:
        batches = [cands[i:i + CONSOLIDATE_BATCH] for i in range(0, len(cands), CONSOLIDATE_BATCH)]
        for bi, batch in enumerate(batches, 1):
            ctx.item(f["id"], lbl, "working", f"merging {len(batch)} candidates and checking for conflicts"
                     + (f" ({bi} of {len(batches)})" if len(batches) > 1 else ""))
            srcs = [{"id": x["cid"], "title": x["type"],
                     "text": f"{x['statement']} [from {', '.join(x['citations'])}]"} for x in batch]
            by_id = {x["cid"]: x for x in batch}
            try:
                async with turns.take(f["id"]):
                    with about(f["id"], section="Merging the requirements"):
                        res = await c.runner.run("requirements.consolidate", feature_input, srcs, ctx.policy,
                                                 model_override=ctx.model_override, on_call=ctx.log_call,
                                                 on_tokens=ctx.token_meter(f"{lbl}, merging"))
                models.add(res.model_alias)
                used: set[str] = set()
                for g in res.data["groups"]:
                    members = [m for m in dict.fromkeys(g["members"]) if m in by_id and m not in used]
                    if not members:
                        continue
                    rep = g["representative"] if g["representative"] in members else members[0]
                    used.update(members)
                    groups.append([by_id[rep]] + [by_id[m] for m in members if m != rep])
                groups.extend([[x] for x in batch if x["cid"] not in used])  # anything the model left out
                conflicts.extend({**cf, "resolution": None, "note": ""} for cf in res.data["conflicts"])
                questions.extend(res.data["open_questions"])
            except GuardFailure as e:
                ctx.progress(f"{lbl}: merging failed validation, so candidates are kept separate "
                             f"({e.report.errors[0] if e.report.errors else ''})", level="warning")
                groups.extend([[x] for x in batch])
    else:
        groups = [[x] for x in cands]

    reqs, rids = number(f, groups)
    cid_to_req = {m["cid"]: rids[id(m)] for g in groups for m in g}
    for cf in conflicts:
        cf["requirements"] = sorted({cid_to_req[x] for x in cf["citations"] if x in cid_to_req})
    conflicts = [cf for cf in conflicts if len(cf["requirements"]) >= 2]
    meetings = [{"code": d.code, "title": d.title, "kind": d.kind, "doc_type": d.doc_type, "sections": d.sections} for d in docs if d.doc_type == "meeting"]
    added = add_meeting_requirements(f, reqs, conflicts, meetings)
    questions += [q for d in meetings for q in requirement_rules.meeting_questions(d)]
    stats = {"mode": "thorough", "snippets": len(snippets), "batches": n_chunks, "dropped_batches": rejected_chunks,
             "candidates": len(candidates), "requirements": len(reqs), "conflicts": len(conflicts), "from_meetings": added}
    return {"status": "done", "requirements": reqs, "conflicts": conflicts,
            "open_questions": list(dict.fromkeys(questions)), "stats": stats, "models": sorted(models)}


def _not_needed(db, run_id: str) -> set[str]:
    """Documents created without Jira read the notes directly, so requirements are listed only if a document shows them."""
    run = db.get(PipelineRun, run_id)
    return {f.id for f in in_scope(db, run_id) if not set(f.documents or []) & USES_REQUIREMENTS} if run and run.quick else set()


async def run(ctx: StageContext) -> StageOutcome:
    c = ctx.container
    force = bool(ctx.inputs.get("force"))
    mode = ctx.inputs.get("mode") if ctx.inputs.get("mode") in ("quick", "thorough") else c.settings.requirement_mode
    find = quick_feature if mode == "quick" else consolidate_feature
    with c.session_factory() as db:
        b = approved(db, ctx.run_id, "source")
        if b is None:
            raise StageFailed("There is no approved source baseline.")
        done = {rs.feature_id for rs in db.scalars(select(RequirementSet).where(
            RequirementSet.run_id == ctx.run_id, RequirementSet.status == "done", RequirementSet.baseline_id == b.id))}
        fs = [{"id": f.id, "label": label(f), "name": f.name, "jira_key": f.jira_key}
              for f in in_scope(db, ctx.run_id)]
    todo = fs if force else [f for f in fs if f["id"] not in done]
    ctx.progress(f"Consolidating requirements for {len(todo)} feature(s)"
                 + (f"; {len(fs) - len(todo)} already done are kept" if len(todo) < len(fs) else ""), pct=3)
    for f in fs:
        ctx.item(f["id"], f["label"], "queued" if f in todo else "done", "" if f in todo else "kept from the last run")
    with c.session_factory() as db:
        unneeded = _not_needed(db, ctx.run_id)
    finished = 0
    by_model: dict[str, Turns] = {}
    lock = asyncio.Lock()

    async def turns(m: ModelConfig) -> Turns:
        """Shared by the features, so together they do not ask a model more than it can take."""
        async with lock:
            if m.alias not in by_model:
                by_model[m.alias] = await turns_for(ctx, "requirements", len(todo), m)
            return by_model[m.alias]

    pool = WorkerPool(1, max(1, len(todo)))

    async def one(f):
        nonlocal finished
        try:
            res = await find(ctx, f, turns) if f["id"] not in unneeded else {
                "status": "not_needed", "requirements": [], "conflicts": [], "stats": {}, "models": [],
                "open_questions": ["Not needed: none of the chosen documents lists requirements."]}
        except Exception as e:
            res = {"status": "failed", "error": f"{type(e).__name__}: {e}", "requirements": [], "conflicts": [],
                   "open_questions": [], "stats": {}, "models": []}
        with c.session_factory() as db:
            db.execute(delete(Requirement).where(Requirement.feature_id == f["id"]))
            db.execute(delete(RequirementSet).where(RequirementSet.feature_id == f["id"]))
            db.add(RequirementSet(run_id=ctx.run_id, feature_id=f["id"], status=res["status"], baseline_id=b.id,
                                  conflicts=res["conflicts"], open_questions=res["open_questions"],
                                  stats=res["stats"], models=res["models"], error=res.get("error")))
            for r in res["requirements"]:
                db.add(Requirement(run_id=ctx.run_id, feature_id=f["id"], req_id=r["req_id"], type=r["type"],
                                   statement=r["statement"], acceptance_criteria=r["acceptance_criteria"],
                                   citations=r["citations"], evidence=r["evidence"], confidence=r["confidence"]))
            db.flush()
            from app.requirements import clarify
            clarify.reapply(db, ctx.run_id, f["id"])     # requirements added by answers to open questions stay
            db.commit()
        finished += 1
        st = res["stats"]
        state = {"done": "done", "not_needed": "done", "no_sources": "warning"}.get(res["status"], "failed")
        detail = (f"{st.get('requirements', 0)} requirements from {st.get('candidates', 0)} candidates, "
                  f"{st.get('conflicts', 0)} conflict(s)" if res["status"] == "done" else
                  res.get("error") or res["open_questions"][0])
        ctx.item(f["id"], f["label"], state, detail, pct=5 + 92 * finished / max(len(todo), 1))
        return res["status"]

    results = await pool.map_isolated(todo, one)
    statuses = [r.value for r in results if r.ok]
    if todo and all(s == "failed" for s in statuses):
        raise StageFailed("Requirement consolidation failed for every feature. See the activity log, then retry.")
    with c.session_factory() as db:
        sets = list(db.scalars(select(RequirementSet).where(RequirementSet.run_id == ctx.run_id)))
        n_req = db.scalars(select(Requirement.id).where(Requirement.run_id == ctx.run_id)).all()
    failed = [s for s in sets if s.status == "failed"]
    warnings = []
    if failed:
        warnings.append(f"{len(failed)} feature(s) failed. Run this step again to retry only those.")
    if any(s.status == "no_sources" for s in sets):
        warnings.append("Some features had no readable sources, so they have no requirements.")
    n_conf = sum(len(s.conflicts) for s in sets)
    if n_conf:
        warnings.append(f"{n_conf} conflict(s) between sources need a decision at Gate B.")
    left = sum(s.stats.get("left_out", 0) for s in sets)
    if left:
        warnings.append(f"{left} weaker statement(s) are not listed, because a feature lists at most {c.settings.requirement_limit}. "
                        "Change the limit in the project settings, Documents.")
    dropped = sum(s.stats.get("dropped_batches", 0) for s in sets)
    if dropped:
        warnings.append(f"{dropped} batch(es) of source text were dropped because the model's answers could not "
                        "be grounded. Try a stronger model for this step.")
    return StageOutcome(output={"features": len(sets), "requirements": len(n_req), "conflicts": n_conf,
                                "failed": len(failed)}, warnings=warnings)
