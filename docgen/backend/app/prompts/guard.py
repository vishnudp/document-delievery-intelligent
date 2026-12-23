"""Output guard: the anti-hallucination gate every model response passes before anything is stored.

Checks, in order:
1. The reply contains a single parseable JSON object.
2. The object validates against the template's output_schema.
3. Every `citations` entry refers to a source id that was actually supplied.
4. Every `statement` that is not UNKNOWN has at least one citation.
5. UNKNOWN statements carry no citations and confidence "none".

A failing reply is sent back to the model with the exact errors (repair loop). If it still fails, the
call fails; nothing unverified is persisted.
"""
from __future__ import annotations

import json
import re
from typing import Any

from jsonschema import Draft202012Validator
from pydantic import BaseModel, Field

from app.prompts.registry import PromptTemplate

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


class GuardReport(BaseModel):
    ok: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    statements: int = 0
    unknown_statements: int = 0
    uncited_statements: int = 0
    invalid_citations: list[str] = Field(default_factory=list)


def extract_json(text: str) -> Any:
    cleaned = _FENCE.sub("", text.strip()).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise
        return json.loads(cleaned[start:end + 1])


def _walk(node: Any, path: str = "$"):
    if isinstance(node, dict):
        yield path, node
        for k, v in node.items():
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, f"{path}[{i}]")


def _norm(t: str) -> str:
    t = t.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", t).strip().strip(".,;:\"'").casefold()


_LITERAL = re.compile(r"(?<![\w/.])(/[a-z0-9_{}:.-]+(?:/[a-z0-9_{}:.-]+)+)|(?<![\w.])(\d+(?:\.\d+)?)(?![\w])", re.I)


def said(obj: dict) -> str | None:
    """What an item of the answer claims: a sentence, or the cells of a table row."""
    if isinstance(obj.get("statement"), str):
        return obj["statement"]
    if isinstance(obj.get("cells"), list):
        return " | ".join(str(c) for c in obj["cells"])
    return None


def literals(statement: str) -> list[str]:
    """Numbers and URL paths: the details a model is most likely to make up."""
    out = []
    for m in _LITERAL.finditer(statement):
        lit = m.group(1) or m.group(2)
        if m.group(2) and len(lit) == 1 and lit in "0123456789" and statement[max(0, m.start() - 5):m.start()].lower().endswith(("step ", "page ")):
            continue
        out.append(lit)
    return list(dict.fromkeys(out))


