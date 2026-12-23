"""The public help: the only knowledge a visitor can reach, and the help part for everyone.

Compiled from the guides of the app (frontend/src/guide) and a reviewed list of questions (public_faq.md). The guide for
deployment is left out: it describes the inside of an installation. Nothing of any organisation is in this index.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from app.assistant.capabilities import Ask, Capability, Result, register

HERE = Path(__file__).resolve().parent
GUIDES = HERE.parents[2] / "frontend" / "src" / "guide"
FILES = [("Frequent questions", HERE / "public_faq.md", "#about"), ("Both verticals", GUIDES / "platform.md", "#overview"),
         ("What it can do", GUIDES / "what-it-can-do.md", "#about"), ("Documentation pipeline", GUIDES / "how-to-use.md", "#guide"),
         ("Delivery Intelligence", GUIDES / "delivery" / "how-to-use.md", "#delivery-guide"),
         ("What Delivery Intelligence can do", GUIDES / "delivery" / "what-it-can-do.md", "#delivery-about"),
         ("What the Assistant can do", GUIDES / "assistant-what-it-can-do.md", "#assistant-about")]
STOP = set("a an and are as at be by can do does for from how i in is it me my of on or our please show tell the this to us we what when where "
           "which who why will with you your".split())
_FENCE = re.compile(r"```.*?```", re.S)


def _plain(s: str) -> str:
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"[*`>|_]", " ", s)
    return re.sub(r"[ \t]+", " ", s).strip()


def stem(w: str) -> str:
    """A light stemmer: approve, approval and approvals meet."""
    for suf in ("ations", "ation", "ings", "ing", "als", "al", "ed", "es", "s", "e"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def tokens(s: str) -> list[str]:
    return [stem(w) for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP and len(w) > 1]


def _stamp() -> tuple:
    """When each file last changed: an edited guide is read again without a restart."""
    return tuple(path.stat().st_mtime_ns if path.exists() else 0 for _, path, _ in FILES)


def sections() -> list[dict]:
    return _sections(_stamp())


@lru_cache(maxsize=1)
def _sections(_stamp: tuple) -> list[dict]:
    out = []
    for guide, path, link in FILES:
        if not path.exists():
            continue
        md = _FENCE.sub("", path.read_text(encoding="utf-8"))
        for part in re.split(r"(?m)^(?=#{1,3} )", md):
            first, _, rest = part.partition("\n")
            if not first.startswith("#"):
                continue
            heading = _plain(first.lstrip("#"))
            body = "\n".join(_plain(x) for x in rest.splitlines() if _plain(x) and not x.startswith("|---"))
            if len(body) < 40:
                continue
            out.append({"guide": guide, "heading": heading, "text": body, "link": link,
                        "words": tokens(heading) * 3 + tokens(body)})
    return out


def search(q: str, n: int = 3) -> list[tuple[float, dict]]:
    want = set(tokens(q))
    if not want:
        return []
    hits = []
    for s in sections():
        bag = s["words"]
        score = sum(min(bag.count(w), 5) for w in want) / (1 + len(bag) / 400) + 3 * len(want & set(tokens(s["heading"])))
        if score > 0:
            hits.append((score, s))
    hits.sort(key=lambda x: -x[0])
    return hits[:n]


def answer(q: str) -> Result:
    hits = search(q)
    if not hits or hits[0][0] < 2:
        return Result("I could not find that in the help. I can explain what the platform does and how to use the documentation pipeline "
                      "and Delivery Intelligence. Try asking, for example, \"How does approval work?\" or \"How do I import a spreadsheet?\"",
                      outcome="unknown", sources=[])
    top = hits[0][1]
    body = top["text"]
    text = body if len(body) <= 900 else body[:900].rsplit("\n", 1)[0] + " …"
    more = [h for _, h in hits[1:] if h["heading"] != top["heading"]]
    return Result(f"**{top['heading']}** ({top['guide']})\n\n{text}",
                  sources=[{"title": f"Help: {h['guide']}, {h['heading']}", "link": h["link"], "kind": "help"} for h in [top, *more]],
                  definition="From the public help of the platform.")


def _help(a: Ask) -> Result:
    return answer(a.text)


register(Capability(
    key="help.search", title="How the platform works (help)", area="help", module=None, permission=None, classification="public", kind="read",
    phrases=(r"^\s*how (do|can|should) (i|we|you)\b(?!.*\b(my|our) (tasks?|work)\b)", r"\bhow (do|can|to|does|should)\b", r"^\s*what is (a |an )?(the )?(platform|project delivery intelligence|delivery intelligence|ai copilot|copilot|this)\b",
             r"\b(main )?features\b.*\b(platform|it|its)\b|\bits main features\b", r"\bsubscription|packages?\b|\bregister\b|\brequest access\b",
             r"\bintegrations (are )?supported\b", r"\bdifference between\b", r"\bwhat (is|are|does)\b", r"\bexplain\b", r"\bguide\b", r"\bhelp\b", r"\bwhere (do|can|is)\b",
             r"\bmeaning of\b", r"\bdifference between\b"),
    run=_help, needs_project=False, visitor=True, weight=0.6,
    suggestions=("What can this platform do?", "How does approval work?", "How do I import a spreadsheet?", "How is a T-shirt size estimated?"),
    description="Answers from the public help and the reviewed list of questions: what the platform is and how to use it.",
    examples=("What is this platform?", "What are its main features?", "What is Project Delivery Intelligence?", "How does T-shirt sizing work?",
              "How does estimation intelligence work?", "How can I connect Jira?", "How can I upload an Excel workbook?", "How do I create a project?",
              "What is the difference between manual QA and automation testing?", "How does release management work?",
              "How do I generate project documentation?", "How can I configure an organisation?", "What integrations are supported?",
              "What does the AI Copilot do?", "What are the available subscription packages?", "How can I register or request access?",
              "How can I check whether my project delivery is delayed?")))
