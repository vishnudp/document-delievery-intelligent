"""Files produced by a run: rendered diagrams, publication bundles, completion reports."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from app.config import settings


def run_dir(run_id: str, *parts: str) -> Path:
    p = Path(settings.storage_dir).resolve() / run_id
    for part in parts:
        p = p / part
    p.mkdir(parents=True, exist_ok=True)
    return p


def delete_run_files(run_id: str) -> None:
    shutil.rmtree(Path(settings.storage_dir).resolve() / run_id, ignore_errors=True)


def safe_child(base: Path, rel: str) -> Path:
    """Resolve rel under base, refusing anything that escapes it."""
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", rel) or ".." in rel.split("/"):
        raise ValueError("invalid path")
    p = (base / rel).resolve()
    if base.resolve() not in p.parents and p != base.resolve():
        raise ValueError("invalid path")
    return p
