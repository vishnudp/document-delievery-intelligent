"""The figures of the "Usage and cost" page: tokens by project, feature, document and version, what used most of them and why, and what
the same work would have cost with other models. It only reads, and only the records that the steps leave behind anyway."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import catalog
from app.llm.prices import PriceList
from app.models import DocumentVersion, Feature, LLMCall, MasterFeature, PipelineRun, StageRun, Workspace, utcnow
from app.pipeline.stages import STAGE_BY_NO

CACHEABLE = 1024        # online services only keep a beginning of at least about this many tokens
ONLINE = {"openai_compatible", "anthropic", "rovo"}
RANKINGS = ("version", "document", "feature", "section", "step")
SHOWN = 15
# the parts of the platform that ask models (app/llm/spend.py); a call without one is the pipeline's, from before parts were recorded
PARTS = {"delivery": "Delivery Intelligence", "docs": "Documentation Pipeline", "assistant": "Assistant"}
PURPOSES = {
    "delivery.meeting_actions": "Meetings: actions read from the notes",
    "delivery.report_summary": "Reports: a summary written by the model",
    "delivery.ai": "Delivery: other work of the model",
    "assistant.phrase_answer": "Answers put in plain words",
    "assistant.read_question": "Reading what a question asks",
    "assistant.route_question": "Choosing the tool for a question",
}


@dataclass
class Call:
    """One request, with the names of what it belongs to."""
    row: LLMCall
    project: str | None
    project_name: str
    feature: str | None
    feature_name: str
    doc: str | None
    doc_name: str
    version: int | None
    state: str              # draft, approved, ... | writing | unfinished | ""
    step: str
    part: str = "docs"

    @property
    def tokens(self) -> int:
        return (self.row.input_tokens or 0) + (self.row.output_tokens or 0)


@dataclass
class Sum:
    requests: int = 0
    input: int = 0
    output: int = 0
    repeated: int = 0
    ms: int = 0
    rejected: int = 0
    again: int = 0              # tokens of the requests that asked for a corrected answer
    agains: int = 0
    estimated: int = 0
    unknown: int = 0            # requests without a count
    parts: Counter = field(default_factory=Counter)
    split: int = 0              # input tokens of the requests whose parts are known
    sections: set = field(default_factory=set)
    versions: set = field(default_factory=set)
    whole: int = 0
    models: Counter = field(default_factory=Counter)
    of: Counter = field(default_factory=Counter)        # requests by part of the platform

    @property
    def tokens(self) -> int:
        return self.input + self.output

    def add(self, c: Call) -> None:
        r = c.row
        self.requests += 1
        self.ms += r.latency_ms or 0
        self.rejected += not r.guard_ok
        self.models[r.model_alias] += 1
        self.of[c.part] += 1
        if r.input_tokens is None and r.output_tokens is None:
            self.unknown += 1
            return
        self.input += r.input_tokens or 0
        self.output += r.output_tokens or 0
        self.repeated += min(r.repeated_tokens or 0, r.input_tokens or 0)
        self.estimated += r.tokens_from == "estimate"
        if (r.attempt or 1) > 1:
            self.again += c.tokens
            self.agains += 1
        if r.parts:
            self.parts.update(r.parts)
            self.split += r.input_tokens or 0
        if r.prompt_id == "documents.whole":
            self.whole += 1
        elif r.section:
            self.sections.add((c.doc, r.section))
        if c.doc and r.stage_no == 13:
            self.versions.add((c.feature, c.doc, r.document_version_id or r.run_id))

    def out(self) -> dict:
        return {"requests": self.requests, "input": self.input, "output": self.output, "repeated": self.repeated, "tokens": self.tokens,
                "seconds": round(self.ms / 1000, 1), "rejected": self.rejected, "estimated": self.estimated, "unknown": self.unknown,
                "models": [m for m, _ in self.models.most_common()]}


# ------------------------------------------------------------------ reading

def read(db: Session, tenant: str | None, project: str | None = None, feature: str | None = None, doc: str | None = None, days: int | None = None, ids: set[str] | None = None,
         part: str | None = None) -> list[Call]:
    q = select(LLMCall).order_by(LLMCall.at)
    if ids is not None:
        q = q.where(LLMCall.id.in_(ids))
    if tenant:
        q = q.where(LLMCall.tenant_id == tenant)
    if days:
        q = q.where(LLMCall.at >= utcnow() - timedelta(days=days))
    if part == "docs":
        q = q.where((LLMCall.part == "docs") | LLMCall.part.is_(None))
    elif part:
        q = q.where(LLMCall.part == part)
    runs = dict(db.execute(select(PipelineRun.id, PipelineRun.workspace_id)).all())
    projects = dict(db.execute(select(Workspace.id, Workspace.name)).all())
    masters = dict(db.execute(select(MasterFeature.id, MasterFeature.name)).all())
    features = {i: (m, n or label) for i, m, n, label in db.execute(select(Feature.id, Feature.master_id, Feature.name, Feature.input_label))}
    versions = {i: (n, s) for i, n, s in db.execute(select(DocumentVersion.id, DocumentVersion.version, DocumentVersion.status))}
    writing = set(db.scalars(select(StageRun.run_id).where(StageRun.stage_no == 13, StageRun.status == "running")))
    cats: dict[str, catalog.Catalog] = {}
    out = []
    for r in db.scalars(q):
        ws = runs.get(r.run_id) or r.project_id
        own = r.part or "docs"
        master, name = features.get(r.feature_id, (None, None))
        master = r.master_id or master
        fid = master or r.feature_id
        if (project and ws != project) or (feature and fid != feature) or (doc and r.doc_key != doc):
            continue
        title, number, state = "", None, ""
        if r.doc_code:
            if r.run_id not in cats and ws:
                cats[r.run_id] = catalog.for_run(db, r.run_id)
            cat = cats.get(r.run_id)
            title = cat.title(r.doc_code) if cat and r.doc_code in cat.by_code else r.doc_key or r.doc_code
            if r.stage_no == 13:
                number, state = versions.get(r.document_version_id, (None, "deleted" if r.document_version_id else "writing" if r.run_id in writing else "unfinished"))
        step = STAGE_BY_NO.get(r.stage_no)
        if own != "docs":
            step = None
        out.append(Call(r, ws, projects.get(ws, "A deleted project" if ws else "No project"), fid,
                        masters.get(master) or name or ("A deleted feature" if fid else "Not for one feature"), r.doc_key, title, number, state,
                        PURPOSES.get(r.prompt_id, r.prompt_id) if own != "docs" else
                        "GAP analysis" if r.doc_code == catalog.GAP else f"Step {step.no}: {step.title}" if step else "Other", own))
    return out


# ------------------------------------------------------------------ why

def _n(n: int) -> str:
    return f"{n:,}"


def _times(n: int, one: str, many: str | None = None) -> str:
    return f"{_n(n)} {one if n == 1 else many or one + 's'}"


def why(s: Sum, usual: float) -> list[dict]:
    """The reasons for a large number of tokens, the one that accounts for most of them first. `usual`: input tokens of an average request."""
    out = []
    if s.repeated >= 0.3 * s.input > 0 and s.requests > 1:
        how = f"It is written in {_times(s.requests, 'request')}, one for each section, and each" if len(s.sections) > 1 and not s.whole else f"It took {_times(s.requests, 'request')}, and each"
        out.append((s.repeated, f"{how} sends the same instructions and evidence again. {_n(s.repeated)} of the {_n(s.input)} input tokens had just been sent before.",
                    "A model that writes the whole document in one request sends them once. An online model with a prompt cache charges far less for repeated text."))
    elif s.repeated >= 0.3 * s.input > 0:
        out.append((s.repeated, f"{_n(s.repeated)} of its {_n(s.input)} input tokens are the instructions and evidence that the request before had sent too.", ""))
    if s.split and (total := sum(s.parts.values())):
        part = {k: s.split * v // total for k, v in s.parts.items()}
        if part.get("sources", 0) >= 0.4 * s.split:
            out.append((part["sources"], f"{100 * part['sources'] // s.split}% of what is sent is evidence: the approved requirements, code and documents that the text has to be based on.",
                        "DOCUMENT_SOURCE_CHARS in backend/.env limits it. Less evidence can leave more gaps in the text."))
        mostly = s.of.most_common(1)[0][0] if s.of else "docs"
        if part.get("instructions", 0) >= 0.2 * s.split:
            out.append((part["instructions"], f"{100 * part['instructions'] // s.split}% of what is sent is the writing instructions: the rules for every document, the master prompt and the prompt of the feature.",
                        "Shorten the master prompt or the prompt of this feature.") if mostly == "docs" else
                       (part["instructions"], f"{100 * part['instructions'] // s.split}% of what is sent is the fixed instructions of each request.", ""))
        if mostly != "docs" and part.get("task", 0) >= 0.5 * s.split:
            out.append((part["task"], f"{100 * part['task'] // s.split}% of what is sent is " + (
                "the project's own text: meeting notes and reports, sent whole to the model." if mostly == "delivery" else
                "the question and the facts found for it, sent so the answer can be put in plain words."),
                "Shorter notes and reports, or switching the model off for this project (setting ai.enabled), use fewer." if mostly == "delivery" else
                "Answers from the records alone need no model: the plain-words step can be switched off in the Assistant's settings."))
    if s.again:
        out.append((s.again, f"{_times(s.agains, 'answer')} had to be asked for again because the check rejected the first one. That cost {_n(s.again)} tokens, as the whole conversation is sent again.",
                    "A stronger model is rejected less often."))
    if len(s.versions) > 1 and len({(f, d) for f, d, _ in s.versions}) < len(s.versions):
        docs = len({(f, d) for f, d, _ in s.versions})
        out.append((s.tokens * (len(s.versions) - docs) // len(s.versions), f"{'The document was' if docs == 1 else 'Documents were'} written more than once: {_n(len(s.versions))} versions of {_times(docs, 'document')}.",
                    "Regenerate single documents, and only after their evidence or prompt has changed."))
    if s.tokens and s.output >= 0.25 * s.tokens:
        out.append((s.output, f"Its answers are long: {_n(s.output)} tokens were written, {100 * s.output // s.tokens}% of the total.", "Written tokens are the expensive ones at every online provider."))
    counted = s.requests - s.unknown
    if counted and usual and s.input / counted >= 1.5 * usual:
        out.append((round(s.input - usual * counted), f"Its requests are large: {_n(s.input // counted)} input tokens each, against {_n(round(usual))} on average.", ""))
    if not out and s.tokens:
        out.append((s.tokens, f"{_times(s.requests, 'request')} with {_n(s.input // max(counted, 1))} input tokens each.", ""))
    return [{"tokens": t, "text": text, "less": less} for t, text, less in sorted(out, key=lambda x: -x[0])[:3]]


# ------------------------------------------------------------------ the parts of the page

def rank(calls: list[Call], by: str, total: Sum) -> dict:
    groups: dict[tuple, tuple[Sum, str, str]] = {}
    for c in calls:
        v = f"version {c.version}" if c.version else {"writing": "being written now", "deleted": "a deleted version"}.get(c.state, "not finished")
        if by in ("version", "document") and not c.doc or by == "feature" and not c.feature or by == "section" and not c.row.section:
            continue
        key, label, under = {
            "version": lambda: ((c.feature, c.doc, c.row.document_version_id or c.state), f"{c.doc_name}, {v}" if c.row.stage_no == 13 else c.doc_name, f"{c.feature_name}, {c.project_name}"),
            "document": lambda: ((c.doc,), c.doc_name, "In all projects shown"),
            "feature": lambda: ((c.feature,), c.feature_name, c.project_name),
            "section": lambda: ((c.doc, c.row.section), c.row.section, c.doc_name or c.step),
            "step": lambda: ((c.step,), c.step, "")}[by]()
        groups.setdefault(key, (Sum(), label, under))[0].add(c)
    counted = total.requests - total.unknown
    usual = total.input / counted if counted else 0
    order = sorted((g for g in groups.values() if g[0].tokens), key=lambda g: -g[0].tokens)
    return {"more": max(0, len(order) - SHOWN), "rows": [
        {**s.out(), "label": label, "under": under, "share": round(s.tokens / total.tokens, 4) if total.tokens else 0, "why": why(s, usual)} for s, label, under in order[:SHOWN]]}


def documents(calls: list[Call]) -> list[dict]:
    """One row for each version of each document, with its sections, newest first. Work for a feature that is for no document has its own row."""
    rows: dict[tuple, dict] = {}
    for c in calls:
        if not c.feature:
            continue
        key = (c.project, c.feature, c.doc or c.step, c.row.document_version_id or c.state)
        r = rows.setdefault(key, {"sum": Sum(), "sections": {}, "at": c.row.at, "project": c.project_name, "feature": c.feature_name, "document": c.doc_name or c.step,
                                  "is_document": bool(c.doc), "version": c.version, "state": c.state})
        r["sum"].add(c)
        r["at"] = c.row.at
        if c.row.section:
            r["sections"].setdefault(c.row.section, Sum()).add(c)
    return [{**r.pop("sum").out(), **r, "sections": [{"section": k, **s.out()} for k, s in r["sections"].items()]}
            for r in sorted(rows.values(), key=lambda r: r["at"], reverse=True)]


def costs(calls: list[Call], prices: PriceList, today: date) -> list[dict]:
    """What these tokens cost at the list prices of other models, in dollars. Each request is priced on its own, as a provider does."""
    counted = [c for c in calls if c.row.input_tokens is not None]
    finished = {c.row.document_version_id for c in counted if c.version}
    out = []
    for m in prices.models:
        plain = cached = written = docs = 0.0
        for c in counted:
            sent, wrote = c.row.input_tokens, c.row.output_tokens or 0
            p = m.on(today, sent)
            again = min(c.row.repeated_tokens or 0, sent)
            into, outof = p.cost(sent, wrote)
            plain += into
            written += outof
            cached += p.cost(sent, 0, again if again >= CACHEABLE else 0, writes=True)[0]
            if c.row.document_version_id in finished:
                docs += into + outof
        p = m.on(today)
        out.append({"id": m.id, "name": m.name, "provider": m.provider, "input_price": p.input, "output_price": p.output, "cached_price": p.cached,
                    "later": {"from": m.later.since, "input": m.later.input, "output": m.later.output} if m.later and today < m.later.since else None,
                    "input": plain, "input_cached": min(cached, plain), "output": written, "per_document": docs / len(finished) if finished else None})
    return out


def paid(calls: list[Call], prices: PriceList) -> dict:
    """What the online models that really answered cost. Local models cost nothing for each token."""
    total, unpriced = 0.0, 0
    online = [c.row for c in calls if c.row.provider in ONLINE]
    for r in online:
        m = prices.find(r.model_id)
        if m is None or r.input_tokens is None:
            unpriced += 1
            continue
        total += sum(m.on(r.at.date(), r.input_tokens).cost(r.input_tokens, r.output_tokens or 0, min(r.cached_tokens or 0, r.input_tokens)))
    return {"usd": total, "requests": len(online), "unpriced": unpriced}


def _at(values: list[float], q: float) -> float | None:
    return sorted(values)[min(len(values) - 1, int(q * len(values)))] if values else None


def by_part(calls: list[Call], prices: PriceList) -> list[dict]:
    """Each part of the platform on its own: how much it used, its share, what for, and why, the largest first."""
    whole = Sum()
    for c in calls:
        whole.add(c)
    out = []
    for key, title in PARTS.items():
        mine = [c for c in calls if c.part == key]
        total = Sum()
        for c in mine:
            total.add(c)
        counted = total.requests - total.unknown
        out.append({**total.out(), "part": key, "title": title, "share": round(total.tokens / whole.tokens, 4) if whole.tokens else 0,
                    "paid": paid(mine, prices), "why": why(total, total.input / counted if counted else 0),
                    "purposes": rank(mine, "step", total)["rows"][:5],
                    "projects": [{"label": r["label"], "tokens": r["tokens"], "share": r["share"]} for r in _projects(mine, total)[:5]]})
    return sorted(out, key=lambda p: -p["tokens"])


def _projects(calls: list[Call], total: Sum) -> list[dict]:
    groups: dict[str, Sum] = {}
    names: dict[str, str] = {}
    for c in calls:
        groups.setdefault(c.project or "", Sum()).add(c)
        names[c.project or ""] = c.project_name
    return [{"label": names[k], "tokens": s.tokens, "share": round(s.tokens / total.tokens, 4) if total.tokens else 0}
            for k, s in sorted(groups.items(), key=lambda kv: -kv[1].tokens) if s.tokens]


def page(db: Session, prices: PriceList, tenant: str, project: str | None, feature: str | None, doc: str | None, days: int | None, part: str | None = None) -> dict:
    part = part if part in PARTS else None
    calls = read(db, tenant, project, feature, doc, days, part=part)
    asked = [c for c in calls if not c.row.cache_hit]
    total = Sum()
    for c in asked:
        total.add(c)
    seconds = [c.row.latency_ms / 1000 for c in asked]
    everything = read(db, tenant, project, part=part) if feature or doc or days else calls
    # the split by part is over all parts, whatever part is chosen, so the parts can be compared
    every_part = [c for c in (read(db, tenant, project, feature, doc, days) if part else calls) if not c.row.cache_hit]       # the choices stay the same while they are used
    timed = [c for c in asked if c.row.output_tokens and c.row.latency_ms]
    return {
        "total": {**total.out(), "from_cache": len(calls) - len(asked), "median_seconds": _at(seconds, 0.5), "slow_seconds": _at(seconds, 0.95),
                  "tokens_per_second": sum(c.row.output_tokens for c in timed) * 1000 / t if (t := sum(c.row.latency_ms for c in timed)) else None, "paid": paid(asked, prices)},
        "features": sorted({(c.feature, c.feature_name) for c in everything if c.feature}, key=lambda x: x[1].lower()),
        "documents_types": sorted({(c.doc, c.doc_name) for c in everything if c.doc}, key=lambda x: x[1].lower()),
        "part": part,
        "parts": by_part(every_part, prices),
        "ranking": {by: rank(asked, by, total) for by in RANKINGS},
        "documents": documents(asked),
        "costs": costs(asked, prices, utcnow().date()),
        "prices": {"checked": prices.checked, "sources": prices.sources},
        "running": db.scalar(select(StageRun.run_id).join(PipelineRun, PipelineRun.id == StageRun.run_id).join(Workspace, Workspace.id == PipelineRun.workspace_id)
                             .where(StageRun.status == "running", Workspace.tenant_id == tenant).limit(1)) is not None,
    }
