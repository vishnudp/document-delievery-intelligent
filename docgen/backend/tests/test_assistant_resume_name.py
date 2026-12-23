"""A reply to "Which project do you mean?" takes up the question, also when the project's name holds a word of another capability."""
from __future__ import annotations

from tests.test_assistant import chat, say, world  # noqa: F401


def test_choosing_a_project_whose_name_has_data_in_it_keeps_the_question(world):  # noqa: F811
    dora = world.u["dora"]
    m = chat(dora, "what is latest sprint ongoing?")
    assert m["outcome"] == "clarify", m["text"]
    names = [x["label"] for x in m["data"]["choices"]]
    a = say(dora, m["cid"], names[0])
    assert a["intent"] == m["intent"], (m["intent"], a["intent"], a["text"])



def _stream(client, cid, text):
    import json
    r = client.post(f"/api/assistant/conversations/{cid}/messages/stream", json={"text": text, "page": {}})
    assert r.status_code == 200, r.text
    done = [b for b in r.text.split("\n\n") if b.startswith("event: done")]
    assert done, r.text[-500:]
    return json.loads(done[0].split("data: ", 1)[1])


def test_the_popup_route_keeps_the_question_too(world):  # noqa: F811
    """The popup asks through .../messages/stream. Its memory of the conversation must be saved as well."""
    dora = world.u["dora"]
    cid = dora.post("/api/assistant/conversations", json={}).json()["id"]
    m = _stream(dora, cid, "what is latest sprint ongoing?")
    assert m["outcome"] == "clarify", m["text"]
    a = _stream(dora, cid, m["data"]["choices"][0]["label"])
    assert a["intent"] == m["intent"] and a["outcome"] == "answered", (a["intent"], a["text"])
