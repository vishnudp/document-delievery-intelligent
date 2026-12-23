"""The code insights of Delivery Intelligence: developer workbench, code intelligence, code review intelligence and technical debt.

Records: di_code_changes (pull requests, commits, branches with the story keys they name). They come from
* the connector "GitHub code" (Import → Connectors): app/tools/eng_code.py reads pull requests with their reviews, size, checks and
  changed folders, and the latest commits; each pull adds or updates them (unique on kind, repository and ref), never twice;
* an upload of a JSON array exported from any Git host (GitHub, GitLab or the shape of POST …/code/changes): preview, then record;
* one change recorded by hand.
The insights only read; their advice goes to the Decision register. The figures are counted from records, without a model.

The insights themselves are in code_workbench.py, code_trace.py and code_debt.py; what they share is in code_common.py.
"""
from __future__ import annotations

from datetime import timedelta

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.delivery import connectors, insights
from app.delivery.api import project
from app.delivery.api_more import _gate, _see
from app.delivery.intel import code_common as cc
from app.delivery.intel import code_debt, code_trace, code_workbench
from app.delivery.models import DiCodeChange, DiPeriod, DiPerson, DiWorkItem
from app.pipeline.engine import audit

# ------------------------------------------------------------------ the insights

insights.register(insights.Insight(
    key="developer_workbench", title="Developer workbench", module="workbench", tab="engineering", order=10,
    description="Developer Workbench: give developers a consolidated view of assigned stories, dependencies and technical documentation.",
    Params=code_workbench.Params, compute=code_workbench.compute,
    how=["Finds the person's open items of the sprint, overdue items from elsewhere and open defects assigned to them (by user or display name).",
         "Follows the dependencies both ways: what blocks each item (with the blocker's assignee) and who waits on the person.",
         "Adds their open pull requests with merge readiness, the reviews asked of them, the latest failing build of their branches and the failing tests of their items.",
         "Matches the documents of the Documentation Pipeline to the items by Jira key, module or title words, and lists links in the item descriptions.",
         "Compares the hours remaining with the person's free capacity in the rest of the sprint."],
    runs=["By hand on Engineering → Developer workbench (anyone can choose a person).", "From the assistant: \"what needs my attention today?\".",
          "As an agent in workflows and through MCP (delivery_developer_workbench)."],
    proposes="Nothing: it shows what needs action today.",
    phrases=(r"\b(on my plate|my (day|work ?bench|work today)|what do i have (today|on))\b", r"\b(developer )?workbench\b", r"\bmy (prs?|pull requests?|code reviews?|reviews?|builds?)\b", r"\b(code )?reviews? (are |is )?(assigned to|waiting (for|on)|asked of|for) me\b",
             r"\bwhat needs my attention\b", r"\bwhat (do|should) i (fix|review) (today|first)\b",
             r"\b(docs?|documents?|documentation) (for|about) my (stories|tasks|items|work)\b", r"\bmy (day|morning) (view|summary)\b"),
    examples=("What needs my attention today?", "Which reviews are waiting for me?", "Show my pull requests and their state.",
              "Is anything blocking my stories?", "Which documents explain my stories?", "Show the developer workbench."),
    suggestions=("Which reviews are waiting for me?", "Show my pull requests and their state."), weight=1.45))

insights.register(insights.Insight(
    key="code_intelligence", title="Code intelligence", module="code", tab="engineering", order=20,
    description="Code Intelligence: connect PRs, commits, branches and code changes to Jira stories.",
    Params=code_trace.TraceParams, compute=code_trace.trace,
    how=["Reads the pull requests, commits and branches recorded for the project (connector GitHub code, upload or by hand).",
         "Finds the story keys (DDMD-12) each one names in its title, branch or message.",
         "For each story of the sprint: pull requests open and merged, commits, lines changed, services touched and the last change.",
         "Flags stories done with no merged code, stories in progress with no code for more than code.stale_days days, changes naming no story "
         "(untracked work) and changes naming keys that do not exist.",
         "Adds the churn per module and advises linking the untracked work."],
    runs=["By hand on Engineering → Code intelligence.", "From the assistant.", "After each pull of the connector GitHub code, in workflows and through MCP."],
    proposes="Advice: link the untracked changes to stories and check the stories done without code.",
    phrases=(r"\bcode intelligence\b", r"\b(untracked|unlinked) (work|changes?|commits?|code|prs?|pull requests?)\b",
             r"\b(stor(y|ies)|items?)\b.*\b(without|with no|no) (any |a )?(code|commits?|prs?|pull requests?|branch(es)?)\b",
             r"\b(prs?|pull requests?|commits?|branch(es)?)\b.*\b(linked|link|for|naming|name)\b.*\b(stor(y|ies)|jira|tickets?)\b",
             r"\b(traceability|trace)\b.*\b(code|commits?|prs?)\b", r"\bcode (churn|changes?) (by|per) (module|story|service)\b",
             r"\bwhich (commits?|prs?|pull requests?) (belong|relate) to\b"),
    examples=("Which stories are done without any code?", "Show untracked code changes.", "Which pull requests are linked to the stories of this sprint?",
              "Which commits name no Jira story?", "Show code churn by module."),
    suggestions=("Show untracked code changes.", "Which stories are done without any code?"), weight=1.4))

