import json

from app.prompts.guard import check_output
from app.prompts.registry import PromptRegistry
from app.config import Settings

reg = PromptRegistry(Settings().prompts_dir)
T = reg.get("system.model_readiness_probe")
IDS = {"S1"}


def answer(statement, citations, confidence="high"):
    return json.dumps({"answers": [{"question_id": "q", "statement": statement, "citations": citations,
                                    "confidence": confidence}], "open_questions": []})


def test_valid_grounded_output_passes():
    data, rep = check_output(answer("Released in Q7", ["S1"]), T, IDS)
    assert rep.ok and data["answers"][0]["citations"] == ["S1"]


def test_fenced_json_is_extracted():
    _, rep = check_output("```json\n" + answer("Released in Q7", ["S1"]) + "\n```", T, IDS)
    assert rep.ok


def test_invented_citation_is_rejected():
    _, rep = check_output(answer("Uses Cassandra", ["S9"]), T, IDS)
    assert not rep.ok and "S9" in rep.invalid_citations


def test_uncited_statement_is_rejected():
    _, rep = check_output(answer("Uses Cassandra", []), T, IDS)
    assert not rep.ok and rep.uncited_statements == 1


def test_unknown_must_not_cite():
    _, rep = check_output(answer("UNKNOWN", ["S1"], "none"), T, IDS)
    assert not rep.ok


def test_unknown_without_citation_passes():
    _, rep = check_output(answer("UNKNOWN", [], "none"), T, IDS)
    assert rep.ok and rep.unknown_statements == 1


def test_schema_violation_and_non_json():
    _, rep = check_output(json.dumps({"answers": "nope"}), T, IDS)
    assert not rep.ok and any(e.startswith("schema") for e in rep.errors)
    _, rep2 = check_output("I think the answer is Q7", T, IDS)
    assert not rep2.ok
