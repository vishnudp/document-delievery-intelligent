"""Going on when a step asks for something a person does not have.

Nothing here hides a problem: what was missing is filled in with the plain default, written to the audit trail, and shown
later as a warning, an open question or a recorded reason. Only things without which there is nothing to work with (no
feature at all, a step that could not run) still stop a run.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import catalog, master
from app.domain.documents import missing_dependencies
from app.domain.expectations import blocking
from app.domain.features import features, in_scope, label
from app.models import FeatureRepo, MissingSourceAck, Repository, RequirementSet
from app.pipeline import engine
from app.pipeline.handlers.stage05_documents import existing_codes
from app.pipeline.validators import VALIDATORS, feature_expectations

REASON = "Continued without it."


class CannotProceed(ValueError):
    pass


def _step3(db: Session, run_id: str, actor: str) -> list[str]:
    done = []
    for f in features(db, run_id):
        if f.resolution in ("ambiguous", "unmatched", "error"):
            f.name = f.name or f.input_label or f.jira_key
            f.resolution, f.jira_key, f.jira_issues = "manual", None, []
            f.notes = [*f.notes, f"{actor} continued with this feature by name, without a Jira issue."]
            done.append(f"{label(f)}: kept by name, without a Jira issue")
    db.flush()
    master.link_run(db, run_id)
    return done


def _step4(db: Session, run_id: str, actor: str) -> list[str]:
    done = []
    for f in features(db, run_id):
        if f.action in ("create", "update") and not f.action_ack:
            f.action_ack = True
            done.append(f"{label(f)}: {f.action} is kept as chosen")
    return done


def _step5(db: Session, run_id: str, actor: str) -> list[str]:
    cat, done = catalog.for_run(db, run_id), []
    for f in in_scope(db, run_id):
        if not f.documents:
            f.documents, f.doc_mode = cat.standard(), "all"
            done.append(f"{label(f)}: every standard document was selected")
        docs = list(f.documents)
        while extra := {m for ms in missing_dependencies(docs, existing_codes(f), cat.by_code).values() for m in ms}:
            docs = [c for c in cat.by_code if c in set(docs) | extra]
        if docs != f.documents and set(docs) != set(f.documents):
            done.append(f"{label(f)}: added {', '.join(cat.title(c) for c in docs if c not in f.documents)}")
            f.documents, f.doc_mode = docs, "custom"
    return done


def _step6(db: Session, run_id: str, actor: str) -> list[str]:
    done = []
    for f in in_scope(db, run_id):
        for _ in range(3):       # a repository that is left out can make the next expectation fail
            open_ = blocking(feature_expectations(db, run_id, f))
            if not open_:
                break
            for e in open_:
                if e["key"] != "branches":
                    db.add(MissingSourceAck(feature_id=f.id, expectation=e["key"], actor=actor, reason=REASON))
                    done.append(f"{label(f)}: continued without {e['label'][0].lower() + e['label'][1:]}")
                    continue
                for fr in db.scalars(select(FeatureRepo).where(FeatureRepo.feature_id == f.id, FeatureRepo.included.is_(True))):
                    if not fr.needs_choice and fr.selected_sha:
                        continue
                    name = db.get(Repository, fr.repo_id).full_name
                    if not fr.selected_sha:
                        newest = max((b for b in fr.candidates or [] if b.get("sha")), key=lambda b: b.get("date") or "", default=None)
                        if newest is None:
                            fr.included = False
                            done.append(f"{label(f)}: {name} could not be read and was left out")
                            continue
                        fr.selected_branch, fr.selected_sha, fr.commit_date, fr.selection_method = newest["name"], newest["sha"], newest.get("date"), "automatic"
                    fr.needs_choice = False
                    done.append(f"{label(f)}: {name} is read at branch {fr.selected_branch}")
            db.flush()
    return done


STEPS = {3: _step3, 4: _step4, 5: _step5, 6: _step6}


def proceed(db: Session, run_id: str, stage_no: int, actor: str) -> list[str]:
    """Finish a step that waits or failed. Returns what was decided on the way."""
    st = engine.get_stage(db, run_id, stage_no)
    if stage_no in STEPS:
        engine.require_status(db, run_id, stage_no, "awaiting_review")
        done = STEPS[stage_no](db, run_id, actor)
        db.flush()
        if left := VALIDATORS[stage_no](db, run_id):
            raise CannotProceed(left[0])
        engine.audit(db, "stage.proceeded", run_id=run_id, actor=actor, stage_no=stage_no, decided=done)
        engine.confirm(db, run_id, stage_no, actor, {"proceeded": {"by": actor, "decided": done}})
        return done
    if stage_no == 14 and st.status == "failed" and (st.output or {}).get("errors"):
        cat, done = catalog.for_run(db, run_id), []
        for e in st.output["errors"]:
            issues = st.output["features"][e["feature_id"]]["documents"][e["code"]]
            f = next((x for x in features(db, run_id) if x.id == e["feature_id"]), None)
            if f and any(i["check"] == "missing" for i in issues):
                f.documents = [c for c in f.documents if c != e["code"]]
                done.append(f"{e['label']}: continued without {cat.title(e['code'])}, which was not written")
            else:
                done.append(f"{e['label']}: {cat.title(e['code'])} keeps {sum(1 for i in issues if i['severity'] == 'error')} known error(s)")
    elif stage_no == 16 and st.status == "failed" and (st.output or {}).get("publication_id"):
        done = [f"The preview keeps {st.output.get('broken_links') or 0} broken link(s)"]
    else:
        raise CannotProceed("This step has no result yet to continue with. Run it again, or go back to an earlier step.")
    engine.audit(db, "stage.proceeded", run_id=run_id, actor=actor, stage_no=stage_no, decided=done)
    engine.complete(db, run_id, stage_no, {**st.output, "proceeded": {"by": actor, "decided": done}}, [*(st.warnings or []), f"{actor} continued with known problems. {'. '.join(done)}."])
    st.error = None
    return done


def can_proceed(db: Session, run_id: str, stage_no: int) -> bool:
    """Is there a result to continue with, although something is open?"""
    st = engine.get_stage(db, run_id, stage_no)
    if stage_no in STEPS:
        return st.status == "awaiting_review"
    return st.status == "failed" and bool((st.output or {}).get({14: "errors", 16: "publication_id"}.get(stage_no, "-")))


def leave_conflicts_open(db: Session, run_id: str, actor: str) -> int:
    """Gate B: every conflict nobody decided becomes an open question. All versions are kept."""
    n = 0
    for rs in db.scalars(select(RequirementSet).where(RequirementSet.run_id == run_id)):
        conflicts, questions = [dict(c) for c in rs.conflicts], list(rs.open_questions)
        for cf in conflicts:
            if not cf.get("resolution"):
                n += 1
                cf.update(resolution="open_question", prefer=None, note="Left open when the requirements were approved.", decided_by=actor)
                questions.append(f"Unresolved conflict: {cf['statement']} ({', '.join(cf['requirements'])}).")
        rs.conflicts, rs.open_questions = conflicts, questions
    db.flush()
    return n


def finish_without_publishing(db: Session, run_id: str, actor: str) -> None:
    """Pass over steps 16 and 17, so the run can be completed. They can be reopened later."""
    if engine.get_stage(db, run_id, 15).status != "completed":
        raise CannotProceed("Approve the documents in step 15 first.")
    for no in (16, 17):
        st = engine.get_stage(db, run_id, no)
        if st.status == "running":
            raise CannotProceed(f"Step {no} is running. Wait until it has finished.")
        if st.status != "completed" or no == 17 and not (st.output or {}).get("pr_url"):
            st.error = None
            engine.pass_over(db, run_id, no, f"{actor} finished without publishing.")
    engine.audit(db, "publication.skipped", run_id=run_id, actor=actor)
