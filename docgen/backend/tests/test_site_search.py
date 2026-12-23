"""The search of the docs site: filler words left out, plurals, words matched at their start, best sections first."""
from app.api.site import need, score, snippet, terms


def test_terms_leave_out_filler_words_and_plurals():
    assert terms("How to login in AI Tutor?") == ["login", "ai", "tutor"]
    assert terms("assessments") == ["assessment"]
    assert terms("the") == ["the"]          # only filler words: keep them
    assert terms("access") == ["access"]    # -ss is not a plural


def test_most_words_are_needed_when_there_are_several():
    assert [need(["a"] * n) for n in (1, 2, 3, 4, 6)] == [1, 2, 2, 3, 4]


def test_words_match_at_their_start_only():
    assert score(["ai"], "", "maintain the portal") == (0, 0)
    assert score(["ai", "login"], "ai tutor", "logins are checked") == (2, 1)


def test_the_snippet_skips_the_generated_line():
    lines = ["_Generated from approved source baseline 49f9.", "Learners sign in with the portal login."]
    assert snippet(lines, ["login"]).endswith("portal login.")
    assert snippet(lines[:1], ["login"]) == ""