insights.register(insights.Insight(
    key="code_review", title="Code review intelligence", module="code_review", tab="engineering", order=30,
    description="Code Review Intelligence: track review turnaround, quality issues and merge readiness.",
    Params=code_trace.ReviewParams, compute=code_trace.review,
    how=["Takes the pull requests opened in the window (days, 30 by default).",
         "Measures the time to first review (median and 75th percentile), the time to merge, review rounds, comments and size.",
         "Finds merges without any review and open pull requests waiting longer than code.review_sla_hours.",
         "Works out the merge readiness of each open pull request: approvals (code.required_approvals), checks, conflicts, changes asked, story link, draft.",
         "Shows each reviewer's load and advises on the overdue reviews."],
    runs=["By hand on Engineering → Code review.", "From the assistant.", "As an agent in workflows (for example every morning) and through MCP."],
    proposes="Advice: review the pull requests waiting longer than the agreed time.",
    phrases=(r"\bcode reviews?\b", r"\breview (turnaround|time|times|load|backlog|speed)\b", r"\btime to (first )?(review|merge)\b",
             r"\bmerge readiness\b", r"\b(ready|readiness) to merge\b", r"\b(prs?|pull requests?) (are |do |to )?(wait\w*|awaiting|pending|sit) (for )?(a )?reviews?\b", r"\breviews? (are |is )?overdue\b",
             r"\bunreviewed\b", r"\bmerged without (a |any )?reviews?\b", r"\boverdue reviews?\b", r"\breviewers?'? (load|workload)\b", r"\b(large|big) (prs?|pull requests?)\b"),
    examples=("How long do pull requests wait for review?", "Which pull requests are ready to merge?", "Which reviews are overdue?",
              "Were any pull requests merged without review?", "Show the reviewers' load."),
    suggestions=("Which pull requests are ready to merge?", "Which reviews are overdue?"), weight=1.4))

insights.register(insights.Insight(
    key="tech_debt", title="Technical debt intelligence", module="tech_debt", tab="engineering", order=70,
    description="Technical Debt Intelligence: measure and prioritise technical debt.",
    Params=code_debt.Params, compute=code_debt.compute,
    how=["Finds the debt items: kind tech debt or refactor, a tech-debt label, or titles with refactor, clean-up, upgrade or deprecated.",
         "Reads the latest SonarQube figures (code smells, duplication, coverage, debt minutes) and vulnerable libraries open for more than 30 days.",
         "Finds hot spots: modules and services with bugs, incidents and changed lines in the last 90 days.",
         f"Scores each debt item: {code_debt.ITEM_FORMULA}.",
         "Measures the share of logged effort that went to debt in the last 3 sprints and proposes the top items for the next sprint "
         "(tech_debt.capacity_share of its capacity)."],
    runs=["By hand on Engineering → Technical debt.", "From the assistant.", "As an agent before sprint planning, in workflows and through MCP."],
    proposes="Advice: plan the top debt items into the next sprint, within the share of capacity set aside for debt.",
    phrases=(r"\btech(nical)?[ -]debt\b", r"\bdebt items?\b", r"\bhot ?spots?\b", r"\brefactor(ing)? (backlog|first|priorit\w*|candidates?)\b",
             r"\bwhat (should|to) (we )?refactor\b", r"\b(outdated|old) (vulnerable )?(libraries|dependencies)\b"),
    examples=("How much technical debt do we have?", "Which debt items should we fix first?", "Where are the hot spots in the code?",
              "How much of our effort goes to technical debt?", "What should we refactor next sprint?"),
    suggestions=("Which debt items should we fix first?", "Where are the hot spots in the code?"), weight=1.4))


