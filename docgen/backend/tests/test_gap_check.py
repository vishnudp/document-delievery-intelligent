"""GAP analysis: optional, after the steps, one feature at a time."""
import asyncio
import json
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from app.domain import catalog, gap
from app.domain.evidence import Evidence, Item
from app.main import create_app
from app.models import GapCheck, StageRun
from app.prompts.guard import check_output
from tests.flow import approve, start, to_gate_b


# ---------------------------------------------------------------- words and requests

def evidence(code: dict[str, str], reqs: list[str], name="Event Hub") -> Evidence:
    items = {k: Item(k, "CODE", f"org/events src/{k}.ts", v, k, meta={"doc": k}) for k, v in code.items()}
    rs = [{"req_id": f"R{i}", "type": "functional", "statement": s, "acceptance_criteria": []} for i, s in enumerate(reqs, 1)]
    return Evidence({"feature_id": "f", "name": name, "label": name}, items, rs, None)


def state(ev, stored=None):
    code = gap.Code(ev)
    m = {r["req_id"]: code.match(r) for r in ev.requirements}
    return code, m, gap.merged(ev.requirements, code, m, stored or {})


@pytest.mark.parametrize("a, b", [("notification", "notifies"), ("registered", "registration"), ("deleted", "delete"), ("learners", "learner"),
                                  ("certificates", "certificate"), ("creating", "create"), ("certifications", "certify")])
def test_word_forms_match(a, b):
    assert gap.stem(a) == gap.stem(b)


def test_words_find_code_and_say_when_there_is_none():
    ev = evidence({"K1#1": "export async function notifyLearners(eventId) { queue.add('notification', { delayMinutes: 15 }) }",
                   "K2#1": "router.delete('/events/:id', requireAdmin, removeEvent)"},
                  ["Learners must get a notification when an event is published.",
                   "The event hub must print certificates in Hindi.",
                   "The Event Hub must support events."])
    code, m, items = state(ev)
    assert m["R1"].ids == ["K1#1"] and items[0]["classification"] == "unchecked"
    assert items[1]["classification"] == "not_found" and items[1]["method"] == "words"
    assert "words only" in items[1]["statement"]                 # never presented as a finding of the model
    assert not m["R3"].parts                                  # the feature's own name is everywhere, so it proves nothing
    assert gap.waiting(items) == ["R1"]


def test_requests_stay_small_and_keep_requirements_about_the_same_code_together():
    long = "\n".join(f"const filler{i} = {i};" for i in range(400))
    code = {"K1#1": f"{long}\nfunction notifyLearner(minutes) {{ sendMail(minutes) }}\n{long}",
            "K2#1": f"{long}\nfunction exportAttendance(report) {{ writeExcel(report) }}\n{long}"}
    ev = evidence(code, [s for i in range(5) for s in (f"Learner must be notified by mail, variant {i}", f"Attendance export must write an Excel report, variant {i}")])
    c, m, items = state(ev)
    bs = gap.batches([r for r in ev.requirements], c, m)
    assert sum(len(b.reqs) for b in bs) == 10 and max(len(b.reqs) for b in bs) <= gap.BATCH
    for b in bs:
        srcs = gap.sources(b, c)
        assert sum(len(s["text"]) for s in srcs if not s["id"].startswith("REQ:")) <= gap.BATCH_CHARS + 200
        assert all("function" in s["text"] for s in srcs if s["id"].startswith("K"))          # the matching lines are kept
    assert any("…" in s["text"] for b in bs for s in gap.sources(b, c))


def test_a_number_finds_the_place_but_does_not_prove_that_code_exists():
    ev = evidence({"K1#1": "\n".join([*(f"const uploadLabel{i} = files[{i}];" for i in range(40)), "if (size > 20 * MEGABYTE) refuse(files)"]), "K2#1": "const pageSize = 20"},
                  ["Uploaded files above 20 megabyte must be refused", "Certificates expire after 20 weeks in Hindi"])
    c, m, _ = state(ev)
    assert m["R1"].parts[0].end == 41 and not m["R2"].parts


