"""Writing a document in Rovo Chat by hand: the request to paste there, and the answer that is pasted back.

This needs no connection to Rovo. The person signs in to Atlassian in the browser as usual, and Rovo reads the Jira issues
itself. The app cannot check what Rovo says against the approved sources, so the document says where it comes from and a
person reviews it in step 15.
"""
from __future__ import annotations

import re

from app.domain.docsite import slug

KIND = {"architecture": "an architecture diagram", "usecase": "a use case diagram (flowchart with the roles and what each can do)", "process": "a process flowchart",
        "sequence": "a sequence diagram", "modules": "a module diagram (flowchart)", "state": "a state diagram"}
MAX_REQUIREMENTS = 12_000      # characters


def request(feature: str, title: str, keys: list[str], spec: list[dict], instructions: str, repos: list[str], requirements: list[dict], jira: str | None) -> str:
    where = f" ({jira})" if jira else ""
    lines = [f"Write the document \"{title}\" for the feature \"{feature}\".", "",
             (f"Read these Jira issues{where} first, with their description, comments, child issues, linked issues, attachments and linked Confluence pages: {', '.join(keys)}."
              if keys else "Search Jira and Confluence for this feature first, and read the issues and pages that describe it.")]
    if repos:
        lines.append(f"The code is in {', '.join(repos)}. Use it if you can read it.")
    lines += ["", "Rules:",
              "- Explain, do not list. A reader who has never seen the feature must understand it from this text alone. Write full paragraphs that say what happens, who does it, why, and what follows.",
              "- Use only what the issues, pages and code say. Where they say nothing, write: Not stated in the sources.",
              "- Use these words for a status: Implemented, Partially implemented, Not implemented, Deprecated, Replaced, Blocked, Unable to verify. A closed Jira issue alone does not prove an implementation.",
              "- The date an issue was created or closed is not a release date. Keep original requirements, later changes and the present state apart.",
              "- Name the Jira issue that brought a change, as a link. Leave out other features that only share a word with this one.",
              "- Do not only link to issues or pages. Describe what is in them.",
              "- Where a diagram is asked for, draw it as a Mermaid code block (```mermaid) and explain it in the text below.",
              "- Answer with Markdown only, no introduction and no closing remark. Begin every section with the heading given below.", "", "Instructions:", instructions]
    lines += ["", "Sections:"]
    for s in spec:
        if s["llm"]:
            what = f"Draw {KIND[s['diagram']]}. " if s.get("diagram") else ""
            if s.get("table"):
                what = f"A table with the columns {', '.join(s['table'])}, with a source link for every row. "
            lines.append(f"\n## {s['title']}\n{what}{s['guidance']}")
    if requirements:
        rows = [f"- {r['req_id']}: {r['statement']}" for r in requirements]
        if len("\n".join(rows)) <= MAX_REQUIREMENTS:
            lines += ["", "These requirements were approved. Use their numbers when you refer to one:", *rows]
        if any(s["key"] == "requirements" for s in spec):
            lines += ["", "## Requirements", "A table with the columns ID, Requirement and Acceptance criteria."]
    return "\n".join(lines) + "\n"


def parse(text: str) -> str:
    """The Markdown of the answer, without a code fence around all of it."""
    text = text.replace("\r\n", "\n").strip()
    m = re.fullmatch(r"(`{3,})(?:markdown|md)?[ \t]*\n(.*)\n\1", text, re.S)
    return (m.group(2) if m else text).strip()


def sections(md: str) -> list[dict]:
    """The sections of a Markdown text, so that later documents can use it as a source."""
    out: list[dict] = []
    fenced = False
    for line in md.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        m = None if fenced else re.match(r"##\s+(.+?)\s*#*$", line)
        if m:
            out.append({"key": slug(m.group(1)) or f"s{len(out) + 1}", "title": m.group(1), "lines": []})
        elif out or (line.strip() and not line.startswith("# ")):
            if not out:
                out.append({"key": "text", "title": "Text", "lines": []})
            out[-1]["lines"].append(line)
    for s in out:
        body = re.sub(r"```.*?(```|\Z)", "", "\n".join(s.pop("lines")), flags=re.S)
        s["blocks"] = [{"type": "para", "text": " ".join(p.split()), "citations": []} for p in re.split(r"\n\s*\n", body) if p.strip() and not p.lstrip().startswith("# ")]
        s["llm"] = True
    return out


def with_title(md: str, title: str, note: str) -> str:
    """One title, then where the text comes from."""
    body = re.sub(r"\A#\s+[^\n]*\n+", "", md)
    return f"# {title}\n\n_{note}_\n\n{body.strip()}\n"