# ------------------------------------------------------------------ the connector "GitHub code"

DEFAULT_BRANCHES = ("main", "master", "develop", "development", "trunk", "HEAD")


def branch_rows(data: dict, base: str = "") -> list[dict]:
    """The branches of a pull, as changes of kind branch. The default branches (main, master, develop, the connector's base) are left
    out: they name no story. A branch without a date takes the date of its head commit when that commit was pulled too."""
    dates = {str(c.get("sha") or c.get("id") or c.get("hash") or ""): c.get("date") for c in data.get("commits") or []}
    out = []
    for b in data.get("branches") or []:
        name = str(b.get("name") or b.get("ref") or "")
        if not name or name in DEFAULT_BRANCHES or name == base or b.get("default"):
            continue
        sha = str(b.get("sha") or "")
        out.append({**b, "kind": "branch", "ref": name, "date": b.get("date") or dates.get(sha) or next((d for k, d in dates.items() if sha and k.startswith(sha)), None)})
    return out


def _apply(db: Session, tenant_id: str, project_id: str, actor: str, source, data: dict, mock: bool, host: str = "github") -> dict:
    """Records the pull requests, commits and branches of one pull of a code host (host: github, gitlab or bitbucket; it becomes the
    change's source). Each is added or updated once (unique on kind, repository and ref)."""
    cfg = (source.defaults or {}).get("connector") or {}
    repo = cfg.get("repo") or cfg.get("project") or data.get("repo") or ""
    keys, _ = cc.project_keys(db, project_id)
    counts = {"new": 0, "changed": 0, "unchanged": 0, "error": 0}
    prs = commits = branches = unlinked = 0
    errors = []
    for raw in [*(data.get("pulls") or []), *({**c, "kind": "commit"} for c in data.get("commits") or []), *branch_rows(data, cfg.get("base", ""))]:
        try:
            body = cc.parse(raw, repo)
        except (ValueError, TypeError) as e:
            counts["error"] += 1
            errors.append(cc.problem(e))
            continue
        x, state = cc.upsert(db, tenant_id, project_id, actor, body, host)
        counts[state] += 1
        prs += body.kind == "pull_request"
        commits += body.kind == "commit"
        branches += body.kind == "branch"
        unlinked += not any(k in keys for k in x.item_keys or [])
    audit(db, "di.code_change.pulled", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=source.id, repo=repo, mock=mock, host=host, **counts)
    what = f"{prs} pull request(s) and {commits} commit(s)" if not branches else f"{prs} pull request(s), {commits} commit(s) and {branches} branch(es)"
    return {"summary": f"{what} recorded, {unlinked} naming no story.", "counts": counts,
            "notes": [f"{counts['error']} could not be read, for example: {errors[0]}"] if errors else []}


def _yes(v: str | None) -> bool:
    return (v or "").strip().lower() in ("yes", "true", "1", "on")


connectors.register_kind(connectors.Kind(
    kind="github_code", title="GitHub code", tool="github.pulls", needs=("repo",), brings="code", integration="github_code",
    args=lambda cfg: {"repo": cfg["repo"], "state": "all", "limit": 100, "with_commits": True, "with_branches": (cfg.get("branches") or "yes").strip().lower() not in ("no", "false", "0", "off"),
                      **({"base": cfg["base"]} if cfg.get("base") else {})},
    count=lambda d: len(d.get("pulls") or []) + len(d.get("commits") or []) + len(d.get("branches") or []), apply=_apply,
    hint="Pull requests (with reviews, size, checks and changed files), the latest commits and the branches of a repository (setting branches=no leaves them out), "
         "linked to the stories they name. Uses the server's GitHub token.",
    fields={"repo": "owner/repository", "base": "default branch, e.g. main (optional)",
            "branches": "no: leave the branches out (by default they are recorded, so a story branch without a pull request shows)"}))


# ------------------------------------------------------------------ routes

class UploadIn(BaseModel):
    changes: list[dict] = Field(min_length=1, max_length=2000)    # JSON exported from any Git host, or the shape of POST …/code/changes
    repo: str = Field(default="", max_length=200)                 # for changes that do not say their repository
    apply: bool = False


def _bad(e: Exception) -> HTTPException:
    return HTTPException(422, cc.problem(e))


