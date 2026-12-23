"""A document's open questions appear under one heading."""
from app.domain.docbuild import render


def sec(key, title, *blocks):
    return {"key": key, "title": title, "blocks": list(blocks)}


def test_open_questions_join_the_section_of_that_name():
    content = {"sections": [sec("intro", "Introduction", {"type": "para", "text": "Hello."}),
                            sec("questions", "Open questions", {"type": "bullet", "text": "Who approves?"})],
               "open_questions": ["Who approves?", "How long is the window?"]}
    md = render("SRS", content)
    assert md.count("## Open questions") == 1
    assert md.count("Who approves?") == 1 and "- How long is the window?" in md


def test_none_gives_way_to_questions_and_a_document_without_the_section_keeps_its_own():
    md = render("SRS", {"sections": [sec("questions", "Open questions", {"type": "para", "text": "None."})], "open_questions": ["Which roles?"]})
    assert md.count("## Open questions") == 1 and "None." not in md and "- Which roles?" in md
    md = render("Guide", {"sections": [sec("intro", "Introduction", {"type": "para", "text": "Hi."})], "open_questions": ["Which roles?"]})
    assert md.count("## Open questions") == 1 and "- Which roles?" in md
    md = render("Guide", {"sections": [sec("questions", "Open questions", {"type": "para", "text": "None."})]})
    assert "None." in md