def test_only_quoted_code_counts():
    srcs = [{"id": "K1#1", "title": "a.ts", "text": "setTimeout(notify, 15 * MINUTE)"}, {"id": "K2#1", "title": "b.ts", "text": "router.get('/events')"},
            {"id": "REQ:R1", "title": "R1", "text": "Notify within 5 minutes"}]
    raw = {"id": "REQ:R1", "result": "partial", "why": "It waits 15 minutes.", "code": ["K1#1"], "quote": "setTimeout(notify, 15 * MINUTE)"}
    ok = gap.accept(raw, "REQ:R1", srcs)
    assert ok["classification"] == "partial" and ok["verified"] and ok["citations"] == ["REQ:R1", "K1#1"]
    assert gap.accept({**raw, "code": ["K2#1", "K9#9"]}, "REQ:R1", srcs)["citations"] == ["REQ:R1", "K1#1", "K2#1"]   # right code, wrong id
    made_up = gap.accept({**raw, "quote": "sendWithin(5, MINUTES)"}, "REQ:R1", srcs)
    assert made_up["classification"] == "cannot_verify" and not made_up["verified"] and made_up["evidence_quote"] == ""
    assert "90" not in gap.accept({**raw, "why": "It waits 90 minutes."}, "REQ:R1", srcs)["statement"]
    assert gap.accept({**raw, "result": "implemented", "quote": ""}, "REQ:R1", srcs)["classification"] == "cannot_verify"
    assert gap.accept({**raw, "quote": '"setTimeout(notify, 15 * MINUTE)"'}, "REQ:R1", srcs)["evidence_quote"] == "setTimeout(notify, 15 * MINUTE)"
    two = [{"id": "K1#1", "title": "a.ts", "text": "if (size > MAX) {\n  throw new Error(\"too large\")"}, srcs[2]]
    both = gap.accept({**raw, "why": "It refuses them.", "quote": '"if (size > MAX) {\\n  throw new Error(\\"too large\\")"'}, "REQ:R1", two)
    assert both["verified"] and both["evidence_quote"] in two[0]["text"]        # escaped by the model, same code
    assert gap.accept({**raw, "why": ""}, "REQ:R1", srcs)["confidence"] == "low"
    assert gap.accept(None, "REQ:R1", srcs)["classification"] == "cannot_verify"


def test_a_result_counts_until_its_requirement_or_code_changes():
    code = {"K1#1": "function notifyLearner() { sendMail() }"}
    ev = evidence(code, ["Learner must be notified by mail"])
    _, m, _ = state(ev)
    done = {"R1": {"result": {"classification": "implemented", "statement": "x", "citations": [], "evidence_quote": "", "confidence": "medium", "verified": True},
                   "basis": m["R1"].basis, "model": "m", "override": {"classification": "partial", "note": "n", "by": "a", "text": ev.requirements[0]["statement"]}}}
    item = state(ev, done)[2][0]
    assert item["classification"] == "implemented" and item["override"]
    item = state(evidence({"K1#1": code["K1#1"] + " // now with mail templates"}, ["Learner must be notified by mail"]), done)[2][0]
    assert item["classification"] == "unchecked" and item["changed"] and item["override"]     # a person's decision stays
    item = state(evidence(code, ["Learner must be notified by mail at once"]), done)[2][0]
    assert item["changed"] and not item["override"]


# ---------------------------------------------------------------- through the API

def force_end(c, run_id):
    """Steps 13 to 18 are tested elsewhere; here it only matters that they are finished."""
    with c.session_factory() as db:
        for s in db.query(StageRun).filter(StageRun.run_id == run_id, StageRun.stage_no.between(13, 18)):
            s.status = "completed"
        db.commit()


def wait(client, run_id, fid, *states):
    for _ in range(400):
        f = client.get(f"/api/runs/{run_id}/gap/progress").json()["features"].get(fid, {})
        if f.get("status") in states:
            return f
        time.sleep(0.02)
    raise AssertionError(f)


def test_gap_is_not_a_document_to_choose():
    assert "J" not in catalog.BUILTIN.codes and "J" not in catalog.BUILTIN.standard()
    assert catalog.BUILTIN.title("J") == "GAP analysis"      # older runs can hold one


