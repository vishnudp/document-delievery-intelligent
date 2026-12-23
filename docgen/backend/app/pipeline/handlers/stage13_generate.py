"""Step 13: Generation engine.

Per feature, documents are produced in dependency order (docspecs.ORDER). Each document is a list of sections:
* deterministic sections are built directly from approved data (requirement tables, API reference, links,
  diagrams from observed calls);
* `llm` sections are written one at a time by `documents.section`, or all in one request by `documents.whole` when the model
  is set up that way (Rovo), from evidence selected for the document. Sections with a `diagram` are drawn from the nodes and
  connections the model names (app/domain/drawing.py). All of them pass the guard: real citations only, and every number or API path must be in a cited source;
GAP analysis is not written here: it is an optional check at the end (app/domain/gap.py), whose results the SDD shows. A GAP
document that a run still holds from before is kept as it is.

Speed. A long request costs a local model time twice: to read it, and again for every word it writes. So the sections of a
document are written in small groups. Each group has its own short set of evidence, chosen for these sections and sent first and
unchanged, so the model (Ollama keeps the last prompt) reads it once for the group, and the instructions before it once for the
document. With an online model the sections are written at the same time, each from evidence chosen for it alone. All features are worked
on at the same time and take turns at the model (pipeline/turns.py): with a local model a turn is a whole document,
because switching in between would throw that reading away; with an online model it is one section. Every validated answer is cached on disk, so an
interrupted run continues where it stopped.

A document is written again only if its inputs changed (baselines, dependencies, prompts), a reviewer requested
changes, or it is listed in inputs.only. Everything else is kept, so retries and targeted fixes are cheap.
A document that somebody asks for is compared with what it was last written from (`changes`). When nothing changed, its
written text is taken over and no model is asked. Otherwise only the sections whose request is new go to the model.

A document can be written from the code of some repositories only (app/domain/code_choice.py). It keeps this choice until somebody
makes another one.
"""
from __future__ import annotations

import hashlib
import json
from functools import partial

from sqlalchemy import func, select

from app.domain import catalog, code_choice, drawing, master, project
from app.domain import docbuild as db_
from app.domain import evidence as evm
from app.domain import code as cd
from app.domain.baselines import approved
from app.domain.docspecs import for_topic
from app.llm import usage
from app.llm.config import ModelConfig
from app.llm.router import DOCUMENT, RoutingError
from app.models import Analysis, DocumentVersion, Feature, MasterFeature, PipelineRun
from app.pipeline.context import StageContext, StageFailed, StageOutcome, about
from app.pipeline.handlers.stage11_analysis import operations
from app.pipeline.turns import Turns, together, turns_for
from app.prompts.runner import GuardFailure
from app.workers import WorkerPool

ROUTE = "long_document"
# Sections that get one try: what the first answer cannot prove is left out, and the section stays open for the reviewer if nothing is left.
# The timeline needs dates that few sources have, and small models repeat the same mistake when asked again.
ONE_TRY = {"evolution"}
GROUP = 6               # sections a local model writes from one set of evidence
PASTED = "pasted"       # the inputs of a document that a person brought: it is only written again when somebody asks for it
Written = tuple[list, list, str | None]      # blocks, open questions, model
KIND = {"paragraph": "para", "bullet": "bullet", "step": "step"}


