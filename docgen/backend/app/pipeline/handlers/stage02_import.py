"""Step 2: Bulk import.

The batch (raw text, browse picks, options) is saved by POST /api/runs/{run}/imports before this handler
starts, so a crash never loses what the user pasted. The handler then:

1. parses the text in a worker process (CPU),
2. merges exact duplicates,
3. checks for similar names in parallel chunks across the process pool (CPU, O(n^2)),
4. saves entries in chunks, reporting progress after each chunk,
5. marks this batch active and older batches for the run superseded.

No LLM is used in this step (see app/imports/parser.py for why). Retrying is safe: entries are rebuilt.
"""
from __future__ import annotations

import asyncio
from dataclasses import asdict
from urllib.parse import urlparse

from sqlalchemy import delete, select

from app.domain.files_only import is_remembered, remembered
from app.imports.parser import (Entry, apply_similar, merge_items, name_index, parse_items, similar_pairs,
                                stats_for)
from app.models import ImportBatch, ImportEntry
from app.pipeline.context import StageContext, StageFailed, StageOutcome

SAVE_CHUNK = 200


def jira_hosts(settings) -> tuple[str, ...]:
    host = urlparse(settings.jira_base_url or "").hostname
    return (host.lower(),) if host else ()


async def run(ctx: StageContext) -> StageOutcome:
    c = ctx.container
    batch_id = ctx.inputs.get("batch_id")
    if not batch_id:
        raise StageFailed("No import batch was given. Paste a list and choose Save import.")

    with c.session_factory() as db:
        batch = db.get(ImportBatch, batch_id)
        if batch is None or batch.run_id != ctx.run_id:
            raise StageFailed("The import batch was not found for this run.")
        text, browse, options, name = batch.raw_text, list(batch.browse_items), dict(batch.options), batch.name
        batch.status = "processing"
        db.commit()

    try:
        n_lines = sum(1 for ln in text.splitlines() if ln.strip())
        ctx.progress(f"Reading '{name}': {n_lines} non-empty line{'s' if n_lines != 1 else ''}"
                     + (f" and {len(browse)} pick{'s' if len(browse) != 1 else ''} from Jira" if browse else ""),
                     pct=5)

        ctx.progress("Parsing lines in a worker process", pct=10)
        parsed = await c.workers.run_cpu(parse_items, text, options.get("split_commas", True), browse,
                                         jira_hosts(c.settings))
        items = parsed["items"]
        ctx.progress(f"Found {len(items)} item{'s' if len(items) != 1 else ''} ({parsed['layout']})", pct=30)

        ctx.progress("Merging exact duplicates (same Jira key or same name)", pct=35)
        entries: list[Entry] = merge_items(items)
        merged = sum(e.merged_count for e in entries)
        ctx.progress(f"{len(entries)} unique entr{'ies' if len(entries) != 1 else 'y'} after merging {merged} "
                     f"duplicate{'s' if merged != 1 else ''}", pct=40)

        idx = name_index(entries)
        n_chunks = min(c.settings.process_workers, max(1, len(idx) // 100)) if idx else 0
        pairs: list = []
        if n_chunks:
            ctx.progress(f"Looking for similar names across {len(idx)} entries in {n_chunks} worker "
                         f"process{'es' if n_chunks != 1 else ''}", pct=45)
            # Rows near the top compare against more names, so split by work, not by row count.
            total_work = len(idx) * (len(idx) - 1) / 2
            bounds, acc, start = [], 0.0, 0
            for i in range(len(idx)):
                acc += len(idx) - i - 1
                if acc >= total_work * (len(bounds) + 1) / n_chunks and len(bounds) < n_chunks - 1:
                    bounds.append((start, i + 1))
                    start = i + 1
            bounds.append((start, len(idx)))
            done = 0

            async def chunk(lo: int, hi: int):
                nonlocal done
                r = await c.workers.run_cpu(similar_pairs, idx, lo, hi)
                done += 1
                ctx.progress(f"Similar-name check: {done} of {len(bounds)} chunks done", pct=45 + 30 * done / len(bounds))
                return r

            for r in await asyncio.gather(*(chunk(lo, hi) for lo, hi in bounds)):
                pairs.extend(r)
        found = apply_similar(entries, pairs)
        if found:
            ctx.progress(f"{found} pair{'s' if found != 1 else ''} of similar names flagged for review (not merged)",
                         pct=76, level="warning")

        stats = stats_for(entries, len(items), parsed["lines_read"], parsed["layout"], len(browse))
        stats["similarity_checked"] = True
        if stats["features"] == 0:
            raise StageFailed("Nothing in the list looks like a feature. Paste feature names, Jira keys, or Jira "
                              "issue links, one per line.", {"batch_id": batch_id, "stats": stats})

        with c.session_factory() as db:
            db.execute(delete(ImportEntry).where(ImportEntry.batch_id == batch_id))
            db.commit()
            known = remembered(db, ctx.workspace["id"])
        for i in range(0, len(entries), SAVE_CHUNK):
            part = entries[i:i + SAVE_CHUNK]
            with c.session_factory() as db:
                db.add_all(ImportEntry(batch_id=batch_id, files_only=bool(options.get("files_only")) or is_remembered(known, e.jira_key, e.name), **asdict(e)) for e in part)
                db.commit()
            saved = i + len(part)
            ctx.progress(f"Saved {saved} of {len(entries)} entries", pct=78 + 20 * saved / len(entries))

        with c.session_factory() as db:
            for old in db.scalars(select(ImportBatch).where(ImportBatch.run_id == ctx.run_id,
                                                           ImportBatch.id != batch_id,
                                                           ImportBatch.status == "saved")):
                old.status = "superseded"
            b = db.get(ImportBatch, batch_id)
            b.status, b.stats = "saved", stats
            db.commit()
    except StageFailed:
        _mark_failed(c, batch_id)
        raise
    except Exception:
        _mark_failed(c, batch_id)
        raise

    warnings = []
    if stats["needs_review"]:
        warnings.append(f"{stats['needs_review']} entr{'ies need' if stats['needs_review'] != 1 else 'y needs'} "
                        "review in step 3 (conflicting keys, similar names, or unusual input).")
    if stats["not_a_feature"]:
        warnings.append(f"{stats['not_a_feature']} line{'s are' if stats['not_a_feature'] != 1 else ' is'} not a "
                        "feature and will not be processed. They stay listed with the reason.")
    return StageOutcome(output={"batch_id": batch_id, "batch_name": name, "stats": stats}, warnings=warnings)


def _mark_failed(c, batch_id: str) -> None:
    with c.session_factory() as db:
        b = db.get(ImportBatch, batch_id)
        if b is not None:
            b.status = "failed"
            db.commit()
