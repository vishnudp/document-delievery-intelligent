"""What the assistant may use of the documentation pipeline. Read only; generating documents stays in the pipeline's own steps."""
from __future__ import annotations

import re
from collections import Counter

from sqlalchemy import func, select

from app.api import site
from app.assistant.capabilities import Ask, Capability, Result, register
from app.models import DocumentVersion, MasterFeature, PipelineRun, StageRun, Workspace
from app.pipeline.stages import STAGES

TITLE = {s.no: s.title for s in STAGES}
KIND = {s.no: s.kind for s in STAGES}


def _latest_run(a: Ask, ws_id: str) -> PipelineRun | None:
    return a.db.scalar(select(PipelineRun).where(PipelineRun.workspace_id == ws_id).order_by(PipelineRun.created_at.desc()).limit(1))


def _projects(a: Ask) -> Result:
    rows = []
    for ws in a.db.scalars(select(Workspace).where(Workspace.id.in_(a.visible), Workspace.archived.is_(False)).order_by(Workspace.name)):
        run = _latest_run(a, ws.id)
        done = a.db.scalar(select(func.count()).select_from(StageRun).where(StageRun.run_id == run.id, StageRun.status == "completed")) if run else 0
        rows.append({"project": ws.name, "platform": ws.platform, "runs": a.db.scalar(select(func.count()).select_from(PipelineRun)
                                                                                         .where(PipelineRun.workspace_id == ws.id)),
                     "latest run": f"{done} of {len(STAGES)} steps done" if run else "none"})
    if not rows:
        return Result("You have no projects to open yet. An administrator of your organisation can give you a role in one.")
    return Result(f"You can open {len(rows)} project(s).", rows=rows, columns=["project", "platform", "runs", "latest run"],
                  sources=[{"title": "Projects", "link": "#projects", "kind": "page"}], definition="Projects of your organisation where you have a role.")


def _run_status(a: Ask) -> Result:
    ws = a.db.get(Workspace, a.project_id)
    run = _latest_run(a, ws.id)
    if run is None:
        return Result(f"{ws.name} has no run of the documentation pipeline yet. Start one under Pipeline.",
                      sources=[{"title": "Pipeline", "link": f"#ws-{ws.id}/pipeline", "kind": "page"}])
    stages = {s.stage_no: s for s in a.db.scalars(select(StageRun).where(StageRun.run_id == run.id))}
    done = [n for n, s in stages.items() if s.status == "completed"]
    waiting = [n for n, s in sorted(stages.items()) if s.status == "awaiting_review"]
    failed = [n for n, s in sorted(stages.items()) if s.status == "failed"]
    nxt = next((n for n in sorted(stages) if stages[n].status != "completed"), None)
    rows = [{"step": n, "title": TITLE.get(n, ""), "kind": KIND.get(n, ""), "status": stages[n].status.replace("_", " ")} for n in sorted(stages)
            if stages[n].status != "locked"]
    parts = [f"Latest run of {ws.name}: {len(done)} of {len(STAGES)} steps done."]
    if waiting:
        parts.append("Waiting for a person: " + ", ".join(f"step {n} ({TITLE.get(n)})" for n in waiting) + ".")
    if failed:
        parts.append("Failed: " + ", ".join(f"step {n} ({TITLE.get(n)})" for n in failed) + ".")
    if nxt and not waiting and not failed:
        parts.append(f"Next: step {nxt} ({TITLE.get(nxt)}).")
    return Result(" ".join(parts), rows=rows, columns=["step", "title", "kind", "status"], as_of=run.created_at.isoformat(),
                  sources=[{"title": f"Pipeline of {ws.name}", "link": f"#ws-{ws.id}/pipeline", "kind": "page"}],
                  definition="Steps of the latest run; a gate is an approval by a person.")


def _docs(a: Ask, only: str | None = None) -> list:
    approved = "see" not in a.may            # a reader gets approved documents only, as in the docs site
    pages = site._pages(a.db, a.project_id, approved)
    if only:
        pages = [p for p in pages if (p.doc_key or p.code or "").lower() == only or only in (p.title or "").lower()]
    return pages


