"""Which evidence goes with a request: about this feature first, the most fitting first, short for a local model."""
from types import SimpleNamespace

from app.domain.evidence import Evidence, Item, pick
from app.pipeline.handlers.stage13_generate import GROUP, Generator


def item(iid, text, pool="SNIP", title="", **meta):
    return Item(iid, pool, title or iid, text, iid, meta=meta)


def evidence(*items, name="AI Tutor"):
    return Evidence({"name": name}, {i.id: i for i in items}, [], None)


def ids(picked):
    return [p["id"] for p in picked]


def test_a_rare_word_counts_more_than_a_long_text():
    ev = evidence(item("D1#1", "The platform shows the user a page for the user of the platform. " * 8), item("D2#1", "Dashboards show the weekly export of questions."),
                  item("D3#1", "The platform has a page."))
    assert ids(pick(ev, ["SNIP"], "Dashboards and reporting: which platform data a user may export", 120)) == ["D2#1"]


def test_documents_of_another_feature_come_last_but_stay_usable():
    ours = item("D1#1", "The AI-Tutor answers questions about access to a lesson."), item("D1#2", "Access depends on the organisation of the learner.")
    other = item("D2#1", "Access control of a learning pathway: access by role, access by organisation, access by group.")
    reqs = item("REQ:1", "Access is checked for each question.", "REQ", req={"citations": ["D1#2"]}), item("REQ:2", "Access control, access rules and access groups.", "REQ", req={"citations": ["D2#1"]})
    ev = evidence(*ours, other, *reqs)
    got = ids(pick(ev, ["REQ", "SNIP"], "Access control", 260))
    assert "D1#1" in got and "REQ:1" in got and "D2#1" not in got and "REQ:2" not in got
    assert len(pick(ev, ["REQ", "SNIP"], "Access control", 5000)) == 5
    unnamed = Evidence({"name": "Something else"}, ev.items, [], None)      # no document names it: only the fit counts
    assert "D2#1" in ids(pick(unnamed, ["SNIP"], "Access control", 130))


def test_empty_and_repeated_texts_are_not_sent():
    ev = evidence(item("D1#1", "none"), item("D2#1", "The AI Tutor is opened from the player."), item("D3#1", "The AI  Tutor is opened from the player."))
    assert ids(pick(ev, ["SNIP"], "player", 5000)) == ["D2#1"]


def test_a_local_model_gets_short_evidence_for_each_group():
    ev = evidence(*(item(f"D{n}#1", f"The AI Tutor has topic{n} and more about topic{n}. " * 10) for n in range(60)))
    secs = [{"title": f"Topic{n}", "guidance": "", "pools": ["SNIP"]} for n in range(GROUP + 2)]
    gen = object.__new__(Generator)
    gen.c = SimpleNamespace(settings=SimpleNamespace(document_source_chars=4000))
    local, online = (SimpleNamespace(locality=x, source_chars=None, whole_document=False) for x in ("local", "online"))
    parts = gen.groups(ev, secs, local)
    assert len(parts) == len(secs) and parts[0] is parts[GROUP - 1] and parts[GROUP] is not parts[0]
    assert all(sum(len(s["text"]) for s in p) <= 2000 for p in parts)
    assert {f"D{n}#1" for n in (GROUP, GROUP + 1)} <= set(ids(parts[GROUP]))
    alone = gen.groups(ev, secs, online)
    assert all(f"D{n}#1" in ids(p) for n, p in enumerate(alone)) and alone[0] is not alone[1]


def test_a_conflict_decided_at_gate_b_overrules_the_sources():
    """The sources say 5 and 15 minutes; Gate B kept 5. The writer must be told, or it reports both values."""
    from app.domain.evidence import add_decisions
    rows = [SimpleNamespace(req_id="FR-003", statement="Notify within 5 minutes.", citations=["D1#2", "D6#4"]),
            SimpleNamespace(req_id="FR-004", statement="Notify within 15 minutes.", citations=["D1#2", "D6#6"])]
    db = SimpleNamespace(scalars=lambda q: rows)
    items = {i.id: i for i in (item("REQ:FR-003", "Notify within 5 minutes.", "REQ"), item("D1#2", "Notify in 5 minutes."),
                               item("D6#4", "Five minutes."), item("D6#6", "Analytics: notifications go out within 15 minutes."))}
    before = {k: v.text for k, v in items.items()}
    rf = {"conflicts": [{"requirements": ["FR-003", "FR-004"], "resolution": "prefer", "prefer": "FR-003"}]}
    add_decisions(db, items, "f1", rf)
    assert "Decided at Gate B" in items["REQ:FR-003"].text and "FR-004" in items["REQ:FR-003"].text
    assert "Overruled at Gate B" in items["D6#6"].text and "FR-003" in items["D6#6"].text
    assert items["D1#2"].text == before["D1#2"] and items["D6#4"].text == before["D6#4"]     # they back the kept one too
    for undecided in ({"resolution": "keep_all"}, {"resolution": "open_question"}, {"resolution": None}):
        fresh = {k: Item(k, v.pool, v.title, before[k], v.label) for k, v in items.items()}
        add_decisions(db, fresh, "f1", {"conflicts": [{"requirements": ["FR-003", "FR-004"], **undecided}]})
        assert {k: v.text for k, v in fresh.items()} == before