@project.post("/code/changes", status_code=201)
def add_code_change(ws_id: str, body: cc.ChangeIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Records one pull request, commit or branch by hand (or updates the one with the same kind, repository and ref). Body: kind, repo, ref,
    title, message, author, branch, base_branch, status, item_keys (found in the title, branch and message when empty), services, reviewers,
    approvals, changes_requested, comments, additions, deletions, files_changed, checks, mergeable, opened_at, first_review_at, merged_at,
    closed_at and url. Returns the change with the story keys it names."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "record code changes", "code")
    try:
        body.checked()
    except ValueError as e:
        raise _bad(e) from None
    x, state = cc.upsert(db, ws.tenant_id, ws.id, actor, body, "manual")
    audit(db, "di.code_change.recorded", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, change=x.id, kind=x.kind, ref=x.ref, state=state)
    db.commit()
    return {**cc.view(x), "state": state}


@project.post("/code/changes/upload")
def upload_code_changes(ws_id: str, body: UploadIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Reads a JSON array of pull requests and commits exported from a Git host (GitHub and GitLab field names are understood, as is the
    shape of POST …/code/changes). With apply=false it only previews each change: new, changed, unchanged or error, with the story keys it
    names. With apply=true the changes are recorded; uploading the same file again adds nothing twice. Returns {rows, counts, applied}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "upload code changes", "code")
    keys, prefixes = cc.project_keys(db, ws.id)
    rows, counts = [], {"new": 0, "changed": 0, "unchanged": 0, "error": 0}
    for n, raw in enumerate(body.changes, start=1):
        try:
            ch = cc.parse(raw, body.repo)
        except (ValueError, TypeError) as e:
            counts["error"] += 1
            rows.append({"row": n, "status": "error", "problem": cc.problem(e), "kind": "", "ref": str((raw or {}).get("number") or (raw or {}).get("sha") or "")
                         if isinstance(raw, dict) else "", "title": "", "item_keys": [], "story": False})
            continue
        _, state = cc.upsert(db, ws.tenant_id, ws.id, actor, ch, "upload", write=body.apply)
        counts[state] += 1
        ks = cc.keys_of(ch)
        rows.append({"row": n, "status": state, "problem": "", "kind": ch.kind, "ref": ch.ref, "title": ch.title, "author": ch.author, "item_keys": ks,
                     "story": any(k.rsplit("-", 1)[0] in prefixes and k in keys for k in ks)})
    if body.apply:
        audit(db, "di.code_change.uploaded", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, **counts)
        db.commit()
    else:
        db.rollback()
    return {"rows": rows, "counts": counts, "applied": body.apply}


@project.get("/code/changes")
def list_code_changes(ws_id: str, item_key: str = "", status: str = "", kind: str = "", limit: int = 200, db: Session = Depends(get_db),
                      c: Container = Depends(get_container)):
    """Lists the recorded pull requests, commits and branches, newest first. Query: item_key (changes naming that story), status (open, draft,
    merged, closed, pushed), kind (pull_request, commit, branch) and limit (at most 1000). Returns {changes: [...]}."""
    ws = _see(db, c, ws_id, "code")
    if kind and kind not in cc.KINDS:
        raise HTTPException(422, f"kind is one of {', '.join(cc.KINDS)}.")
    if status and status not in cc.STATES:
        raise HTTPException(422, f"status is one of {', '.join(cc.STATES)}.")
    q = select(DiCodeChange).where(DiCodeChange.project_id == ws.id)
    if kind:
        q = q.where(DiCodeChange.kind == kind)
    if status:
        q = q.where(DiCodeChange.status == status)
    rows = db.scalars(q.order_by(DiCodeChange.opened_at.desc()))
    key = item_key.strip().upper()
    out = [cc.view(x) for x in rows if not key or key in (x.item_keys or [])]
    return {"changes": out[:max(1, min(limit, 1000))]}


@project.delete("/code/changes/{change_id}")
def delete_code_change(ws_id: str, change_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Deletes one recorded code change (a pull again brings it back if the code host still has it). Returns {ok: true}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "delete code changes", "code")
    x = db.get(DiCodeChange, change_id)
    if x is None or x.project_id != ws.id:
        raise HTTPException(404, "Code change not found.")
    audit(db, "di.code_change.deleted", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, change=x.id, kind=x.kind, ref=x.ref)
    db.delete(x)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ demonstration data

def demo(db: Session, tenant_id: str, project_id: str, actor: str = "demo") -> dict:
    """Adds the demonstration pull requests and commits (app/tools/eng_code.py) to a project, naming its own work items and people, dated
    within its running sprint. Does nothing when the project has code changes already."""
    from app.tools import eng_code
    if db.scalar(select(DiCodeChange.id).where(DiCodeChange.project_id == project_id).limit(1)):
        return {"added": 0, "note": "The project has code changes already."}
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False), DiWorkItem.kind != "epic")
                            .order_by(DiWorkItem.created_at, DiWorkItem.key)))
    if not items:
        return {"added": 0, "note": "The project has no work items to link code to."}
    names = [p.person for p in db.scalars(select(DiPerson).where(DiPerson.project_id == project_id, DiPerson.active.is_(True)).order_by(DiPerson.person))]
    names = names or sorted({i.assignee for i in items if i.assignee}) or ["developer"]
    demo_people = ["asha", "ravi", "meera", "kiran"]
    who = {d: names[n % len(names)] for n, d in enumerate(demo_people)}
    keymap = {f"DDMD-{n}": items[(n - 1) % len(items)].key for n in range(1, 16)}
    owner = {f"DDMD-{n}": items[(n - 1) % len(items)].assignee for n in range(1, 16)}

    def swap(text: str) -> str:
        for k in sorted(keymap, key=len, reverse=True):
            text = text.replace(k, keymap[k])
        return text
    per = db.scalar(select(DiPeriod).where(DiPeriod.project_id == project_id, DiPeriod.kind == "sprint", DiPeriod.status == "active").limit(1))
    now = insights.now()
    target = min(now, cc.day_start(per.ends_on) + timedelta(hours=17)) if per and per.ends_on else now
    latest = max(cc.ChangeIn.model_validate(cc.normalise(p)).opened_at for p in eng_code.PULLS)
    shift = target - cc._utc(latest) - timedelta(hours=6)
    repo = "example/learning-portal"
    added = 0
    for raw in [*eng_code.PULLS, *({**c, "kind": "commit"} for c in eng_code.COMMITS)]:
        r = dict(raw)
        for k in ("title", "branch", "message"):
            if r.get(k):
                r[k] = swap(r[k])
        keys = insights.item_keys(raw.get("title", ""), raw.get("branch", ""), raw.get("message", ""))
        r["author"] = (owner.get(keys[0]) if keys else "") or who.get(r.get("author", ""), names[0])
        r["reviewers"] = [who.get(x, x) for x in r.get("reviewers") or [] if who.get(x, x) != r["author"]]
        for k in ("created_at", "merged_at", "closed_at", "first_review_at", "date"):
            if r.get(k):
                r[k] = (cc._utc(cc.ChangeIn.model_validate({"ref": "x", "opened_at": r[k]}).opened_at) + shift).isoformat()
        r["url"] = f"https://github.com/{repo}/{'pull/' + str(r['number']) if 'number' in r else 'commit/' + r['sha']}"
        body = cc.parse(r, repo)
        cc.upsert(db, tenant_id, project_id, actor, body, "demo")
        added += 1
    debt = _demo_debt(db, tenant_id, project_id, actor)
    audit(db, "di.code_change.demo", tenant_id=tenant_id, workspace_id=project_id, actor=actor, added=added, debt_items=debt)
    db.flush()
    return {"added": added, "debt_items": debt}


DEMO_DEBT = [("Refactor the payment retry logic", "payments", 16, "high"), ("Upgrade the PDF library to a supported version", "web", 8, "medium"),
             ("Clean up duplicated validation in the sign-in forms", "web", 6, "low")]


def _demo_debt(db: Session, tenant_id: str, project_id: str, actor: str) -> int:
    """A few technical debt items in the backlog (tasks labelled tech-debt), for the technical debt insight."""
    from app.delivery import work
    from app.models import Workspace
    ws = db.get(Workspace, project_id)
    have = set(db.scalars(select(DiWorkItem.title).where(DiWorkItem.project_id == project_id)))
    n = 0
    for title, module, hours, prio in DEMO_DEBT:
        if title in have:
            continue
        work.create_item(db, tenant_id, project_id, ws.name if ws else "", actor,
                         work.ItemIn(title=title, kind="task", module=module, estimate_hours=hours, priority=prio, custom={"labels": ["tech-debt"]}))
        n += 1
    return n