def _link(ws_id: str, p) -> str:
    return f"#ws-{ws_id}/docs/{p.master_id or p.feature_id}/{p.doc_key or p.code}"


def _canon(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", t.lower())


def _features(a: Ask) -> list[MasterFeature]:
    return list(a.db.scalars(select(MasterFeature).where(MasterFeature.workspace_id == a.project_id)))


def _feature(a: Ask) -> MasterFeature | None:
    return feature_named(a.db, a.project_id, a.words)


DOC_WORDS = re.compile(r"\b(overview|summary|documentation|docs?|documents?|hld|lld|srs|sdd|manual|guide|diagrams?|key links|links?|urls?|design|specification|approved|published)\b")


def asks_feature_docs(db, project_id: str | None, words: str) -> bool:
    """The question names a feature of the project together with a document word ("AI tutor overview", "is the AI tutor HLD approved")."""
    return bool(project_id and DOC_WORDS.search(words) and feature_named(db, project_id, words) is not None)


def feature_named(db, project_id: str | None, text: str) -> MasterFeature | None:
    """The feature the question names ("AI tutor", "ai-tutor", "AITutor"); the longest name wins."""
    if not project_id:
        return None
    words = f" {text} "
    flat = _canon(text)
    best = None
    for m in db.scalars(select(MasterFeature).where(MasterFeature.workspace_id == project_id)):
        name = (m.name or "").lower().strip()
        c = m.canon or _canon(name)
        if len(c) < 3:
            continue
        hit = re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", words) or (len(c) >= 5 and c in flat)
        if hit and (best is None or len(c) > len(best.canon or "")):
            best = m
    return best


ASKED_FEATURE = re.compile(r"^.*\b(?:documentation|documents?|docs?|guide|manual|link|links|url)\b (?:for|of|about|on) (?:the )?(.+?)(?: feature| module| project)?\s*[?.!]*$")


def _published(ws: Workspace, pages: list) -> list[dict]:
    """The public docs site, when the project has one and something of it is published."""
    if ws.docs_site_url and any(p.status == "published" for p in pages):
        return [{"title": "Published docs site", "link": ws.docs_site_url, "kind": "external"}]
    return []


def _site_note(ws: Workspace, pages: list) -> str:
    """Where the documents can be read: the public docs site once something is published there, otherwise this app."""
    if _published(ws, pages):
        return f" Public docs site: {ws.docs_site_url}."
    if ws.docs_site_url:
        return (f" The public docs site is {ws.docs_site_url}, but nothing of this project is published there yet (step 17 of the pipeline publishes); "
                "the links below open the documents in this app.")
    return " The project has no public docs site; the links below open the documents in this app."


def _feature_docs(a: Ask, m: MasterFeature) -> Result:
    """Every document of one feature, with its link, status and version."""
    ws = a.db.get(Workspace, a.project_id)
    pages = [p for p in _docs(a) if p.master_id == m.id]
    feature_link = {"title": f"{m.name} in the docs site", "link": f"#ws-{ws.id}/docs/{m.id}", "kind": "page"}
    if not pages:
        out = Result(f"{m.name} has no documents in the docs site of {ws.name} yet" + (" that you may read (readers see approved documents only)." if "see" not in a.may else ".")
                     + " The pipeline writes them: choose its documents in Features and documents, then run the pipeline to step 13.",
                     sources=[feature_link])
        if "write" in a.may or "see" in a.may:
            out.card = {"kind": "open", "title": "Open Features and documents", "link": f"#ws-{ws.id}/features",
                        "summary": "Choose the documents of the feature there; the pipeline writes them in its own steps, with approvals."}
        return out
    order = {k: i for i, k in enumerate(("overview", "srs", "hld", "lld", "sdd", "api", "context", "user_manual", "key_links"))}
    pages.sort(key=lambda p: (order.get(p.doc_key or "", 99), p.title or ""))
    pub = _published(ws, pages)
    statuses = Counter(p.status for p in pages)
    text = (f"{m.name} has {len(pages)} document(s) in the docs site of {ws.name}: " + ", ".join(_short(p, m) for p in pages) + ". "
            + "Open one below, or press a document to read it here. "
            + "They are " + ", ".join(f"{n} {st.replace('_', ' ')}" for st, n in statuses.items()) + "." + _site_note(ws, pages))
    if m.releases:
        text += f" Releases: {', '.join(m.releases)}."
    rows = [{"document": p.title, "status": p.status.replace("_", " "), "version": p.version} for p in pages]
    return Result(text, rows=rows, columns=["document", "status", "version"],
                  sources=[*pub, *({"title": _short(p, m), "link": _link(ws.id, p), "kind": "document"} for p in pages), feature_link],
                  definition="The versions the docs site shows" + (" (approved versions for readers)." if "see" not in a.may else "."))


def _short(p, m: MasterFeature) -> str:
    t = p.title or p.doc_key or ""
    for sep in (": ", " – ", " - "):
        if t.lower().startswith((m.name or "").lower() + sep.strip()) or t.startswith(m.name + sep):
            return t[len(m.name) + len(sep):].strip() or t
    return t


def _no_feature(a: Ask, asked: str) -> Result | None:
    """The question names something after "documentation for": when it is no feature and no document, say which features there are."""
    ws = a.db.get(Workspace, a.project_id)
    feats = _features(a)
    pages = _docs(a)
    if any(asked.lower() in (p.title or "").lower() for p in pages):
        return None
    with_docs = Counter(p.master_id for p in pages)
    names = [f"{m.name} ({with_docs[m.id]} document(s))" for m in feats if with_docs[m.id]]
    out = Result(f"{ws.name} has no feature or document called “{asked}”. "
                 + (f"Features with documents: {', '.join(names)}." if names else "No feature has documents in its docs site yet."),
                 rows=[{"feature": m.name, "documents": with_docs[m.id]} for m in feats if with_docs[m.id]], columns=["feature", "documents"],
                 sources=[{"title": "Docs site", "link": f"#ws-{ws.id}/docs", "kind": "page"}])
    return out


def _documents(a: Ask) -> Result:
    m = _feature(a)
    if m is not None:
        return _feature_docs(a, m)
    pages = _docs(a)
    ws = a.db.get(Workspace, a.project_id)
    if not pages:
        return Result(f"{ws.name} has no documents in its docs site yet.", sources=[{"title": "Docs site", "link": f"#ws-{ws.id}/docs", "kind": "page"}])
    feats = {m.id: m.name for m in _features(a)}
    rows = [{"feature": feats.get(p.master_id, "–"), "document": p.title, "status": p.status, "version": p.version} for p in pages[:40]]
    per = Counter(feats.get(p.master_id, "other") for p in pages)
    return Result(f"{ws.name} has {len(pages)} document(s) in its docs site" + (f", for {len(per)} feature(s): " + ", ".join(f"{k} {v}" for k, v in per.most_common()) if per else "") + "."
                  + (" You see the approved ones." if "see" not in a.may else "") + _site_note(ws, pages),
                  rows=rows, columns=["feature", "document", "status", "version"],
                  sources=[*_published(ws, pages), {"title": "Docs site", "link": f"#ws-{ws.id}/docs", "kind": "page"},
                           *({"title": p.title, "link": _link(ws.id, p), "kind": "document"} for p in pages[:8])],
                  definition="The versions the docs site shows.")


def _generate(a: Ask) -> Result:
    """Scenario L. The pipeline writes documents in its own steps (13 to 15) with their approvals; the assistant finds what exists
    and takes the person to the step, without starting anything by itself."""
    ws = a.db.get(Workspace, a.project_id)
    w = a.words
    want = "hld" if "hld" in w or "high level" in w else "lld" if "lld" in w or "low level" in w else None
    pages = _docs(a, want)
    m = _feature(a)
    if m is not None:
        pages = [p for p in pages if p.master_id == m.id]
    label = want.upper() if want else "documents"
    owner = m.name if m is not None else ws.name
    out = Result("", sources=[{"title": p.title, "link": _link(ws.id, p), "kind": "document"} for p in pages[:8]],
                 rows=[{"document": p.title, "status": p.status, "version": p.version} for p in pages[:20]], columns=["document", "status", "version"])
    if pages:
        out.text = (f"The {label} of {owner} exists: {len(pages)} document(s), shown below with their status. "
                    "A new version is written in the pipeline (step 13) and approved in step 15.")
    else:
        out.text = (f"{owner} has no {label} yet. Documents are written by the pipeline: choose the features and documents (steps 2 to 5), "
                    "collect sources and requirements, then step 13 writes them and step 15 approves them.")
    if "write" in a.may or "see" in a.may:
        out.card = {"kind": "open", "title": "Open the pipeline at step 13", "link": f"#ws-{ws.id}/pipeline", "summary":
                    "Writing documents runs as a step of the pipeline, with its own checks and approvals. The assistant does not start it by itself."}
    return out


# What people call the standard documents, and the title to look for.
ALIASES = [(r"\bhld\b|\bhigh[- ]level design\b", "hld"), (r"\blld\b|\blow[- ]level design\b", "lld"), (r"\bsrs\b|\bsoftware requirements?\b", "srs"),
           (r"\bsdd\b|\bsoftware design document\b", "sdd"), (r"\bapi doc\w*\b", "api documentation"), (r"\buser (manual|guide)\b", "user manual"),
           (r"\bgap analysis\b|\brequirements? (against|versus|vs\.?) (the )?implementation\b", "gap analysis"),
           (r"\bcontext diagrams?\b", "context diagrams"), (r"\boverview( summary)?\b", "overview"), (r"\bkey links\b", "key links")]
NOUN = re.compile(r"\b((?:[a-z][a-z-]+ ){0,2}?[a-z][a-z-]+) (guide|manual|notes|runbook|playbook|handbook|documentation|document|doc|specification|design)\b")
FILLER = {"the", "a", "an", "our", "my", "this", "latest", "last", "share", "show", "me", "give", "read", "open", "summarise", "summarize", "please", "project",
          "of", "for", "and"}


def _wanted(a: Ask) -> tuple[str, str]:
    """(what to look for, how it was asked): a quoted title, a standard document, or a noun phrase such as "deployment guide"."""
    m = re.search(r"[\"\u201c\u2018']([^\"\u201d\u2019']{2,200})[\"\u201d\u2019']", a.text)
    if m:
        return m.group(1).lower().strip(), m.group(1)
    for pat, title in ALIASES:
        if re.search(pat, a.words):
            return title, title.upper() if len(title) <= 3 else title
    n = NOUN.search(a.words)
    if n:
        words = [w for w in n.group(1).split() if w not in FILLER]
        if words:
            return " ".join(words), " ".join(words) + " " + n.group(2)
    return "", ""


def _document(a: Ask) -> Result:
    """One document in the chat, found by its title, by what people call it (HLD, user guide), or by a subject (deployment guide):
    its parts and their first lines, or the parts of other documents about that subject."""
    from app.assistant.knowledge import _sections
    ws = a.db.get(Workspace, a.project_id)
    want, asked = _wanted(a)
    approved = "see" not in a.may
    pages = site._pages(a.db, a.project_id, approved, site.D.markdown)
    m = _feature(a)
    if m is None and re.search(r"\b(docs|documentation) site\b", a.words):
        return _documents(a)
    if m is not None:
        fw = set(_canon(w) for w in (m.name or "").lower().split())
        rest = [k for k in want.split() if _canon(k) not in fw and _canon(k) != m.canon and k not in ("documentation", "docs", "doc", "link", "links", "url")]
        if not rest:                                     # "documentation for AI tutor": every document of the feature
            return _feature_docs(a, m)
        pages = [p for p in pages if p.master_id == m.id] or pages
        want = " ".join(rest)
    elif (fm := ASKED_FEATURE.search(a.words)) and not any(re.search(pat, a.words) for pat, _ in ALIASES):
        asked_for = re.sub(r"^(the|a|an) ", "", fm.group(1)).strip()
        if asked_for and asked_for not in ("this project", "the project", "project", "it", "this"):
            miss = _no_feature(a, asked_for)
            if miss is not None:
                return miss
    if not want:
        out = _documents(a)
        out.text = "Which document? " + out.text
        return out
    keys = want.split()
    hit = None
    for p in pages:
        t = (p.title or "").lower()
        if t == want or want in t or all(k in t for k in keys):
            hit = p if hit is None or len(p.title or "") < len(hit.title or "") else hit
    if hit is not None:
        parts = _sections(hit.markdown)
        rows = [{"part": h or "(start)", "text": (t[:300] + ("…" if len(t) > 300 else ""))} for h, t in parts if (h or t)][:40]
        return Result(f"{hit.title}, version {hit.version}, {hit.status}: {len(rows)} part(s). The first lines of each part are below; open it for the whole text.",
                      rows=rows, columns=["part", "text"], untrusted=True,
                      sources=[{"title": f"Open {hit.title}", "link": _link(ws.id, hit), "kind": "page"}],
                      definition="The version the docs site shows" + (" (approved versions for readers)." if approved else "."),
                      limitations=["Quoted as written in the document."])
    # no document of that name: the parts of other documents about the subject (the "Deployment" part of the HLD, say)
    found = []
    for p in pages:
        for h, t in _sections(p.markdown):
            hl = (h or "").lower()
            if h and all(k in hl or k[:-1] in hl for k in keys):
                found.append((p, h, t))
    if found:
        rows = [{"document": p.title, "part": h, "text": t[:600] + ("…" if len(t) > 600 else "")} for p, h, t in found[:12]]
        return Result(f"{ws.name} has no document called \u201c{asked}\u201d. These parts of its documents are about {want}:", rows=rows,
                      columns=["document", "part", "text"], untrusted=True,
                      sources=[{"title": p.title, "link": _link(ws.id, p), "kind": "document"} for p, _, _ in found[:6]],
                      definition="Parts of the docs site whose heading names the subject.", limitations=["Quoted as written in the documents."])
    have = ", ".join(p.title for p in pages[:12]) or "none yet"
    owner = m.name if m is not None else ws.name
    out = Result(f"{owner} has no {asked} and no part of a document about {want}. Its documents: {have}. "
                 "The pipeline can write it: add it as a document of a feature in Features and documents, then run the pipeline to step 13.",
                 rows=[{"document": p.title, "status": p.status, "version": p.version} for p in pages[:20]], columns=["document", "status", "version"],
                 sources=[{"title": "Docs site", "link": f"#ws-{ws.id}/docs", "kind": "page"}])
    if "write" in a.may or "see" in a.may:
        out.card = {"kind": "open", "title": "Open Features and documents", "link": f"#ws-{ws.id}/features",
                    "summary": "Choose the documents of each feature there; the pipeline writes them in its own steps, with approvals."}
    return out


def _missing(a: Ask) -> Result:
    """Standard documents that the docs site does not have yet."""
    from app.domain.documents import DOC_TYPES as ALL, REQUIREMENT_DOCS
    DOC_TYPES = [d for d in ALL if d["code"] not in REQUIREMENT_DOCS]      # the documentation set; BRD, PRD and FRS belong to requirements runs
    ws = a.db.get(Workspace, a.project_id)
    pages = _docs(a)
    have = Counter((p.code or "") for p in pages)
    rows = [{"document": d["title"], "in the docs site": f"{have[d['code']]} feature(s)" if have[d["code"]] else "missing"} for d in DOC_TYPES]
    miss = [r["document"] for r in rows if r["in the docs site"] == "missing"]
    return Result((f"{len(miss)} of {len(DOC_TYPES)} standard documents are missing in the docs site of {ws.name}: {', '.join(miss)}." if miss
                   else f"Every standard document is in the docs site of {ws.name}."), rows=rows, columns=["document", "in the docs site"],
                  sources=[{"title": "Docs site", "link": f"#ws-{ws.id}/docs", "kind": "page"}, {"title": "Pipeline", "link": f"#ws-{ws.id}/pipeline", "kind": "page"}],
                  definition="Standard document types of the pipeline against the documents its docs site shows.",
                  limitations=["Not every project needs every document; the features of the project decide which ones are written."])


C = "pipeline"
register(Capability("pipeline.projects", "My projects", C, None, None, "internal", "read",
                    (r"\b(my|which|list( of)?|all) projects?\b(?!.*\b(risk|delay|late|behind|health)\w*\b)", r"\bprojects? (do i|can i)\b"), _projects,
                    needs_project=False, suggestions=("Which projects can I open?",), examples=("Show all active projects.", "Which projects can I open?", "List my projects")))
register(Capability("pipeline.run_status", "Pipeline run status", C, None, "see", "internal", "read",
                    (r"\bpipeline\b(?!.*\b(navigate|go to)\b)", r"\b(run|step|gate)s?\b.*\b(status|waiting|where|stuck|next)\b", r"\bwhich step\b", r"\bgate [a-e]\b"),
                    _run_status, pages=("pipeline",), suggestions=("Where is the pipeline of this project?", "Which step waits for approval?"),
                    examples=("Where is the pipeline of this project?", "Which step waits for approval?", "Is the documentation run stuck?")))
register(Capability("pipeline.documents", "Documents of the project", C, None, None, "internal", "read",
                    (r"\bdocuments\b", r"\bdocs site\b", r"\bwhich (documents|docs)\b", r"\b(documentation|docs) (of|for) (this|the|my|our) project\b",
                     r"\bfeatures?\b.*\b(documentation|docs|documents?)\b"), _documents, weight=1.0,
                    pages=("docs", "library"), suggestions=("Which documents does this project have?",),
                    examples=("Which documents does this project have?", "List the documents", "What is in the docs site?")))
register(Capability("pipeline.document", "Document by name", C, None, None, "internal", "read",
                    (r"\b(show|open|read|display|share|send|give|summari[sz]e|find|get|need|want)\b.*\b(document|doc|guide|manual|notes|runbook|specification|design|hld|lld|srs|sdd|gap analysis)\b(?!s)",
                     r"\b(deployment|installation|install|setup|operations?|admin|integration|test|migration|release|onboarding|support|user|developer|operator|api) (guide|manual|notes|runbook|documentation|document)\b",
                     r"\brequirements? (against|versus|vs) (the )?implementation\b", r"\bshow (me )?the document\b",
                     r"\b(links?|urls?)\b.*\b(doc\w*|guide|manual|hld|lld|srs|sdd)\b", r"\b(doc\w*|guide|manual|hld|lld|srs|sdd)\b.*\b(links?|urls?)\b",
                     r"\b(documentation|docs?|documents) (for|of|about|on) (?!(this|the|my|our) project\b)\w", r"\bwhere (is|are|can i (find|get|see)|do i find)\b.*\b(doc\w*|guide|manual|hld|lld|srs|sdd)\b",
                     r"\b(share|send|show|give)\b.*\b(documentation|docs)\b",
                     r"\b(is|are|was|were|has|have)\b.*\b(hld|lld|srs|sdd|document|doc|guide|manual|documentation)\b.*\b(approved|published|ready|written|reviewed|up to date|latest|stale)\b"), _document,
                    weight=1.7, pages=("docs",), examples=("Share the deployment guide", "Show me the HLD", "Share the link of the documentation for a feature", "Where is the user manual?", "Summarise the latest release documentation.",
                                                            "Compare the latest requirements against implementation.", "Open the user manual")))
register(Capability("pipeline.missing_docs", "Missing documents", C, None, None, "internal", "read",
                    (r"\bmissing (documentation|documents?|docs)\b", r"\b(documentation|documents?|docs) (are |is )?missing\b", r"\bwhich documents? (are|is) not\b", r"\b(docs|documents?)\b.*(not|n't) (been )?(written|created|generated|done)\b"),
                    _missing, weight=1.9, suggestions=("Show missing documentation.",), examples=("Show missing documentation.", "Which documents are not written yet?")))
register(Capability("pipeline.generate", "Generate documents (through the pipeline)", C, None, None, "internal", "document",
                    (r"\b(generate|write|create|produce|make)\b.*\b(hld|lld|srs|sdd|documents?|docs|design|documentation)\b(?!.*\b(closure|sprint|quarter|readiness) report\b)",), _generate, weight=1.3,
                    suggestions=("Generate the project HLD",), examples=("Generate an HLD for this project.", "Create an API documentation report.",
                                                                          "Generate release documentation.", "Write the LLD")))
