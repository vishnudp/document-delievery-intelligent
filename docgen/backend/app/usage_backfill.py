"""Fill in the tokens of requests from before they were counted: `python -m app.usage_backfill` in the backend folder.

Ollama writes the exact numbers of each request to its log. This reads that log (Linux, Ollama as a service) and matches each entry to a record
by the moment it ended and how long it took. A record without a match stays empty; nothing is guessed. The document and section come from
the progress messages of the step. Records that have a count are not touched, so it can run again.
"""
from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select

from app.domain import catalog
from app.llm.config import load_llm_config
from app.models import DocumentVersion, Feature, LLMCall, StageEvent

TASK = re.compile(r"\| task (\d+) \|")
WORKING = re.compile(r"section \d+ of \d+: (.+)$")
NEAR_S = 5


@dataclass
class Logged:
    end: datetime
    seconds: float
    input: int
    cached: int
    output: int


def parse(lines) -> list[Logged]:
    open_, done, out = {}, None, []
    for line in lines:
        stamp, _, text = line.partition(" ")
        if m := TASK.search(text):
            t = open_.setdefault(m[1], {})
            if n := re.search(r"task\.n_tokens = (\d+)", text):
                t.update(input=int(n[1]), start=stamp)
                t.pop("cached", None)
            elif (n := re.search(r"cached n_tokens = (\d+)", text)) and "cached" not in t:
                t["cached"] = int(n[1])
            elif "prompt eval time" not in text and (n := re.search(r"eval time =.*?/\s*(\d+) tokens", text)):
                t["output"] = int(n[1])
            if "stop processing" in text:
                done = open_.pop(m[1])
        elif done and "POST" in text and "/api/chat" in text:
            if {"input", "output", "start"} <= set(done):
                end = datetime.fromisoformat(stamp)
                out.append(Logged(end, (end - datetime.fromisoformat(done["start"])).total_seconds(), done["input"], done.get("cached", 0), done["output"]))
            done = None
    return out


def ollama_log(since: datetime) -> list[str]:
    r = subprocess.run(["journalctl", "-u", "ollama", "--no-pager", "-o", "short-iso", "--since", since.astimezone().strftime("%Y-%m-%d %H:%M:%S")],
                       capture_output=True, text=True, timeout=300)
    return [re.sub(r"([+-]\d\d)(\d\d) ", r"\1:\2 ", ln, count=1) for ln in r.stdout.splitlines() if "n_decoded" not in ln]


def purpose(db, r: LLMCall) -> dict:
    """What the step said it was doing at that moment. Empty when it was doing two things at once."""
    began = r.at - timedelta(milliseconds=r.latency_ms)
    now: dict[str, str] = {}
    for at, data in db.execute(select(StageEvent.at, StageEvent.data).where(StageEvent.run_id == r.run_id, StageEvent.stage_no == r.stage_no, StageEvent.at <= began + timedelta(seconds=NEAR_S))
                               .order_by(StageEvent.id)):
        if item := (data or {}).get("item"):
            if item["state"] == "working" and (m := WORKING.search(item.get("detail") or "")):
                now[item["id"]] = m[1]
            elif item["state"] != "working":
                now.pop(item["id"], None)
    if len(now) != 1:
        return {}
    (item, section), = now.items()
    fid, code = item.rsplit(":", 1)
    f, cat = db.get(Feature, fid), catalog.for_run(db, r.run_id)
    if f is None or code not in cat.by_code:
        return {}
    v = db.scalar(select(DocumentVersion.id).where(DocumentVersion.run_id == r.run_id, DocumentVersion.feature_id == fid, DocumentVersion.code == code,
                                                   DocumentVersion.created_at >= r.at).order_by(DocumentVersion.created_at).limit(1))
    return {"feature_id": fid, "master_id": f.master_id, "doc_code": code, "doc_key": cat.doc_key(code), "section": section[:200], "document_version_id": v}


def fill(db, entries: list[Logged], names: dict[str, str]) -> tuple[int, int]:
    """(filled in, still empty)"""
    rows = list(db.scalars(select(LLMCall).where(LLMCall.input_tokens.is_(None), LLMCall.cache_hit.is_(False), LLMCall.provider == "ollama").order_by(LLMCall.at)))
    left, filled = list(entries), 0
    for r in rows:
        took = r.latency_ms / 1000
        near = [e for e in left if abs((e.end - r.at).total_seconds()) <= NEAR_S and abs(e.seconds - took) <= NEAR_S + 0.05 * took]
        if not near:
            continue
        e = min(near, key=lambda e: abs((e.end - r.at).total_seconds()))
        left.remove(e)
        filled += 1
        r.input_tokens, r.output_tokens, r.repeated_tokens, r.tokens_from, r.model_id = e.input, e.output, e.cached, "log", r.model_id or names.get(r.model_alias)
        if r.feature_id is None and r.run_id:
            for k, v in purpose(db, r).items():
                setattr(r, k, v)
        r.traced_at = None
    return filled, len(rows) - filled


def main() -> int:
    from app.config import settings
    from app.container import build_container
    c = build_container(settings)
    try:
        with c.session_factory() as db:
            first = db.scalar(select(LLMCall.at).where(LLMCall.input_tokens.is_(None), LLMCall.cache_hit.is_(False), LLMCall.provider == "ollama").order_by(LLMCall.at).limit(1))
            if first is None:
                print("Every request has its tokens.")
                return 0
            filled, empty = fill(db, parse(ollama_log(first - timedelta(hours=3))), {a: m.model for a, m in load_llm_config(settings.llm_config_path).models.items()})
            db.commit()
            print(f"{filled} request(s) filled in from Ollama's log, {empty} without an entry there.")
    finally:
        c.workers.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
