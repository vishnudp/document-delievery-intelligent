"""Personal and secret data in what the assistant shows: found by patterns, then hidden (or the answer refused).

Runs on every capability result before it is used, and again on the finished answer. Builds on app/security.redact for secrets.
"""
from __future__ import annotations

import re
from typing import Any

from app.security import redact_text

# Order matters: longer, more specific patterns first.
PATTERNS: list[tuple[str, re.Pattern]] = [
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("aadhaar", re.compile(r"\b[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}\b")),
    ("pan", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("ifsc", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")),
    ("card", re.compile(r"\b(?:\d{4}[ -]?){3}\d{4}\b")),
    ("phone", re.compile(r"(?<![\w.])(?:\+?91[ -]?)?[6-9]\d{4}[ -]?\d{5}\b|(?<![\w.])\+\d{1,3}[ -]?\d{3,4}[ -]?\d{3,4}[ -]?\d{3,4}\b")),
    ("account", re.compile(r"(?i)\b(?:a/?c|account)(?:\s*(?:no\.?|number))?\s*[:#]?\s*\d{9,18}\b")),
    ("token", re.compile(r"\b(?:ghp|gho|xox[abp]|sk|pk|AKIA)[-_A-Za-z0-9]{12,}\b")),
]
HIDDEN = "[hidden]"


def find(text: str) -> list[str]:
    """Kinds of personal or secret data in a text."""
    return sorted({kind for kind, p in PATTERNS if p.search(text or "")})


# "Reset a forgotten password: 12 h" is a title followed by hours, not a secret.
_HOURS = re.compile(r"(?i)\b(token|secret|password|passwd|cookie)(\s*:\s*)(\d+(?:\.\d+)?\s*h\b)")


def mask_text(text: str) -> str:
    if not text:
        return text
    out = redact_text(_HOURS.sub(lambda m: f"{m.group(1)}\x00{m.group(2)}{m.group(3)}", text)).replace("\x00", "")
    for _, p in PATTERNS:
        out = p.sub(HIDDEN, out)
    return out


def mask(value: Any) -> Any:
    """The same structure with personal and secret data hidden in every text."""
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, dict):
        return {k: mask(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [mask(v) for v in value]
    return value


def found_in(value: Any) -> list[str]:
    if isinstance(value, str):
        return find(value)
    if isinstance(value, dict):
        return sorted({k for v in value.values() for k in found_in(v)})
    if isinstance(value, (list, tuple)):
        return sorted({k for v in value for k in found_in(v)})
    return []
