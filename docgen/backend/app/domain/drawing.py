"""Diagrams that a model describes and this module draws.

The model never writes Mermaid. It returns nodes and edges, and every edge cites the evidence that shows it, so an edge is
checked like a sentence. The code below turns them into Mermaid with one look for all diagrams. (Diagrams built directly from
code, without a model, are in app/domain/diagrams.py.)
"""
from __future__ import annotations

import re

NODE_TYPES = ["person", "screen", "service", "module", "data", "external", "action", "decision", "state", "start", "end"]
MAX_NODES, MAX_EDGES = 18, 24

# what is asked of the model for each kind of diagram
KINDS: dict[str, str] = {
    "architecture": "An architecture diagram. Nodes: the people (person), screens or apps (screen), services (service), stores (data) and outside systems "
                    "(external) that take part. Edges: who calls or uses whom, and for what. 5 to 14 nodes.",
    "usecase": "A use case diagram. Nodes: each role (person) and each thing a role can do with the feature (action, starting with a verb). Edges: from a role "
               "to what it can do. 1 to 5 roles, 4 to 12 actions.",
    "process": "A process diagram from the first action to the result. Nodes: one start, the steps (action), the questions that split the way (decision, ending "
               "with a question mark) and the ends (end). Edges leaving a decision say the answer, such as yes or no. 6 to 16 nodes.",
    "sequence": "A sequence diagram of the most important interaction. Nodes: the 3 to 6 participants (person, screen, service, data or external). Edges: the "
                "messages between them, in the order they are sent, with the answer as its own edge. 5 to 16 edges.",
    "modules": "A module diagram of the code. Nodes: files, classes or components (module), stores (data) and services they call (service or external), named as "
               "in the code. Edges: which one uses which, and for what. 4 to 16 nodes.",
    "state": "A state diagram. Nodes: the states the main object can be in (state), one start and, if there is one, the end. Edges: what causes the change "
             "from one state to the next. 3 to 10 states.",
}


def _item(kinds: list[str]) -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["kind", "statement", "citations", "confidence"], "properties": {
        "kind": {"type": "string", "enum": kinds}, "statement": {"type": "string", "minLength": 3},
        "citations": {"type": "array", "items": {"type": "string"}}, "confidence": {"type": "string", "enum": ["high", "medium", "low", "none"]}}}


PARAGRAPHS = {"type": "array", "maxItems": 16, "items": _item(["paragraph", "bullet", "step"])}
_GRAPH = {
    "nodes": {"type": "array", "maxItems": MAX_NODES, "items": {"type": "object", "additionalProperties": False, "required": ["id", "label", "type"], "properties": {
        "id": {"type": "string", "minLength": 1, "maxLength": 40}, "label": {"type": "string", "minLength": 1, "maxLength": 80},
        "type": {"type": "string", "enum": NODE_TYPES}}}},
    "edges": {"type": "array", "maxItems": MAX_EDGES, "items": {"type": "object", "additionalProperties": False, "required": ["from", "to", "statement", "citations"],
        "properties": {"from": {"type": "string"}, "to": {"type": "string"}, "statement": {"type": "string", "minLength": 1, "maxLength": 120},
                       "citations": {"type": "array", "items": {"type": "string"}}}}},
}
_QUESTIONS = {"type": "array", "items": {"type": "string"}}


def diagram_schema() -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["nodes", "edges", "paragraphs", "open_questions"],
            "properties": {**_GRAPH, "paragraphs": PARAGRAPHS, "open_questions": _QUESTIONS}}


def _rows(n: int | None = None) -> dict:
    return {"type": "array", "maxItems": 30, "items": {"type": "object", "additionalProperties": False, "required": ["cells", "citations"], "properties": {
        "cells": {"type": "array", "items": {"type": "string", "maxLength": 500}, **({"minItems": n, "maxItems": n} if n else {"minItems": 2, "maxItems": 10})},
        "citations": {"type": "array", "items": {"type": "string"}}}}}


def table_schema(columns: int) -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["rows", "paragraphs", "open_questions"],
            "properties": {"rows": _rows(columns), "paragraphs": PARAGRAPHS, "open_questions": _QUESTIONS}}


def whole_schema(keys: list[str]) -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["sections", "open_questions"], "properties": {
        "sections": {"type": "array", "minItems": len(keys), "maxItems": len(keys), "items": {
            "type": "object", "additionalProperties": False, "required": ["key", "paragraphs"],
            "properties": {"key": {"type": "string", "enum": keys}, "paragraphs": PARAGRAPHS, "rows": _rows(), **_GRAPH}}},
        "open_questions": _QUESTIONS}}


# ------------------------------------------------------------------ drawing

def _text(s: str, width: int = 26) -> str:
    """Safe inside a quoted Mermaid label, with line breaks so boxes stay narrow."""
    words, lines = re.sub(r"\s+", " ", re.sub(r"[`<>{}\[\]|\\]", " ", s)).strip().replace('"', "'").replace("#", "no. ").split(" "), [""]
    for w in words:
        if lines[-1] and len(lines[-1]) + len(w) + 1 > width:
            lines.append("")
        lines[-1] = f"{lines[-1]} {w}".strip()
    return "<br/>".join(lines)


