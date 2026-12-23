"""Step 8, for scanned pages: spreads them over the process pool, keeps what was read, and says what a person must check.

A page takes about two seconds on a processor, so pages are read a few at a time and each result is kept in the cache: a retry, or
the same file in another run, does not read it again.
"""
from __future__ import annotations

import hashlib
import os
import tempfile
from collections.abc import Callable

from app.cache import make_key
from app.domain import extract as ex
from app.domain import ocr

BATCH = 3


def ocr_state(settings) -> dict:
    return ocr.state(settings.ocr, settings.ocr_languages, settings.ocr_models_dir)


def pages_text(pages: list[int]) -> str:
    """1, 2, 3, 7 -> "1 to 3, 7"."""
    runs: list[list[int]] = []
    for n in sorted(pages):
        if runs and n == runs[-1][-1] + 1:
            runs[-1].append(n)
        else:
            runs.append([n])
    return ", ".join(str(r[0]) if len(r) == 1 else f"{r[0]} to {r[-1]}" if len(r) > 2 else f"{r[0]}, {r[1]}" for r in runs)


def _page_word(pages: list[int]) -> str:
    return f"Page{'' if len(pages) == 1 else 's'} {pages_text(pages)}"


async def complete(c, data: bytes, res: dict, progress: Callable[[str], None] = lambda _: None) -> dict:
    """Adds the text of the pages in res["scanned"] to what was read already. `res`: from extract.extract_bytes."""
    pages, is_pdf = res.pop("scanned", []), res.pop("is_pdf", True)
    if not pages:
        return res
    s, st = c.settings, ocr_state(c.settings)
    if not st["ready"]:
        n = len(pages)
        what = "The image" if not is_pdf else f"{_page_word(pages)} {'has' if n == 1 else 'have'} no text that can be copied (probably scanned), so {'it' if n == 1 else 'they'}"
        why = "Reading scans is switched off (OCR=false)." if not s.ocr else f"OCR is not installed. An administrator can install it: {ocr.HOW}."
        res["warnings"].append(f"{what} {'was' if n == 1 else 'were'} not read. {why}")
        if res["status"] == "extracted" or is_pdf:
            res["status"] = "needs_review"
        return res

    over, pages = pages[s.ocr_max_pages:], pages[:s.ocr_max_pages]
    digest = hashlib.sha256(data).hexdigest()
    key = lambda n: make_key("ocr", file=digest, page=n, languages=st["languages"], version=ocr.VERSION, dpi=ocr.DPI)  # noqa: E731
    got = {n: hit for n in pages if (hit := c.cache.get(key(n))) is not None}
    left = [n for n in pages if n not in got]
    if left:
        threads = max(1, (os.cpu_count() or 4) // max(1, s.process_workers))
        with tempfile.NamedTemporaryFile(prefix="docgen-scan-") as f:
            f.write(data)
            f.flush()

            async def some(batch: list[int]):
                for r in await c.workers.run_cpu(ocr.read_pages, f.name, batch, is_pdf, st["languages"], s.ocr_models_dir, threads):
                    got[r["page"]] = r
                    if not r["error"]:
                        c.cache.set(key(r["page"]), r, s.llm_cache_ttl_seconds)
                progress(f"reading scanned pages, {len(got)} of {len(pages)}")

            progress(f"reading scanned pages, {len(got)} of {len(pages)}")
            for r in await c.workers.map_isolated([left[i:i + BATCH] for i in range(0, len(left), BATCH)], some):
                if not r.ok:
                    for n in r.item:
                        got[n] = {"page": n, "confidence": None, "left_out": 0, "sections": [], "error": r.error}

    rows = [got[n] for n in pages]
    read = [{"heading": x["heading"] or (f"Page {r['page']}" if is_pdf else "Text read from image"), "text": x["text"].strip() or x["heading"],
             "page": r["page"] if is_pdf else None, "ocr": r["confidence"], "turned": r["turned"]} for r in rows for x in r["sections"]]
    # a scan can have a stamp or page number as its text layer: what was read from the picture holds it too
    replaced = {r["page"] for r in rows if r["sections"]}
    kept = [x for x in res["sections"] if x.get("page") not in replaced]
    found = [n for n in pages if got[n]["sections"]]
    res["sections"] = sorted([*kept, *ex.split_long(read)], key=lambda x: x.get("page") or 0)
    res["extractor"] = ("rapidocr" if not kept else f"{res['extractor']} + rapidocr") if found else res["extractor"]
    if res["status"] != "failed":
        res["status"] = "needs_review"

    warn = []
    if found:
        warn.append((f"{_page_word(found)} {'was' if len(found) == 1 else 'were'} read from a scan by OCR" if is_pdf else "The text was read from an image by OCR")
                    + ". It may contain errors: compare numbers, dates and names with the original.")
    check = [r["page"] for r in rows if r["sections"] and (r["confidence"] < ocr.SURE or r["left_out"])]
    bad = [r["page"] for r in rows if not r["sections"] and (r["error"] or r["confidence"] is not None)]
    blank = [r["page"] for r in rows if not r["sections"] and not r["error"] and r["confidence"] is None]
    if check:
        warn.append((f"{_page_word(check)} {'is' if len(check) == 1 else 'are'}" if is_pdf else "It is") + " hard to read: words or lines can be wrong or missing.")
    if bad:
        warn.append((_page_word(bad) if is_pdf else "The image") + " could not be read well enough, so nothing from " + ("it" if len(bad) == 1 else "them") + " is used.")
    if st["missing"] and (bad or check):
        warn.append(f"{' and '.join(st['missing'])} cannot be read here yet. An administrator can add it: {ocr.HOW}.")
    if blank:
        warn.append(f"{_page_word(blank)} {'has' if len(blank) == 1 else 'have'} no text." if is_pdf else "No text was found in the image.")
    if over:
        warn.append(f"{_page_word(over)} {'was' if len(over) == 1 else 'were'} not read: at most {s.ocr_max_pages} scanned pages are read for a document (OCR_MAX_PAGES).")
    res["warnings"] = [w for w in res["warnings"] if w != ex.NO_TEXT] + warn
    return res