def fp(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def latest(db, run_id: str, fid: str, code: str) -> DocumentVersion | None:
    return db.scalar(select(DocumentVersion).where(DocumentVersion.run_id == run_id, DocumentVersion.feature_id == fid,
                                                   DocumentVersion.code == code, DocumentVersion.is_latest.is_(True)))


def save_version(db, run_id: str, fid: str, code: str, title: str, content: dict, models: list[str],
                 inputs_fp: str, origin: str = "model", actor: str = "system", status: str = "draft") -> DocumentVersion:
    prev = latest(db, run_id, fid, code)
    n = (db.scalar(select(func.max(DocumentVersion.version)).where(
        DocumentVersion.run_id == run_id, DocumentVersion.feature_id == fid, DocumentVersion.code == code)) or 0) + 1
    doc_key, master_id = catalog.for_run(db, run_id).doc_key(code), db.get(Feature, fid).master_id
    if master_id:   # continue the numbering of earlier runs
        n = master.next_version(db, master_id, doc_key, n)
    if prev:
        prev.is_latest = False
        if prev.status not in ("published", "approved"):      # an approved version stays readable until the new one is approved
            prev.status = "superseded"
    diagrams = [{"key": b["key"], "title": b["title"], "mermaid": b["mermaid"], "status": "pending", "svg": None,
                 "error": None} for s in content.get("sections", []) for b in s.get("blocks", []) if b.get("type") == "diagram"]
    diagrams += [{"key": b["key"], "title": b["title"], "mermaid": "", "status": "rendered", "svg": b["svg"], "error": None}
                 for s in content.get("sections", []) for b in s.get("blocks", []) if b.get("type") == "picture"]
    v = DocumentVersion(run_id=run_id, feature_id=fid, master_id=master_id, doc_key=doc_key, code=code, version=n, is_latest=True, status=status,
                        origin=origin, title=title, content=content, markdown=db_.render(title, content),
                        diagrams=diagrams, citations=db_.citations_of(content), unknowns=db_.unknown_count(content),
                        open_questions=content.get("open_questions", []), models=models, inputs_fingerprint=inputs_fp,
                        created_by=actor)
    db.add(v)
    db.flush()
    return v


def written_last(db, run_id: str, fid: str, code: str) -> DocumentVersion | None:
    """The newest version that the app wrote, also when a person has changed the text since."""
    return db.scalar(select(DocumentVersion).where(DocumentVersion.run_id == run_id, DocumentVersion.feature_id == fid, DocumentVersion.code == code,
                                                   DocumentVersion.origin == "model").order_by(DocumentVersion.version.desc()).limit(1))


def chosen_for(v: DocumentVersion | None) -> list[str] | None:
    """The repositories that were chosen for this version. None: all of them."""
    return ((v.content or {}).get("inputs") or {}).get("repos") if v else None


WHY = {"sources": "The approved sources have changed.", "requirements": "The approved requirements have changed.",
       "analysis": "The code and API analysis has changed.", "rules": "The writing rules of the app were updated.",
       "master": "The master prompt has changed.", "sections": "The instructions for its sections have changed."}
FIRST = "It has not been written yet."


class Generator:
    def __init__(self, ctx: StageContext, src, req, arch, cat: catalog.Catalog, features: int):
        self.ctx, self.c, self.cat = ctx, ctx.container, cat
        self.standard = self.c.router.resolve(ROUTE, ctx.policy, ctx.model_override).candidates
        self.down: dict[str, str] = {}      # models that do not answer in this run, and why
        self.features = features
        self._turns: dict[str, Turns] = {}
        self.src, self.req, self.arch = src, req, arch
        self.quick = None   # set for documents created without Jira
        self.prompt = None  # the project's master prompt, when it was changed
        self.docs_path = self.c.settings.docs_features_path
        self.prompts = {p: self.c.prompts.get(p).version for p in ("documents.section", "documents.whole")}

    def instructions(self, feature: dict, code: str) -> str:
        key = self.cat.doc_key(code)
        text = project.instructions(self.prompt, key, self.c.prompts.get(project.PROMPT_ID).master, feature.get("prompts"))
        return project.fill(text, feature["name"] or feature["label"], self.cat.heading(code), self.keys(feature), platform=self.ctx.workspace["platform"],
                            issues=feature.get("jira_issues"))

    @staticmethod
    def keys(feature: dict) -> list[str]:
        return list(dict.fromkeys([*filter(None, [feature["jira_key"]]), *(i["key"] for i in feature.get("jira_issues") or [])]))

    def spec(self, feature: dict, code: str) -> list[dict]:
        """The sections of a document with the guidance that applies to this feature."""
        spec = for_topic(code, self.cat.specs[code]) if feature.get("topic") else self.cat.specs[code]
        key = self.cat.doc_key(code)
        return project.named(project.guided(spec, self.prompt, key, (feature.get("prompts") or {}).get(key)), feature["name"] or feature["label"])

    # ---- what a document is written from, to see whether anything changed since

    def _part(self, b, fid: str):
        return next(({k: v for k, v in x.items() if k != "documents"} for x in b.snapshot["features"] if x["feature_id"] == fid), None)

    def model_of(self, code: str) -> str | None:
        try:
            m = self.writers(code)[0]
        except RoutingError:
            return None
        return f"{m.alias}:{m.model}"

    def repos_for(self, f: dict, code: str, a: Analysis | None, old: DocumentVersion | None, asked: list[str] | None) -> list[str] | None:
        """The repositories to write from: those asked for, or else those of the last time. None: all of them."""
        if f["topic"] or not code_choice.uses_code(code, self.spec(f, code)):
            return None
        return code_choice.settle(a, asked if asked is not None else chosen_for(old))

    def parts(self, f: dict, code: str, deps: list[DocumentVersion | None], repos: list[str] | None = None) -> dict:
        """Kept with the version (content["inputs"])."""
        fid = f["feature_id"]
        return {"sources": fp(self._part(self.src, fid)), "requirements": fp(self._part(self.req, fid)), "analysis": fp(self._part(self.arch, fid)),
                "rules": fp(self.prompts), "master": fp(self.instructions(f, code)),
                "sections": fp([(s["key"], s["title"], s["guidance"], s.get("diagram"), s.get("table")) for s in self.spec(f, code) if s["llm"]]),
                "deps": {d: fp(v.content.get("sections")) if v else None for d, v in zip(self.cat.by_code[code]["requires"], deps)}, "model": self.model_of(code), "repos": repos}

    def fingerprint(self, f: dict, code: str, deps: list[DocumentVersion | None], feedback: str) -> str:
        return fp(self.src.fingerprint, self.req.fingerprint, self.arch.fingerprint, self.prompts, f["documents"] if code == "A" else None,
                  [d.id if d else None for d in deps], feedback, code,
                  [(s["key"], s["title"], s["guidance"], s.get("diagram")) for s in self.spec(f, code) if s["llm"]],
                  self.instructions(f, code))

    def changes(self, f: dict, code: str, deps: list[DocumentVersion | None], old: DocumentVersion | None, repos: list[str] | None = None) -> list[str]:
        """What changed since `old` was written, in words. Empty: nothing, so its text can be used again."""
        if old is None:
            return [FIRST]
        now, then = self.parts(f, code, deps), (old.content or {}).get("inputs")
        name = lambda m: (m or "no model").split(":", 1)[0]  # noqa: E731
        code_now = [] if chosen_for(old) == repos else [f"The code now comes from {', '.join(r.split('/')[-1] for r in repos)} only." if repos else
                                                         "The code now comes from every repository of the feature."]
        if then:
            out = code_now + [why for k, why in WHY.items() if then.get(k) != now[k]]
            out += [f"{self.cat.title(d)} has changed." for d, h in now["deps"].items() if then.get("deps", {}).get(d) != h]
            if then.get("model") != now["model"]:
                a, b = name(then.get("model")), name(now["model"])
                out.append(f"The model is now {b} instead of {a}." if a != b else f"{b} now uses another model.")
            return out
        # written before the parts were recorded: one fingerprint for everything, and dates that say what it was
        out = []
        if old.inputs_fingerprint != self.fingerprint(f, code, deps, ""):
            newer = lambda at: bool(at and at > old.created_at)  # noqa: E731
            out = [WHY[k] for k, at in (("sources", self.src.decided_at), ("requirements", self.req.decided_at), ("analysis", self.arch.decided_at),
                                        ("master", self.prompt.created_at if self.prompt else None)) if newer(at)]
            out += [f"{self.cat.title(d)} has changed." for d, v in zip(self.cat.by_code[code]["requires"], deps) if v and newer(v.created_at)]
            out = out or ["Its settings are not the same as when it was written."]
        out = code_now + out
        if old.models and name(now["model"]) not in old.models:
            out.append(f"The model is now {name(now['model'])} instead of {', '.join(old.models)}.")
        return out

    def writers(self, code: str) -> list[ModelConfig]:
        """The models for this document type, in the order they are tried."""
        return self.c.router.resolve(DOCUMENT + self.cat.doc_key(code), self.ctx.policy, self.ctx.model_override).candidates

    async def turns_of(self, m: ModelConfig) -> Turns:
        if m.alias not in self._turns:
            self._turns[m.alias] = await turns_for(self.ctx, ROUTE, self.features, m)
        return self._turns[m.alias]

    def sources(self, ev, secs, m: ModelConfig) -> list[dict]:
        """One set of evidence for these sections, the most relevant first (see the module docstring)."""
        pools = list(dict.fromkeys(p for s in secs for p in s["pools"]))
        usual = self.c.settings.document_source_chars
        budget = m.source_chars or (usual // 2 if m.locality == "local" and not m.whole_document else usual * 3 // 2)
        return evm.pick(ev, pools, " ".join(f"{s['title']} {s['guidance']}" for s in secs), budget)

    def groups(self, ev, secs, m: ModelConfig) -> list[list[dict]]:
        """The evidence for each section. Neighbours that a local model writes one after the other share theirs."""
        size = GROUP if m.locality == "local" else 1
        return [srcs for n in range(0, len(secs), size) for part in (secs[n:n + size],) for srcs in [self.sources(ev, part, m)] * len(part)]

    @staticmethod
    def covered(ev, sec) -> bool:
        """Is there any evidence the model could write this section from?"""
        return bool(ev.pool(*sec["pools"]) and (not sec["needs"] or ev.pool(*sec["needs"])))

    def label(self, feature, code) -> str:
        return f"{feature['label']} / {code} {self.cat.title(code)}"

    def inputs(self, feature, code, secs, feedback) -> dict:
        keys = self.keys(feature)
        return {"feature": {"name": feature["name"], "jira_key": feature["jira_key"], **({"jira_issues": keys} if len(keys) > 1 else {})},
                "document": {"code": code, "title": self.cat.heading(code)}, "audience": secs[0]["audience"],
                **({"reviewer_feedback": feedback} if feedback else {})}

    @staticmethod
    def blocks(code: str, sec: dict, data: dict) -> list[dict]:
        text = [{"type": KIND[p["kind"]], "text": p["statement"], "citations": p["citations"], "confidence": p["confidence"]}
                for p in data.get("paragraphs") or []]
        if columns := sec.get("table"):
            n, rows = len(columns), [r for r in data.get("rows") or [] if any(c.strip() for c in r["cells"])]
            if not rows:
                return text or [db_.para("UNKNOWN")]
            return [{"type": "table", "headers": columns, "rows": [[*(c.strip() or "Not documented" for c in r["cells"][:n]), *["Not documented"] * (n - len(r["cells"]))] for r in rows],
                     "row_citations": [r["citations"] for r in rows]}, *(t for t in text if t["text"] != "UNKNOWN")]
        if not (kind := sec.get("diagram")):
            return text or [db_.para("UNKNOWN")]
        drawn = drawing.mermaid(kind, data)
        if not drawn:       # too little evidence: no heading without a diagram, the question says what is missing
            return []
        return [{"type": "diagram", "key": f"{code}-{sec['key']}".lower().replace("_", "-"), "title": sec["title"], "mermaid": drawn,
                 "citations": drawing.edge_citations(data)}, *(t for t in text if t["text"] != "UNKNOWN")]

    def prompt_note(self, feature: dict, code: str, written: bool) -> str:
        if not written:
            return ""
        key = self.cat.doc_key(code)
        own = (feature.get("prompts") or {}).get(key) or (feature.get("prompts") or {}).get(project.MASTER)
        p = self.prompt
        shared = p and (p.text is not None or (p.documents or {}).get(key) or (p.sections or {}).get(key))
        return (f" Written with version {p.version} of the project's master prompt." if shared else "") + (" Written with the prompt of this feature." if own else "")

    async def llm_section(self, ev, feature, code, sec, srcs, feedback, item, n, total, refresh, model) -> Written:
        label = self.label(feature, code)
        kind = sec.get("diagram")
        inputs = {**self.inputs(feature, code, [sec], feedback), "section": {k: sec[k] for k in ("key", "title", "guidance")},
                  **({"diagram": {"kind": kind, "rules": drawing.KINDS[kind]}} if kind else {}), **({"table": {"columns": sec["table"]}} if sec.get("table") else {})}
        try:
            self.ctx.item(item, label, "working", f"section {n} of {total}: {sec['title']}", feature=group(feature))
            with about(feature["feature_id"], code, self.cat.doc_key(code), sec["title"]):
                res = await self.c.runner.run("documents.section", inputs, srcs, self.ctx.policy, model_override=model, on_call=self.ctx.log_call,
                                              on_tokens=self.ctx.token_meter(f"{label}, {sec['title']}"), refresh=refresh,
                                              master=self.instructions(feature, code), schema=drawing.diagram_schema() if kind else drawing.table_schema(len(sec["table"])) if sec.get("table") else None,
                                              tries=1 if sec["key"] in ONE_TRY else None)
        except GuardFailure as e:
            self.ctx.progress(f"{label}: '{sec['title']}' could not be grounded "
                              f"({e.report.errors[0] if e.report.errors else 'invalid reply'}); left as unknown", level="warning")
            return ([] if kind else [db_.para("UNKNOWN")]), [f"The model could not write '{sec['title']}' from the evidence. Write it "
                                                              "at Gate D or retry with another model."], None
        return self.blocks(code, sec, res.data), res.data["open_questions"], res.model_alias

    async def whole(self, ev, feature, code, secs, feedback, item, refresh, m: ModelConfig) -> dict[str, Written]:
        """Every section in one request, for a model that is asked as rarely as possible."""
        label = self.label(feature, code)
        self.ctx.item(item, label, "working", f"{m.alias} is writing the whole document", feature=group(feature))
        ask = [{**{k: s[k] for k in ("key", "title", "guidance", "audience")},
                **({"diagram": {"kind": s["diagram"], "rules": drawing.KINDS[s["diagram"]]}} if s.get("diagram") else {}),
                **({"table": {"columns": s["table"]}} if s.get("table") else {})} for s in secs]
        with about(feature["feature_id"], code, self.cat.doc_key(code)):
            res = await self.c.runner.run("documents.whole", {**self.inputs(feature, code, secs, feedback), "sections": ask},
                                          self.sources(ev, secs, m), self.ctx.policy, model_override=m.alias, on_call=self.ctx.log_call,
                                          on_tokens=self.ctx.token_meter(label), refresh=refresh, master=self.instructions(feature, code),
                                          schema=drawing.whole_schema([s["key"] for s in secs]))
        got = {x["key"]: x for x in res.data["sections"]}
        out = {s["key"]: (self.blocks(code, s, got.get(s["key"], {})), [], res.model_alias) for s in secs}
        out["*"] = ([], res.data["open_questions"], res.model_alias)
        return out

    async def turn(self, turns: Turns, feature, item, label, work):
        """Run `work` when it is this feature's turn at the model."""
        if turns.full:
            self.ctx.item(item, label, "queued", "waiting for the model" + (", which answers one request at a time" if turns.one_by_one else ""), feature=group(feature))
        async with turns.take(feature["feature_id"]):
            return await work()

    async def write(self, ev, feature, code, secs, feedback, item, refresh) -> dict[str, Written]:
        """The model-written sections of a document, by the first model that can."""
        label = self.label(feature, code)
        todo = [s for s in secs if self.covered(ev, s)]
        out: dict[str, Written] = {s["key"]: (([], []) if s.get("diagram") else (
            [db_.para("UNKNOWN")], [f"No approved evidence covers '{s['title']}' for {feature['label']}."])) + (None,) for s in secs if s not in todo}
        if not todo:
            return out
        writers = self.writers(code)
        for m in writers:
            if m.alias in self.down:
                continue
            turns = await self.turns_of(m)
            if m.whole_document:
                try:
                    return out | await self.turn(turns, feature, item, label, partial(self.whole, ev, feature, code, todo, feedback, item, refresh, m))
                except (GuardFailure, RoutingError) as e:
                    why = (e.report.errors[0] if e.report.errors else "its answer had the wrong form") if isinstance(e, GuardFailure) else str(e).split(": ", 1)[-1]
                    if self.ctx.model_override or m is writers[-1]:     # asked for by name: say so instead of using another one
                        raise RuntimeError(f"{m.alias} could not write this document: {why}") from e
                    if isinstance(e, RoutingError):
                        self.down[m.alias] = why
                    self.ctx.progress(f"{label}: {m.alias} could not write this document ({why}). The next model writes it", level="warning")
                    continue
            srcs = self.groups(ev, todo, m)
            model = self.ctx.model_override or (None if writers == self.standard and m is writers[0] else m.alias)

            def section(n, sec):
                return self.llm_section(ev, feature, code, sec, srcs[n - 1], feedback, item, n, len(todo), refresh, model)

            async def one_by_one():
                return [await section(n, sec) for n, sec in enumerate(todo, 1)]

            try:
                if m.locality == "local":
                    results = await self.turn(turns, feature, item, label, one_by_one)
                else:
                    results = await together(self.turn(turns, feature, item, label, partial(section, n, sec)) for n, sec in enumerate(todo, 1))
            except RoutingError as e:
                if self.ctx.model_override or m is writers[-1]:
                    raise
                self.down[m.alias] = str(e).split(": ", 1)[-1]
                self.ctx.progress(f"{label}: {m.alias} could not write this document ({self.down[m.alias]}). The next model writes it", level="warning")
                continue
            return out | dict(zip((s["key"] for s in todo), results))
        raise RuntimeError("No model could write this document: " + "; ".join(f"{k}: {v}" for k, v in self.down.items()))

    async def document(self, ev, feature, code, srcsnap, rf, gap_items, feedback,
                       refresh=False, same: DocumentVersion | None = None, repos: list[str] | None = None) -> tuple[dict, list[str]]:
        """`same`: a version written from the same inputs. Its written sections are used again, and no model is asked."""
        item = f"{feature['feature_id']}:{code}"
        a = ev.analysis
        topic = feature.get("topic", False)
        spec = self.spec(feature, code)
        llm_secs = [s for s in spec if s["llm"]]
        self.ctx.item(item, self.label(feature, code), "working", "" if llm_secs else "building from approved data", feature=group(feature))
        if same:
            had = {s["key"]: s["blocks"] for s in same.content.get("sections", []) if s.get("llm")}
            written = {**{s["key"]: (had.get(s["key"], []), [], None) for s in llm_secs}, "*": ([], same.content.get("open_questions", []), None)}
        else:
            written = await self.write(ev, feature, code, llm_secs, feedback, item, refresh)
        sections, questions, models = [], list(written.get("*", ([], []))[1]), set(same.models if same else [])
        det = {}
        if code == "D":
            det = db_.d_sections(a)
        elif code == "E":
            det = db_.e_sections(a, ev)
            if topic:
                det["parts"] = db_.parts_sections(a)
                if a is None or len(a.diagrams) < 2:
                    det["sequences"] = []   # nothing to show: the basis already says which calls were found
        for sec in spec:
            if sec["llm"]:
                blocks, qs, model = written[sec["key"]]
                questions += qs
                if model:
                    models.add(model)
            else:
                blocks = {
                    ("A", "facts"): lambda: db_.repo_table(a) if topic else db_.a_facts(feature),
                    ("A", "inventory"): lambda: db_.a_inventory(feature, srcsnap),
                    ("A", "apis"): lambda: db_.g_endpoints(a),
                    ("A", "trace"): lambda: db_.a_trace(ev, srcsnap, gap_items),
                    ("A", "documents"): lambda: db_.a_documents(feature, self.docs_path, self.cat),
                    ("B", "links"): lambda: db_.b_links(feature, srcsnap, ev, self.docs_path),
                    ("C", "requirements"): lambda: db_.c_requirements(ev),
                    ("C", "decisions"): lambda: db_.c_decisions(rf),
                    ("C", "questions"): lambda: db_.c_questions(rf),
                    ("BR", "requirements"): lambda: db_.c_requirements(ev, ("business", "constraint")),
                    ("PR", "requirements"): lambda: db_.c_requirements(ev, ("business", "functional")),
                    ("PR", "questions"): lambda: db_.c_questions(rf),
                    ("FR", "requirements"): lambda: db_.c_requirements(ev),
                    ("FR", "questions"): lambda: db_.c_questions(rf),
                    ("F", "diagram"): lambda: db_.e_sections(a)["context"],
                    ("G", "endpoint_table"): lambda: db_.g_endpoints(a),
                    ("G", "models"): lambda: db_.g_models(a),
                    ("H", "traceability"): lambda: db_.h_traceability(ev, gap_items, feature.get("gap_note", "")),
                }.get((code, sec["key"]), lambda: det.get(sec["key"], []))()
            if blocks:
                sections.append({"key": sec["key"], "title": sec["title"], "blocks": blocks, "llm": sec["llm"]})
        content = {"sections": sections, "open_questions": list(dict.fromkeys(questions)),
                   "provenance": db_.provenance(feature, self.src.fingerprint, self.req.version, a, self.quick)
                   + self.prompt_note(feature, code, bool(llm_secs))
                   + (f" Of the code, only {', '.join(repos)} was used, as chosen." if repos else ""),
                   "path": db_.site_path(feature, code, self.docs_path, self.cat)}
        before = (same.content.get("citation_labels") if same else None) or {}
        content["citation_labels"] = {cid: ev.items[cid].label if cid in ev.items else before.get(cid, cid)
                                      for cid in db_.citations_of(content)}
        return content, sorted(models)


def files_of(v: DocumentVersion) -> dict[str, str]:
    return {d["key"]: f"diagrams/{d['svg']}" for d in v.diagrams or [] if d.get("svg")}


def refresh_overview(db, run_id: str, fid: str, docs_path: str) -> None:
    """Keep the list of documents in the overview right when one was added or deleted. Only this list changes, so it needs no
    new version and no new approval. A text that a person edited is theirs."""
    v = latest(db, run_id, fid, "A")
    if v is None or v.origin == "human":
        return
    f, cat = db.get(Feature, fid), catalog.for_run(db, run_id)
    have = [c for c in cat.ordered(list(db.scalars(select(DocumentVersion.code).where(
        DocumentVersion.run_id == run_id, DocumentVersion.feature_id == fid, DocumentVersion.is_latest.is_(True)))))]
    blocks = db_.a_documents({"name": f.name, "jira_key": f.jira_key, "existing_docs": f.existing_docs, "action": f.action, "documents": have}, docs_path, cat)
    sections = [{**s, "blocks": blocks} if s["key"] == "documents" else s for s in v.content.get("sections", [])]
    if sections != v.content.get("sections"):
        v.content = {**v.content, "sections": sections}
        v.markdown = db_.render(v.title, v.content, files_of(v))


def group(f: dict) -> tuple[str, str]:
    return f["feature_id"], f["label"]


def prepare(db, ctx: StageContext) -> tuple[Generator, list[dict]]:
    """The generator with the approved baselines of this run, and its features."""
    src, req, arch = approved(db, ctx.run_id, "source"), approved(db, ctx.run_id, "requirement"), \
        approved(db, ctx.run_id, "architecture")
    if not (src and req and arch):
        raise StageFailed("Generation needs approved source, requirement and architecture baselines (Gates A, B, C).")
    feats = []
    for fs in src.snapshot["features"]:
        f = db.get(Feature, fs["feature_id"])
        feats.append({**fs, "name": f.name, "jira_key": f.jira_key, "jira_issues": f.jira_issues, "url": f.url, "jira_status": f.jira_status,
                      "fix_versions": f.fix_versions, "existing_docs": f.existing_docs, "action": f.action,
                      "documents": f.documents, "topic": master.is_topic(db, f),
                      "prompts": (db.get(MasterFeature, f.master_id).prompts if f.master_id else None) or {}})
    gen = Generator(ctx, src, req, arch, catalog.for_run(db, ctx.run_id), len(feats))
    gen.quick, gen.prompt = db.get(PipelineRun, ctx.run_id).quick, project.current_prompt(db, ctx.workspace["id"])
    return gen, feats


async def run(ctx: StageContext) -> StageOutcome:
    c = ctx.container
    only = {(x["feature_id"], x["code"]) for x in ctx.inputs.get("only", [])}
    asked = {(x["feature_id"], x["code"]): x.get("feedback") for x in ctx.inputs.get("only", [])}
    chosen = {(x["feature_id"], x["code"]): x.get("repositories") for x in ctx.inputs.get("only", [])}
    force = bool(ctx.inputs.get("force"))
    with c.session_factory() as db:
        gen, feats = prepare(db, ctx)
    src, req, cat = gen.src, gen.req, gen.cat
    plan = []
    with c.session_factory() as db:
        for f in feats:
            for code in cat.ordered(f["documents"]):
                v = latest(db, ctx.run_id, f["feature_id"], code)
                if v or not only or (f["feature_id"], code) in only:      # a document nobody asked for stays missing
                    plan.append((f["feature_id"], code, v.status if v else None))
    todo_count = sum(1 for fid, code, st in plan if force or not only or (fid, code) in only)
    ctx.progress(f"Planning {len(plan)} document(s) for {len(feats)} feature(s)"
                 + (f"; writing {todo_count} you asked for" if only else ""), pct=2)
    planned = {(fid, code) for fid, code, _ in plan}
    for f in feats:
        for code in cat.ordered(f["documents"]):
            if (f["feature_id"], code) in planned:
                ctx.item(f"{f['feature_id']}:{code}", gen.label(f, code), "queued", feature=group(f))
    stats = {"generated": 0, "kept": 0, "unknowns": 0, "failed": 0}
    done = [0]
    pool = WorkerPool(1, len(feats))     # every feature at once; gen.turns limits the requests to the model

    async def one_feature(f):
        fid = f["feature_id"]
        with c.session_factory() as db:
            ev = evm.build(db, ctx.run_id, f, req.snapshot, src.snapshot)
            rf = next((x for x in req.snapshot["features"] if x["feature_id"] == fid), {})
            apis = operations(db, f, cd.terms_for(f["name"], *gen.keys(f)), f["topic"])
        gap_items: list[dict] = []
        with c.session_factory() as db:      # an SDD written again keeps its Implementation column
            from app.pipeline import gap_check, gap_sdd
            row = gap_check.row_of(db, ctx.run_id, fid)
            checked = gap_check.State(db, ctx.run_id, f, src, req) if gap_check.started(row) else None
            if checked and checked.items:
                items, f["gap_note"], code_items = gap_sdd.for_stage13(checked)
                gap_items += items
                ev.items.update({i.id: i for i in code_items if i.id not in ev.items})
        for code in cat.ordered(f["documents"]):
            if (fid, code) not in planned:
                continue
            item, label = f"{fid}:{code}", gen.label(f, code)
            with c.session_factory() as db:
                prev = latest(db, ctx.run_id, fid, code)
                deps = [latest(db, ctx.run_id, fid, d) for d in cat.by_code[code]["requires"]]
                feedback = prev.review_comment if prev and prev.status == "changes_requested" else ""
                feedback = asked.get((fid, code)) or feedback
                inputs_fp = gen.fingerprint(f, code, deps, feedback)
                if code == catalog.GAP and prev is None:
                    done[0] += 1
                    continue
                mine = bool(prev) and prev.origin == "human"        # a person's own text is only replaced when somebody asks for it
                keep = prev and not force and (mine or prev.inputs_fingerprint in (inputs_fp, PASTED)) and prev.status != "changes_requested" \
                    and (not only or (fid, code) not in only)
                if code == catalog.GAP or (only and (fid, code) not in only and prev):
                    keep = True
                if keep:
                    evm.add_doc_sections(ev, code, prev)
                    if code == "J" and "gap_note" not in f:
                        gap_items[:] = prev.content.get("gap", [])
                    stats["kept"] += 1
                    done[0] += 1
                    ctx.item(item, label, "done", f"kept version {prev.version} (" + ("edited by a person; regenerate this document to write it again)" if mine else "inputs unchanged)"), feature=group(f),
                             pct=3 + 95 * done[0] / max(len(plan), 1))
                    continue
                old = written_last(db, ctx.run_id, fid, code)
                repos = gen.repos_for(f, code, ev.analysis, old, chosen.get((fid, code)))
                parts = gen.parts(f, code, deps, repos)
                same = old if old and not force and not feedback and not gen.changes(f, code, deps, old, repos) else None
            try:
                content, models = await gen.document(code_choice.narrow(ev, repos, apis), f, code, f, rf, gap_items, feedback, refresh=force, same=same, repos=repos)
                if models and (parts["model"] or "").split(":", 1)[0] not in models:      # another model stepped in: when the chosen one is back, it can write
                    parts["model"] = models[0]
                content["inputs"] = parts
            except Exception as e:  # one document failing must not stop the others
                stats["failed"] += 1
                done[0] += 1
                ctx.item(item, label, "failed", f"{type(e).__name__}: {e}", feature=group(f), pct=3 + 95 * done[0] / max(len(plan), 1))
                continue
            title = cat.document_title(f["name"] or f["label"], code)
            with c.session_factory() as db:
                v = save_version(db, ctx.run_id, fid, code, title, content, models, inputs_fp)
                usage.belongs_to(db, v)
                db.commit()
                evm.add_doc_sections(ev, code, v)
                unknown = v.unknowns
            stats["generated"] += 1
            stats["unknowns"] += unknown
            done[0] += 1
            n_sec = len(content["sections"])
            ctx.item(item, label, "warning" if unknown else "done",
                     f"version {v.version}: {n_sec} section(s), {len(v.citations)} citation(s)"
                     + (f", {unknown} gap(s) marked unknown" if unknown else "")
                     + (". Nothing had changed, so the saved text was used and no model was asked" if same and any(s["llm"] for s in content["sections"]) else ""), feature=group(f), pct=3 + 95 * done[0] / max(len(plan), 1))

        from app.pipeline import gap_check, gap_sdd
        with c.session_factory() as db:
            if gap_check.started(gap_check.row_of(db, ctx.run_id, fid)):     # results that came in while this step was writing
                gap_sdd.update_sdd(db, ctx.run_id, fid)
            refresh_overview(db, ctx.run_id, fid, gen.docs_path)
            db.commit()

    results = await pool.map_isolated(feats, one_feature)
    for r in results:
        if not r.ok:
            stats["failed"] += 1
            ctx.progress(f"{r.item['label']}: generation failed ({r.error})", level="error")
    if stats["generated"] + stats["kept"] == 0:
        raise StageFailed("No document could be generated. See the activity log.", {"stats": stats})
    warnings = [f"{name} did not answer ({why}), so another model wrote these documents." for name, why in gen.down.items()]
    if stats["unknowns"]:
        warnings.append(f"{stats['unknowns']} section part(s) are marked 'Not stated in the approved sources'. Review them "
                        "at Gate D: add evidence and regenerate, or write them by hand.")
    if stats["failed"]:
        warnings.append(f"{stats['failed']} document(s) failed. Run this step again to retry only those.")
    return StageOutcome(output={**stats, "documents": len(plan), "todo": todo_count}, warnings=warnings)
