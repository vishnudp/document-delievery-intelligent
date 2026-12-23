"""Checks of text written by a model against the records: a model may reword, never add a figure."""
from __future__ import annotations

import re


def numbers(s: str) -> set[str]:
    """Figures in a text, without thousands separators and trailing zeros: "1,200.0" and "1200" are the same figure."""
    out = set()
    for n in re.findall(r"\d[\d,]*(?:\.\d+)?", s or ""):
        n = n.replace(",", "")
        if "." in n:
            n = n.rstrip("0").rstrip(".")
        out.add(n)
    return out


def _percents(s: str) -> set[str]:
    return {n.replace(",", "").rstrip("0").rstrip(".") if "." in n else n.replace(",", "") for n in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s?%", s or "")}


def new_numbers(text: str, *sources: str) -> set[str]:
    """Figures in `text` that are in none of the sources. Small counting words a model may write as digits (1 to 10) are allowed,
    but a percentage must be a percentage of the sources ("0%" is not allowed because "0 items" is there)."""
    allowed = set().union(*(numbers(s) for s in sources)) | {str(i) for i in range(0, 11)}
    pct_ok = set().union(*(_percents(s) for s in sources))
    return (numbers(text) - allowed) | {f"{p}%" for p in _percents(text) - pct_ok}


# Words that state how something stands. A model may repeat them from the facts, never bring them in: "on track" is a claim
# just like a figure, and a wrong one reads as an answer.
CLAIMS = ("on track", "off track", "at risk", "on time", "late", "delayed", "behind", "ahead", "red", "amber", "green", "grey", "healthy",
          "unhealthy", "ready", "not ready", "blocked", "on schedule", "over budget", "under budget", "critical", "safe")


def new_claims(text: str, *sources: str) -> set[str]:
    """Status words in `text` that none of the sources uses."""
    have = " ".join(sources).lower()
    low = text.lower()
    return {w for w in CLAIMS if re.search(rf"\b{re.escape(w)}\b", low) and not re.search(rf"\b{re.escape(w)}\b", have)}