def test_check_one_feature_at_the_end(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, ws = to_gate_b(client)
        start(client, run_id, 11)
        start(client, run_id, 12)
        approve(client, run_id, 12)
        base = f"/api/runs/{run_id}/gap"
        o = client.get(base).json()
        hub = next(f for f in o["features"] if "Event Hub" in f["label"])
        fid = hub["feature_id"]
        assert o["available"]           # the requirements are approved; no document has to exist

        local, online = c.router.providers["fake_local"], c.router.providers["fake_online"]
        asked = len(local.calls)
        o = client.get(base).json()
        hub = next(f for f in o["features"] if f["feature_id"] == fid)
        assert o["available"] and hub["has_code"] and hub["waiting"] > 1 and hub["status"] == "none"
        assert len(local.calls) == asked                         # looking asks no model; a person has to start it

        # the first one only, then the rest
        assert client.post(f"{base}/{fid}", json={"limit": 1}).json() == {"started": True}
        assert wait(client, run_id, fid, "done")["progress"]["done"] == 1
        assert len(local.calls) == asked + 1 and not online.calls
        after = next(f for f in client.get(base).json()["features"] if f["feature_id"] == fid)
        assert after["waiting"] == hub["waiting"] - 1 and after["checked_by_model"] == 1
        client.post(f"{base}/{fid}", json={})
        wait(client, run_id, fid, "done")
        items = client.get(f"{base}/{fid}").json()["items"]
        assert "partial" in {i["classification"] for i in items}      # the code waits 15 minutes, the requirement says 5
        assert "unchecked" not in {i["classification"] for i in items}
        assert client.post(f"{base}/{fid}", json={}).status_code == 422       # nothing left
        assert all(f["status"] == "none" for f in client.get(base).json()["features"] if f["feature_id"] != fid)

        # a person's result, and one requirement again
        rid = items[0]["requirement"].removeprefix("REQ:")
        assert client.patch(f"{base}/{fid}/{rid}", json={"classification": "implemented"}).status_code == 422
        r = client.patch(f"{base}/{fid}/{rid}", json={"classification": "implemented", "note": "Checked with the team"})
        assert r.json()["override"]["by"] == "local-user"
        asked = len(local.calls)
        assert client.post(f"{base}/{fid}", json={"requirements": [rid]}).json() == {"started": True}
        wait(client, run_id, fid, "done")
        assert len(local.calls) == asked + 1
        md = client.get(f"{base}/{fid}/report.md").text
        assert "Checked with the team" in md and rid in md

        # a run without an SDD gets none, and no step was touched
        assert client.get(f"/api/runs/{run_id}/documents").json()["documents"] == []
        assert all(s["status"] == "completed" for s in client.get(f"/api/runs/{run_id}").json()["stages"] if s["stage_no"] <= 12)
        client.put(f"/api/workspaces/{ws}/members", json={"user": "ravi", "display_name": "Ravi", "roles": ["read_only"]})
        assert client.post(f"{base}/{fid}", json={}, headers={"X-User": "ravi"}).status_code == 403


def test_a_run_with_a_gap_document_from_before_still_works(make_container):
    from app.domain.docbuild import j_sections
    from app.models import Feature
    from app.pipeline.handlers.stage13_generate import save_version
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, _ = to_gate_b(client)
        start(client, run_id, 11)
        start(client, run_id, 12)
        approve(client, run_id, 12)
        items = [{"requirement": f"REQ:{r['req_id']}", "classification": "partial", "statement": "Old result.", "citations": [f"REQ:{r['req_id']}"],
                  "evidence_quote": "", "confidence": "high", "verified": True}
                 for x in client.get(f"/api/runs/{run_id}/requirements").json()["features"] if "Event Hub" in x["feature"]["label"] for r in x["requirements"]]
        with c.session_factory() as db:
            f = db.query(Feature).filter(Feature.run_id == run_id, Feature.name.contains("Event Hub")).one()
            fid, f.documents = f.id, [*f.documents, "J"]
            sec = j_sections(items, [])
            save_version(db, run_id, fid, "J", "Event Hub: GAP analysis", {"gap": items, "open_questions": [], "provenance": "", "citation_labels": {}, "path": "x/gap-analysis.md",
                         "sections": [{"key": k, "title": k, "blocks": b} for k, b in sec.items()]}, ["m"], "old")
            db.commit()
        st = start(client, run_id, 13)
        assert st["status"] == "completed" and st["output"]["kept"] == 1, st
        docs = {d["code"]: d["id"] for d in client.get(f"/api/runs/{run_id}/documents").json()["documents"] if d["feature_id"] == fid}
        assert "Partly implemented" in client.get(f"/api/runs/{run_id}/documents/{docs['H']}").json()["markdown"]
        assert client.post(f"/api/runs/{run_id}/regenerate", json={"items": [{"feature_id": fid, "code": "J"}]}).status_code == 422
        st = start(client, run_id, 14)
        assert st["status"] == "completed", st.get("output")


def test_two_features_take_turns_stop_and_failure(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, _ = to_gate_b(client)
        start(client, run_id, 11)
        start(client, run_id, 12)
        approve(client, run_id, 12)
        force_end(c, run_id)
        base = f"/api/runs/{run_id}/gap"
        ids = [f["feature_id"] for f in client.get(base).json()["features"] if f["has_code"] and f["waiting"]]
        local = c.router.providers["fake_local"]
        real, now, most = local.complete, 0, 0

        async def slow(model, req, on_tokens=None):
            nonlocal now, most
            now += 1
            most = max(most, now)
            try:
                await asyncio.sleep(0.05)
                return await real(model, req, on_tokens)
            finally:
                now -= 1
        local.complete = slow
        for fid in ids:
            client.post(f"{base}/{fid}", json={})
        assert client.post(f"{base}/{ids[0]}", json={}).status_code == 409
        for fid in ids:
            wait(client, run_id, fid, "done")
        assert most == 2                                  # two features at the same time, not more

        async def hang(*a, **k):
            await asyncio.sleep(60)
        local.complete = hang
        rid = client.get(f"{base}/{ids[0]}").json()["items"][0]["requirement"].removeprefix("REQ:")
        before = client.get(f"{base}/{ids[0]}").json()["items"]
        client.post(f"{base}/{ids[0]}", json={"requirements": [rid]})
        assert client.post(f"{base}/{ids[0]}/stop").json()["status"] == "stopped"
        assert client.get(f"{base}/{ids[0]}").json()["items"] == before          # what was found is kept

        async def down(*a, **k):
            from app.llm.providers.base import ProviderError
            raise ProviderError("model is down")
        local.complete = c.router.providers["fake_online"].complete = down
        client.post(f"{base}/{ids[0]}", json={"requirements": [rid]})
        assert wait(client, run_id, ids[0], "failed")["error"]
        with c.session_factory() as db:      # a server stop during a check
            db.query(GapCheck).filter_by(feature_id=ids[0]).one().status = "running"
            from app.pipeline.engine import recover_interrupted
            recover_interrupted(db)
            assert db.query(GapCheck).filter_by(feature_id=ids[0]).one().status == "stopped"


def test_prompt_reply_shape(make_container):
    t = make_container().prompts.get(gap.PROMPT)
    item = {"id": "REQ:R1", "result": "not_found", "why": "Nothing relates to it.", "code": [], "quote": ""}
    assert check_output(json.dumps({"items": [item]}), t, {"REQ:R1"}, {"REQ:R1": "x"})[1].ok


def test_migration_takes_gap_out_of_chosen_documents(tmp_path):
    from alembic import command
    from app.db import make_engine
    from app.migrate import alembic_config, upgrade_to_head
    path = tmp_path / "old.db"
    engine = make_engine(f"sqlite:///{path}")
    cfg = alembic_config(engine)
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0010")
    db = sqlite3.connect(path)

    def add(table, **values):      # every other required column gets a filler
        for _, name, kind, required, default, _ in db.execute(f"PRAGMA table_info({table})").fetchall():
            if required and default is None and name not in values:
                values[name] = "[]" if kind == "JSON" else "2025-01-01" if "DATE" in kind else 0 if kind in ("INTEGER", "BOOLEAN") else "x"
        db.execute(f"INSERT INTO {table} ({','.join(values)}) VALUES ({','.join('?' * len(values))})", list(values.values()))

    add("features", id="new", run_id="r", documents='["A", "C", "J"]')
    add("features", id="old", run_id="r", documents='["A", "J"]')
    add("document_versions", id="v", run_id="r", feature_id="old", code="J")
    db.commit()
    upgrade_to_head(engine)
    got = {k: json.loads(v) for k, v in db.execute("SELECT id, documents FROM features")}
    assert got == {"new": ["A", "C"], "old": ["A", "J"]}         # a written GAP document is kept


# ---------------------------------------------------------------- chosen repositories and the SDD

def with_documents(client, c):
    run_id, ws = to_gate_b(client)
    for n in (11, 12):
        start(client, run_id, n)
    approve(client, run_id, 12)
    assert start(client, run_id, 13)["status"] == "completed"
    with c.session_factory() as db:
        from app.models import DocumentVersion
        db.query(DocumentVersion).filter_by(run_id=run_id).update({"status": "approved"})
        db.commit()
    force_end(c, run_id)
    repos = {r["full_name"].split("/")[1]: r["id"] for r in client.get(f"/api/workspaces/{ws}/repositories").json()}
    hub = next(f for f in client.get(f"/api/runs/{run_id}/gap").json()["features"] if "Event Hub" in f["label"])
    return run_id, ws, repos, hub


def sdd(client, run_id, fid):
    d = next(d for d in client.get(f"/api/runs/{run_id}/documents").json()["documents"] if d["feature_id"] == fid and d["code"] == "H")
    return client.get(f"/api/runs/{run_id}/documents/{d['id']}").json()


def test_choose_repository_and_branch_and_the_sdd_shows_the_result(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, ws, repos, hub = with_documents(client, c)
        base, fid = f"/api/runs/{run_id}/gap", hub["feature_id"]
        assert {r["branch"] for r in hub["repositories"]} == {"develop"} and len(hub["repositories"]) == 2       # offered: what step 6 used
        assert hub["sdd"]["version"] == 1 and not hub["sdd"]["implementation"]
        before = sdd(client, run_id, fid)
        assert "| Implementation |" not in before["markdown"]
        tips = client.get(f"{base}/{fid}/branches").json()["repositories"]
        assert tips[repos["event-service"]]["branch"] and tips[repos["event-service"]]["candidates"]

        one = [{"id": repos["event-service"], "branch": "main"}]
        assert client.post(f"{base}/{fid}", json={"repositories": [{"id": repos["event-service"], "branch": "nope"}]}).status_code == 422
        assert client.post(f"{base}/{fid}", json={"repositories": [{"id": "x", "branch": "main"}]}).status_code == 404
        assert client.post(f"{base}/{fid}", json={"repositories": one * 2}).status_code == 422

        # words only: no model is asked, the column is there
        asked = len(c.router.providers["fake_local"].calls)
        assert client.post(f"{base}/{fid}", json={"repositories": one, "limit": 0}).status_code == 202
        wait(client, run_id, fid, "done")
        assert len(c.router.providers["fake_local"].calls) == asked
        f = next(x for x in client.get(base).json()["features"] if x["feature_id"] == fid)
        assert [(r["repo"], r["branch"]) for r in f["code_from"]] == [("mock-org/event-service", "main")] and f["code_from"][0]["sha"]
        assert f["sdd"]["version"] == 2 and f["sdd"]["implementation"] and f["sdd"]["status"] == "draft"
        assert "Only words were compared" in sdd(client, run_id, fid)["markdown"]

        # with the model: the same draft is updated
        client.post(f"{base}/{fid}", json={"repositories": one})
        wait(client, run_id, fid, "done")
        d = sdd(client, run_id, fid)
        assert d["version"] == 2 and d["created_by"] == "GAP analysis" and not [i for i in d["issues"] if i["check"] == "citations"]
        md = d["markdown"]
        assert "| Requirement | Statement | Implementation | Code evidence | Sources |" in md
        assert "mock-org/event-service (branch main, commit " in md and "Partly implemented" in md and " lines 1-" in md
        items = client.get(f"{base}/{fid}").json()["items"]
        cited = [x for i in items for x in i["citations"] if not x.startswith("REQ:")]
        assert cited and all(x.startswith("G") for x in cited)                 # only the chosen code
        s = client.get(f"/api/runs/{run_id}/snippets/{cited[0].replace('#', '%23')}").json()
        assert "event-service" in s["document"] and s["text"]
        old = next(h for h in d["history"] if h["version"] == 1)
        assert old["status"] == "approved"
        client.put(f"/api/projects/{ws}/site/versions", json={"mode": "latest"})      # follow the newest version
        page = lambda **q: next(d["version"] for f in client.get(f"/api/projects/{ws}/site", params=q).json()["features"] if "Event Hub" in f["name"]  # noqa: E731
                                for d in f["documents"] if d["code"] == "H")
        assert page(approved=True) == 1 and page() == 2          # the docs site keeps the approved one
        assert before["markdown"].split("## Requirement traceability")[0] == md.split("## Requirement traceability")[0]
        assert "mock-org/event-service (branch main" in client.get(f"{base}/{fid}/report.md").text

        # a person's result changes the SDD as well
        rid = next(i for i in items if i["classification"] == "partial")["requirement"].removeprefix("REQ:")
        client.patch(f"{base}/{fid}/{rid}", json={"classification": "cannot_verify", "note": "Ask the team"})
        row = next(ln for ln in sdd(client, run_id, fid)["markdown"].splitlines() if ln.startswith(f"| {rid} |"))
        assert "Cannot verify from code" in row

        # the approved sources are unchanged: step 11's code is still what the other documents use
        docs = next(x for x in client.get(f"/api/runs/{run_id}/extracted").json()["features"] if x["feature"]["id"] == fid)["documents"]
        assert not any(x["code"].startswith("G") for x in docs)

        # nothing found: the earlier results stay, and the message says where the app looked
        client.post(f"{base}/{fid}", json={"repositories": [{"id": repos["igot-portal"], "branch": "develop"}], "words": ["zebra"]})
        e = wait(client, run_id, fid, "failed")["error"]
        assert "mock-org/igot-portal (develop)" in e and "zebra" in e
        assert len(client.get(f"{base}/{fid}").json()["items"]) == len(items)


def test_approve_the_updated_sdd_and_regenerate_it(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, ws, repos, hub = with_documents(client, c)
        base, fid = f"/api/runs/{run_id}/gap", hub["feature_id"]
        client.post(f"{base}/{fid}", json={"repositories": [{"id": repos["event-service"], "branch": "develop"}], "limit": 2})
        wait(client, run_id, fid, "done")
        assert "Not checked" in sdd(client, run_id, fid)["markdown"]
        # a person edits the draft in step 15; later results go into that text
        assert client.post(f"/api/runs/{run_id}/stages/15/reopen").status_code == 200
        assert start(client, run_id, 15)["status"] == "awaiting_review"
        d = sdd(client, run_id, fid)
        text = d["markdown"].replace("## Requirement traceability", "My own sentence.\n\n## Requirement traceability")
        assert client.put(f"/api/runs/{run_id}/documents/{d['id']}/markdown", json={"markdown": text}).status_code == 200
        assert client.get(base).json()["available"]                         # step 18 is only waiting to run again
        client.post(f"{base}/{fid}", json={})
        wait(client, run_id, fid, "done")
        e = sdd(client, run_id, fid)
        assert e["version"] == d["version"] + 2 and "My own sentence." in e["markdown"] and "| Not checked |" not in e["markdown"]
        assert e["markdown"].count("| Requirement | Statement |") == 1 and e["markdown"].count("The Implementation column compares") == 1
        # written again by step 13: the column stays
        client.post(f"/api/runs/{run_id}/regenerate", json={"items": [{"feature_id": fid, "code": "H"}]})
        from tests.test_stage1_api import wait_for
        assert wait_for(client, run_id, 13, timeout=60)["status"] == "completed"
        md = sdd(client, run_id, fid)["markdown"]
        assert "| Implementation | Code evidence |" in md and "The Implementation column compares" in md and " lines 1-" in md


def test_update_with_chosen_code_keeps_results_of_unchanged_code(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, ws, repos, hub = with_documents(client, c)
        base, fid = f"/api/runs/{run_id}/gap", hub["feature_id"]
        svc = {"id": repos["event-service"], "branch": "develop"}
        client.post(f"{base}/{fid}", json={"repositories": [svc]})
        wait(client, run_id, fid, "done")
        asked = len(c.router.providers["fake_local"].calls)
        client.post(f"{base}/{fid}", json={"repositories": [svc]})          # the same commit: nothing to read or ask
        wait(client, run_id, fid, "done")
        assert len(c.router.providers["fake_local"].calls) == asked
        client.delete(f"/api/workspaces/{ws}")
