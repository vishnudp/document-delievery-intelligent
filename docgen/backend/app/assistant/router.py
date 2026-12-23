"""Which capability a question is about: deterministic, explainable, and without a model.

Two signals, added up:

1. Phrases: the regular expressions each capability declares (precise, weighted).
2. Meaning: the question is compared with the capability's title, description and example questions (the questions of the master
   prompts), after light stemming and a list of synonyms ("bug" = "defect", "late" = "delayed", "go live" = "deploy"). The
   comparison is TF-IDF cosine similarity, so rare, telling words ("UAT", "SonarQube") count more than common ones ("project").

The result carries the confidence and the runners-up, so the assistant can ask "Did you mean ...?" instead of answering another
question. A question in two parts ("the deployment guide and the release plan for the last sprint") is split when each part
clearly belongs to a different capability.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

from app.assistant.capabilities import Capability
from app.assistant.help_kb import stem

STOP = set("a an and are as at be by can could do does did for from give get have has how i in is it its let me my of on or our please "
           "share show tell the this that these those to us we what when where which who whom why will with would you your want need "
           "see list any all there some just now currently current about into than then also".split())

# Words that mean the same thing for routing, mapped to one form (after stemming).
SYNONYMS = {
    # work
    "task": "item", "stori": "item", "story": "item", "ticket": "item", "issu": "item", "requirement": "item", "featur": "item",
    "epic": "item", "backlog": "item", "work": "item",
    "bug": "defect", "defect": "defect", "incident": "defect", "reopen": "defect",
    "iteration": "sprint", "sprint": "sprint", "quarterly": "quarter", "q1": "quarter", "q2": "quarter", "q3": "quarter", "q4": "quarter",
    # time and risk
    "late": "delay", "delay": "delay", "slip": "delay", "overdu": "delay", "behind": "delay", "miss": "delay", "schedul": "delay",
    "risk": "risk", "health": "health", "healthy": "health",
    "complet": "finish", "finish": "finish", "done": "finish", "deliver": "finish", "eta": "finish",
    # estimation
    "estimat": "estimat", "sizing": "size", "siz": "size", "size": "size", "tshirt": "size", "shirt": "size", "accurac": "accura",
    "accurat": "accura", "varianc": "varianc", "deviation": "varianc", "underestimat": "varianc", "overestimat": "varianc",
    "calibrat": "calibrat", "recalibrat": "calibrat",
    # effort and people
    "hour": "effort", "effort": "effort", "spent": "effort", "logg": "effort", "actual": "actual", "remain": "remain", "left": "remain",
    "capacit": "capacity", "capacity": "capacity", "overload": "capacity", "overallocat": "capacity", "utilisation": "capacity",
    "utilization": "capacity", "availabl": "capacity", "allocation": "capacity", "bandwidth": "capacity", "resourc": "capacity",
    # quality and release
    "test": "test", "testing": "test", "qa": "test", "regression": "test", "retest": "test", "automation": "test", "coverag": "coverage",
    "uat": "uat", "acceptanc": "uat", "signoff": "uat", "sign": "uat",
    "gate": "gate", "readines": "ready", "ready": "ready", "go": "deploy", "deploy": "deploy", "deployment": "deploy", "production": "deploy",
    "prod": "deploy", "ship": "deploy", "rollout": "deploy", "release": "release", "version": "release",
    "sonarqube": "sonar", "sonar": "sonar", "smell": "sonar", "vulnerabiliti": "sonar", "duplication": "sonar",
    # governance
    "approval": "approv", "approv": "approv", "decision": "decision", "decid": "decision", "pending": "wait", "wait": "wait", "outstand": "wait",
    # money
    "budget": "money", "cost": "money", "margin": "money", "spend": "money", "burn": "money", "financ": "money", "rate": "money",
    "revenu": "money", "invoic": "money",
    # documents
    "doc": "document", "document": "document", "documentation": "document", "hld": "design", "lld": "design", "design": "design",
    "srs": "specification", "brd": "specification", "prd": "specification", "frs": "specification", "specification": "specification",
    "guide": "guide", "manual": "guide", "handbook": "guide", "runbook": "guide", "playbook": "guide",
    # data
    "sync": "sync", "synchronis": "sync", "synchroniz": "sync", "import": "sync", "excel": "sheet", "spreadsheet": "sheet", "csv": "sheet",
    "workbook": "sheet", "jira": "jira", "conflict": "conflict", "stal": "stale", "outdat": "stale", "duplicat": "duplicate", "missing": "missing",
    # portfolio
    "portfolio": "portfolio", "vendor": "portfolio", "client": "portfolio", "programm": "portfolio", "account": "portfolio",
    # knowledge
    "lesson": "lesson", "learn": "lesson", "retrospectiv": "lesson", "similar": "similar", "before": "similar", "previously": "similar",
    "meeting": "meeting", "notes": "meeting", "minut": "meeting", "transcript": "meeting",
}
PHRASES = [(r"\bt-?shirt\b", " tshirt "), (r"\bgo[- ]live\b", " deploy "), (r"\bsign[- ]?off\b", " signoff "), (r"\bon track\b", " finish "),
           (r"\bat risk\b", " risk "), (r"\buser acceptance\b", " uat "), (r"\bquality gates?\b", " gate "), (r"\bcode quality\b", " sonar "),
           (r"\bclosure report\b", " report closur "), (r"\bstatus report\b", " report "), (r"\bhow many\b", " count ")]


def terms(text: str) -> list[str]:
    s = text.lower()
    for p, r in PHRASES:
        s = re.sub(p, r, s)
    out = []
    for w in re.findall(r"[a-z0-9]+", s):
        if w in STOP or len(w) < 2:
            continue
        t = stem(w)
        out.append(SYNONYMS.get(t, SYNONYMS.get(w, t)))
    return out


@dataclass
class Route:
    cap: Capability | None
    score: float = 0.0                 # combined
    phrase: float = 0.0                # from the regular expressions
    meaning: float = 0.0               # cosine similarity, 0 to 1
    confident: bool = False
    alternatives: list[Capability] = field(default_factory=list)
    embedding: float | None = None     # cosine of the question with the capability by the embedding model, when it was used


STRONG, STRONG_MARGIN = 0.58, 0.06       # an embedding this sure of one capability may overrule a weak phrase match


class Router:
    def __init__(self, caps: list[Capability]):
        self.caps = caps
        docs = {c.key: terms(" ".join([c.title, c.title, c.description, *c.examples, *c.suggestions])) for c in caps}
        n = max(len(docs), 1)
        df = Counter(t for d in docs.values() for t in set(d))
        self.idf = {t: math.log(1 + n / df[t]) for t in df}
        self.vec = {k: self._vector(d) for k, d in docs.items()}

    def _vector(self, ts: list[str]) -> dict[str, float]:
        tf = Counter(ts)
        v = {t: (1 + math.log(c)) * self.idf.get(t, 0.0) for t, c in tf.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / norm for t, x in v.items()}

    def meaning(self, cap: Capability, q: dict[str, float]) -> float:
        v = self.vec.get(cap.key, {})
        return sum(w * v.get(t, 0.0) for t, w in q.items())

    def route(self, words: str, among: list[Capability] | None = None, emb: dict[str, float] | None = None) -> Route:
        """`emb`: cosine of the question with each capability by the embedding model (app/assistant/embed.py), when it answered.
        It only adds: the meaning of a capability is the larger of TF-IDF and the embedding, so without it nothing changes."""
        from app.assistant.embed import scaled
        among = among if among is not None else self.caps
        if emb:
            plain = self.route(words, among)
            top = max(((v, k) for k, v in emb.items() if any(c.key == k for c in among)), default=None)
            rest = sorted((v for k, v in emb.items() if any(c.key == k for c in among)), reverse=True)
            strong = top is not None and len(rest) > 1 and top[0] >= STRONG and top[0] - rest[1] >= STRONG_MARGIN
            if plain.cap is not None and plain.confident and not (strong and top[1] != plain.cap.key and plain.phrase < 1.5):
                plain.embedding = emb.get(plain.cap.key)
                return plain        # the wording is clear: embeddings only rescue questions the words do not settle
            if strong and plain.phrase < 1.5:
                cap = next(c for c in among if c.key == top[1])
                if cap.kind != "action" and cap.key != "app.navigate":       # never an action by meaning alone
                    return Route(cap, 2.2 * scaled(top[0]), cap.score(words), scaled(top[0]), True, [plain.cap] if plain.cap else [], top[0])
        q = self._vector(terms(words))
        emb = emb or {}
        ranked = sorted((v for k, v in emb.items() if any(c.key == k for c in among)), reverse=True)
        emb_margin = ranked[0] - ranked[1] if len(ranked) > 1 else 0.0
        scored = []
        for c in among:
            ph = c.score(words)
            me = self.meaning(c, q) if c.key in self.vec else 0.0
            if c.key in emb:
                me = max(me, scaled(emb[c.key]))
            if ph == 0 and (c.kind == "action" or c.key == "app.navigate"):
                me = 0.0            # an action is never chosen by meaning alone: only when it is asked for in so many words
            scored.append((ph + 2.2 * me, ph, me, c))
        scored.sort(key=lambda x: -x[0])
        if not scored or scored[0][0] <= 0.15:
            return Route(None)
        top, ph, me, cap = scored[0]
        second = scored[1][0] if len(scored) > 1 else 0.0
        e = emb.get(cap.key)
        # sure by its wording, or by meaning when the question says enough (three telling words) and nothing else comes close,
        # or by the embedding when it is clearly this capability (well above the others)
        confident = (ph > 0 or me >= 0.32 and top - second >= 0.12 and len(q) >= 3
                     or e is not None and e >= 0.6 and e == ranked[0] and emb_margin >= 0.05 and top - second >= 0.1)
        alts = [c for s, _, m, c in scored[1:4] if s >= max(0.25, top * 0.6)]
        return Route(cap, top, ph, me, confident, alts, e)


SPLIT = re.compile(r"\s*(?:;|\?\s+(?=\w)|\b(?:and also|and then|as well as|along with|together with|plus|and)\b)\s*")
# "compare Q1 and Q2", "between Jira and Excel", "against development and QA effort": one thing, not two
JOINS = re.compile(r"\b(against|between|versus|vs|compare\w*|both|from|either|neither)\b")


def parts(text: str) -> list[str]:
    """Candidate parts of a question that asks for more than one thing."""
    bits, start = [], 0
    for m in SPLIT.finditer(text):
        before = text[start:m.start()]
        if m.group(0).strip() == "and" and JOINS.search(before.lower()):
            continue
        bits.append(before)
        start = m.end()
    bits.append(text[start:])
    bits = [b.strip(" ,.?") for b in bits if b and b.strip(" ,.?")]
    return bits if 1 < len(bits) <= 4 else [text]
