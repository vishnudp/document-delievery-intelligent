"""Secret redaction for logs, tool outputs and anything that might reach a prompt or a document."""
import re
from typing import Any

_PATTERNS = [
    re.compile(r"(?i)(authorization|x-api-key|api[_-]?key|token|secret|password|passwd|cookie)(\"?\s*[:=]\s*\"?)([^\s\"',}]+)"),
    re.compile(r"(?i)bearer\s+[a-z0-9._\-]+"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bPMAK-[A-Za-z0-9-]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
]


def redact_text(text: str) -> str:
    out = _PATTERNS[0].sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)
    for p in _PATTERNS[1:]:
        out = p.sub("[REDACTED]", out)
    return out


def redact(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if re.search(r"(?i)token|secret|password|api[_-]?key|authorization", str(k)) else redact(v))
                for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value
