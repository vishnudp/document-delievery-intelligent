"""Step 8 extractors. Pure top-level functions so they run in the process pool.

Every extractor returns {"status", "extractor", "sections": [{"heading", "text", "page"}], "warnings"}. `extract_bytes` adds
"scanned", the pages that have to be read from their picture (app/pipeline/scans.py). Their sections have "ocr", the confidence.
Sections keep headings and page numbers so later citations point to a precise place.
"""
from __future__ import annotations

import base64
import io
import re
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser

from app.domain import ocr

MAX_SNIPPET = 1500
NO_TEXT = "No readable text was found."
BLOCK_TAGS = {"p", "li", "tr", "div", "br", "td", "th", "pre", "blockquote"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}


def _clean(text: str) -> str:
    return re.sub(r"[ \t ]+", " ", re.sub(r"\n\s*\n+", "\n", text)).strip()


class _HtmlSections(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.sections: list[dict] = [{"heading": "", "text": ""}]
        self._in_heading = False
        self._heading = ""
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in HEADINGS:
            self._in_heading, self._heading = True, ""
        elif tag in BLOCK_TAGS:
            self.sections[-1]["text"] += "\n"
        if tag == "li":
            self.sections[-1]["text"] += "- "

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag in HEADINGS and self._in_heading:
            self._in_heading = False
            self.sections.append({"heading": _clean(self._heading), "text": ""})

    def handle_data(self, data):
        if self._skip:
            return
        if self._in_heading:
            self._heading += data
        else:
            self.sections[-1]["text"] += data


def html_sections(html: str) -> list[dict]:
    p = _HtmlSections()
    p.feed(html or "")
    return [{"heading": s["heading"], "text": _clean(s["text"]), "page": None}
            for s in p.sections if _clean(s["text"])]


def adf_text(node) -> str:
    """Atlassian Document Format (Jira descriptions) to plain text, one block per line."""
    if isinstance(node, str):
        return node
    if not isinstance(node, dict):
        return ""
    if node.get("type") == "text":
        return node.get("text", "")
    inner = "".join(adf_text(c) for c in node.get("content", []) or [])
    if node.get("type") in ("paragraph", "heading", "listItem", "codeBlock", "blockquote", "tableRow"):
        return inner + "\n"
    if node.get("type") == "hardBreak":
        return "\n"
    return inner


def split_long(sections: list[dict], limit: int = MAX_SNIPPET) -> list[dict]:
    """Keep each snippet small enough to cite precisely: split on paragraph, then sentence boundaries."""
    out = []
    for s in sections:
        text = s["text"]
        if len(text) <= limit:
            out.append(s)
            continue
        parts, cur = [], ""
        for piece in re.split(r"(?<=\n)|(?<=[.!?])\s+", text):
            if piece is None:
                continue
            if len(cur) + len(piece) > limit and cur:
                parts.append(cur.strip())
                cur = ""
            cur += piece if piece.endswith("\n") else piece + " "
        if cur.strip():
            parts.append(cur.strip())
        for i, p in enumerate(parts, 1):
            out.append({**s, "heading": f"{s['heading']} (part {i})" if s["heading"] else f"Part {i}", "text": p})
    return out


def ok(extractor: str, sections: list[dict], warnings: list[str] | None = None, status: str = "extracted") -> dict:
    secs = split_long([s for s in sections if s["text"].strip()])
    if not secs:
        return {"status": "needs_review", "extractor": extractor, "sections": [],
                "warnings": (warnings or []) + [NO_TEXT]}
    return {"status": status, "extractor": extractor, "sections": secs, "warnings": warnings or []}


# ------------------------------------------------------------------ per source type

def extract_jira_issue(issue: dict) -> dict:
    f = issue.get("fields", {})
    desc = adf_text(f.get("description")) if isinstance(f.get("description"), dict) else (f.get("description") or "")
    sections = [{"heading": "Summary", "text": f.get("summary") or "", "page": None}]
    current = {"heading": "Description", "text": "", "page": None}
    for line in desc.splitlines():
        m = re.match(r"^\s*(acceptance criteria|business rules?|notes?)\s*:?\s*(.*)$", line, re.I)
        if m:
            sections.append(current)
            current = {"heading": m.group(1).capitalize(), "text": m.group(2) + "\n", "page": None}
        else:
            current["text"] += line + "\n"
    sections.append(current)
    sections += [{"heading": x["heading"], "text": x["text"], "page": None} for x in issue.get("long_text") or []]
    return ok("jira-adf", [{**s, "text": _clean(s["text"])} for s in sections])


def extract_confluence(page: dict) -> dict:
    html = ((page.get("body") or {}).get("storage") or {}).get("value", "")
    return ok("confluence-storage", html_sections(html))


def extract_bytes(b64: str, mime: str, filename: str) -> dict:
    data = base64.b64decode(b64)
    m = (mime or "").lower()
    name = filename.lower()
    try:
        if "pdf" in m or name.endswith(".pdf"):
            return _pdf(data)
        if "wordprocessingml" in m or name.endswith(".docx"):
            return _docx(data)
        if m.startswith("image/") or re.search(r"\.(png|jpe?g|gif|bmp|tiff?)$", name):
            return _image(data, name)
        if m.startswith("text/") or re.search(r"\.(txt|md|csv|json|ya?ml)$", name):
            return ok("text", [{"heading": filename, "text": data.decode("utf-8", errors="replace"), "page": None}])
        if "html" in m:
            return ok("html", html_sections(data.decode("utf-8", errors="replace")))
    except Exception as e:  # a broken file must not stop the step
        return {"status": "failed", "extractor": "none", "sections": [],
                "warnings": [f"Could not read {filename}: {type(e).__name__}: {e}"]}
    return {"status": "unsupported", "extractor": "none", "sections": [],
            "warnings": [f"{filename} ({mime}) is not a supported format. It stays listed as a reference."]}


def _pdf(data: bytes) -> dict:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    secs = [{"heading": f"Page {i}", "text": _clean(p.extract_text() or ""), "page": i}
            for i, p in enumerate(reader.pages, 1)]
    if ocr.installed():
        scanned = ocr.pages_to_read(data, [s["text"] for s in secs])
    else:       # without the tools only a page without any text can be told
        scanned = [s["page"] for s in secs if not s["text"]] if not any(s["text"] for s in secs) else []
    # read by app/pipeline/scans.py, a few pages at a time. A text layer that is no text is not used
    return {**ok("pypdf", [s for s in secs if not ocr.garbled(s["text"])]), "scanned": scanned}


def _docx(data: bytes) -> dict:
    import docx
    d = docx.Document(io.BytesIO(data))
    secs = [{"heading": "", "text": "", "page": None}]
    for p in d.paragraphs:
        if p.style is not None and p.style.name.lower().startswith("heading"):
            secs.append({"heading": p.text.strip(), "text": "", "page": None})
        elif p.text.strip():
            prefix = "- " if p.style is not None and "list" in p.style.name.lower() else ""
            secs[-1]["text"] += prefix + p.text.strip() + "\n"
    for t in d.tables:
        rows = [" | ".join(c.text.strip() for c in r.cells) for r in t.rows]
        secs.append({"heading": "Table", "text": "\n".join(rows), "page": None})
    return ok("python-docx", [{**s, "text": _clean(s["text"])} for s in secs])


def _image(data: bytes, name: str) -> dict:
    if ocr.installed():
        return {"status": "needs_review", "extractor": "none", "sections": [], "warnings": [], "scanned": [1], "is_pdf": False}
    exe = shutil.which("tesseract")
    if not exe:
        return {"status": "unsupported", "extractor": "none", "sections": [],
                "warnings": [f"{name} is an image and OCR (tesseract) is not installed. The image is kept as a "
                             "reference; its content is not used."]}
    with tempfile.NamedTemporaryFile(suffix="." + (name.rsplit(".", 1)[-1] if "." in name else "png")) as f:
        f.write(data)
        f.flush()
        r = subprocess.run([exe, f.name, "stdout"], capture_output=True, text=True, timeout=120)
    text = _clean(r.stdout)
    # OCR of diagrams is unreliable, so it is always flagged for a person to check.
    return ok("tesseract-ocr", [{"heading": "Text read from image", "text": text, "page": None}],
              ["Text was read from an image by OCR and may contain errors. Check it before relying on it."],
              status="needs_review")


def extract_postman(requests: list[dict]) -> dict:
    secs = []
    for r in requests:
        if r.get("text"):       # what a Swagger file says about itself
            secs.append({"heading": r["name"], "text": r["text"][:4000], "page": None})
            continue
        lines = [f"{r['method']} {r['url']}"]
        if r.get("description"):
            lines.append(r["description"])
        if r.get("body"):
            lines.append(f"Example body: {r['body'][:600]}")
        if told := r.get("spec"):
            lines += [f"Parameter {p['name']} ({p['in']}{', required' if p['required'] else ''})" + (f": {p['description']}" if p.get("description") else "") for p in told["parameters"][:30]]
            lines += [f"Request body ({mime}): fields {', '.join(fields)}" for mime, m in told["body"].items() if (fields := list((m["schema"].get("properties") or {}))[:40])]
            lines += [f"Response {code}: {a['description']}" for code, a in told["responses"].items()]
        secs.append({"heading": f"{r['folder'] + ' / ' if r['folder'] else ''}{r['name']}", "text": "\n".join(lines),
                     "page": None})
    return ok("swagger" if any(r.get("spec") for r in requests) else "postman", secs)