def check_output(text: str, template: PromptTemplate, source_ids: set[str],
                 source_texts: dict[str, str] | None = None, source_titles: dict[str, str] | None = None) -> tuple[Any | None, GuardReport]:
    """`source_titles`: a number or a Jira key may also come from the title of the cited source."""
    titles = source_titles or {}
    try:
        data = extract_json(text)
    except (json.JSONDecodeError, ValueError) as e:
        return None, GuardReport(ok=False, errors=[f"reply is not valid JSON: {e}"])

    report = GuardReport(ok=True)
    validator = Draft202012Validator(template.output_schema)
    for err in sorted(validator.iter_errors(data), key=lambda e: list(e.path)):
        loc = "$" + "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in err.path)
        report.errors.append(f"schema: {loc}: {err.message}")

    unknown = template.grounding.unknown_token
    for path, obj in _walk(data):
        if "citations" in obj and isinstance(obj["citations"], list):
            for cid in obj["citations"]:
                if cid not in source_ids:
                    report.invalid_citations.append(str(cid))
                    report.errors.append(f"{path}: citation '{cid}' is not one of the supplied source ids")
        if "statement" in obj and isinstance(obj["statement"], str):
            report.statements += 1
            cites = obj.get("citations") or []
            if obj["statement"].strip() == unknown:
                report.unknown_statements += 1
                if cites:
                    report.errors.append(f"{path}: UNKNOWN statement must not carry citations")
                if obj.get("confidence") not in (None, "none"):
                    report.errors.append(f"{path}: UNKNOWN statement must have confidence 'none'")
            elif template.grounding.require_citations and not cites:
                report.uncited_statements += 1
                report.errors.append(f"{path}: statement has no citation; cite a source id or answer {unknown}")
            elif obj.get("confidence") == "low":
                report.warnings.append(f"{path}: low-confidence statement, flag for human review")
        if "cells" in obj and template.grounding.require_citations:
            report.statements += 1
            if not obj.get("citations"):
                report.uncited_statements += 1
                report.errors.append(f"{path}: this row has no citation; cite a source id or leave the row out")
        claim = said(obj)
        if template.grounding.check_literals and source_texts is not None and claim is not None and claim.strip() != unknown:
            cited = " ".join(f"{titles.get(c, '')} {source_texts.get(c, '')}" for c in (obj.get("citations") or []))
            cited_norm = _norm(cited)
            for lit in literals(claim):
                if _norm(lit) not in cited_norm:
                    report.errors.append(f"{path}: '{lit}' does not appear in the cited sources "
                                         f"{', '.join(obj.get('citations') or []) or '(none)'}; cite the source that "
                                         "contains it or remove it")
        qf = template.grounding.quote_field
        if qf and qf in obj and source_texts is not None:
            quote = _norm(str(obj.get(qf) or ""))
            cites = [c for c in (obj.get("citations") or []) if c in source_texts]
            if len(quote.split()) < 3:
                report.errors.append(f"{path}: {qf} must copy at least 3 words from the cited source")
            elif cites and not any(quote in _norm(source_texts[c]) for c in cites):
                report.errors.append(f"{path}: {qf} '{obj.get(qf)[:80]}' does not appear word for word in "
                                     f"{', '.join(cites)}; copy the exact words or drop this item")

    report.ok = not report.errors
    return (data if report.ok else None), report


def without_unsupported(text: str, template: PromptTemplate, source_ids: set[str], source_texts: dict[str, str],
                        least: float = 0.6, source_titles: dict[str, str] | None = None) -> tuple[Any | None, GuardReport | None]:
    """The answer without the statements that cite nothing real or state a number that their sources do not have. (None, None)
    when fewer than `least` of them are left, or when something else is wrong with the answer."""
    try:
        data = extract_json(text)
    except (json.JSONDecodeError, ValueError):
        return None, None
    total = dropped = 0
    titles = source_titles or {}

    def supported(x: dict) -> bool:
        claim = said(x) or ""
        if claim.strip() == template.grounding.unknown_token:
            x["citations"] = []
            if "confidence" in x:
                x["confidence"] = "none"
            return True
        x["citations"] = [c for c in x.get("citations") or [] if c in source_ids]
        cited = _norm(" ".join(f"{titles.get(c, '')} {source_texts.get(c, '')}" for c in x["citations"]))
        return bool(x["citations"]) and all(_norm(lit) in cited for lit in literals(claim))

    def walk(node: Any) -> None:
        nonlocal total, dropped
        if isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            keep = []
            for v in node:
                if isinstance(v, dict) and said(v) is not None:
                    total += 1
                    if not supported(v):
                        dropped += 1
                        continue
                walk(v)
                keep.append(v)
            node[:] = keep

    walk(data)
    if not total or (total - dropped) / total < least:
        return None, None
    fixed, report = check_output(json.dumps(data), template, source_ids, source_texts, source_titles)
    if fixed is None:
        return None, None
    report.warnings.append(f"{dropped} statement(s) were left out, because the sources they cite do not support them")
    return fixed, report


def repair_message(report: GuardReport) -> str:
    lines = "\n".join(f"- {e}" for e in report.errors[:25])
    return ("Your previous reply was rejected by the validator:\n"
            f"{lines}\n"
            "Reply again with ONE corrected JSON object that matches OUTPUT_SCHEMA. "
            "Cite only supplied source ids. Use UNKNOWN where SOURCES do not contain the answer.")