def _line(s: str) -> str:
    """Safe in a message of a sequence or state diagram, where ; and : have a meaning."""
    return re.sub(r"\s+", " ", re.sub(r'[`<>{}\[\]|\\"#;:]', " ", s)).strip() or "-"


_SHAPE = {"person": ('(["', '"])'), "screen": ('("', '")'), "service": ('["', '"]'), "module": ('["', '"]'), "data": ('[("', '")]'),
          "external": ('[["', '"]]'), "action": ('("', '")'), "decision": ('{"', '"}'), "state": ('("', '")'), "start": ('(["', '"])'), "end": ('(["', '"])')}
_STYLE = {"person": "fill:#fff4d6,stroke:#b7791f,color:#3d2c05", "screen": "fill:#e3edff,stroke:#2f5fb3,color:#10264d",
          "service": "fill:#e2f5ec,stroke:#1e7f5c,color:#0b3325", "module": "fill:#e2f5ec,stroke:#1e7f5c,color:#0b3325",
          "data": "fill:#efe6fb,stroke:#6b46a8,color:#2a1748", "external": "fill:#f1f2f5,stroke:#5b6475,color:#1f2633,stroke-dasharray:4 3",
          "action": "fill:#e3edff,stroke:#2f5fb3,color:#10264d", "decision": "fill:#fff4d6,stroke:#b7791f,color:#3d2c05",
          "state": "fill:#e2f5ec,stroke:#1e7f5c,color:#0b3325", "start": "fill:#25346a,stroke:#25346a,color:#ffffff", "end": "fill:#25346a,stroke:#25346a,color:#ffffff"}
_GROUPS = [("people", "Users", ("person",)), ("screens", "What users see", ("screen",)), ("services", "Services", ("service", "module")),
           ("stores", "Stored data", ("data",)), ("outside", "Outside systems", ("external",))]


def clean(graph: dict) -> tuple[list[dict], list[dict]]:
    """Nodes with their own safe ids, only those that an edge uses; edges only between nodes that exist."""
    nodes: dict[str, dict] = {}
    for n in graph.get("nodes") or []:
        nodes.setdefault(n["id"], {**n, "nid": f"n{len(nodes) + 1}"})
    seen, edges = set(), []
    for e in graph.get("edges") or []:
        key = (e["from"], e["to"], e["statement"].lower())
        if e["from"] in nodes and e["to"] in nodes and key not in seen and e["statement"].strip() != "UNKNOWN":
            seen.add(key)
            edges.append({**e, "a": nodes[e["from"]]["nid"], "b": nodes[e["to"]]["nid"]})
    used = {x for e in edges for x in (e["from"], e["to"])}
    return [n for i, n in nodes.items() if i in used], edges


def mermaid(kind: str, graph: dict) -> str | None:
    """None when there is too little to draw. Classes start with k- because a bare `end` closes a block in Mermaid."""
    nodes, edges = clean(graph)
    if len(edges) < 2:
        return None
    if kind == "sequence":
        out = ["sequenceDiagram", "  autonumber"]
        out += [f"  {'actor' if n['type'] == 'person' else 'participant'} {n['nid']} as {_line(n['label'])}" for n in nodes]
        answer = {(e["b"], e["a"]) for e in edges}
        sent: set[tuple[str, str]] = set()
        for e in edges:
            back = (e["a"], e["b"]) in answer and (e["b"], e["a"]) in sent and (e["a"], e["b"]) not in sent
            out.append(f"  {e['a']}{'-->>' if back else '->>'}{e['b']}: {_line(e['statement'])}")
            sent.add((e["a"], e["b"]))
        return "\n".join(out)
    if kind == "state":
        ends = {n["nid"] for n in nodes if n["type"] in ("start", "end")}
        out = ["stateDiagram-v2", "  direction TB", *(f'  state "{_line(n["label"])}" as {n["nid"]}' for n in nodes if n["nid"] not in ends)]
        return "\n".join([*out, *(f"  {'[*]' if e['a'] in ends else e['a']} --> {'[*]' if e['b'] in ends else e['b']}: {_line(e['statement'])}" for e in edges)])
    out = [f"flowchart {'LR' if kind in ('usecase', 'modules') else 'TB'}"]
    draw = lambda n: f"{n['nid']}{_SHAPE[n['type']][0]}{_text(n['label'])}{_SHAPE[n['type']][1]}:::k-{n['type']}"  # noqa: E731
    if kind == "architecture":
        for gid, title, types in _GROUPS:
            if mine := [n for n in nodes if n["type"] in types]:
                out += [f'  subgraph {gid}["{title}"]', *(f"    {draw(n)}" for n in mine), "  end"]
        listed = {t for _, _, ts in _GROUPS for t in ts}
        out += [f"  {draw(n)}" for n in nodes if n["type"] not in listed]
    else:
        out += [f"  {draw(n)}" for n in nodes]
    label = lambda e: "" if kind == "usecase" else f'|"{_text(e["statement"], 22)}"|'  # noqa: E731
    out += [f"  {e['a']} -->{label(e)} {e['b']}" for e in edges]
    return "\n".join([*out, *(f"  classDef k-{t} {_STYLE[t]}" for t in dict.fromkeys(n["type"] for n in nodes))])


def edge_citations(graph: dict) -> list[str]:
    return list(dict.fromkeys(c for e in clean(graph)[1] for c in e["citations"]))
