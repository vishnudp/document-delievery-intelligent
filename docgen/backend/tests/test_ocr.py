"""Scanned pages: which ones are read, how lines become text, and what a person is told. The engine itself is only used in the last test,
when it is installed."""
import asyncio
import base64
import io
from types import SimpleNamespace as N

import pytest
from fastapi.testclient import TestClient

from app.cache import build_cache
from app.config import Settings
from app.domain import extract as ex
from app.domain import ocr
from app.main import create_app
from app.pipeline import scans
from tests.flow import to_gate_b

needs_tools = pytest.mark.skipif(not ocr.installed(), reason="requirements-ocr.txt is not installed")


def line(text, x, y, w, h=20, score=0.99, slope=0.0):
    return {"text": text, "score": score, "size": len(text), "box": [[x, y], [x + w, y + w * slope], [x + w, y + h + w * slope], [x, y + h]]}


def test_lines_become_paragraphs_lists_tables_and_headings():
    got = ocr.arrange([line("3.1 Scope", 100, 50, 160, 32),
                       line("The system shall allow an administrator to create", 100, 100, 800), line("an event with a title.", 100, 130, 300),
                       line("• FR-01: The learner must get a reminder before the event", 100, 180, 800), line("• FR-02: Nobody can join twice", 100, 210, 400),
                       line("Field", 100, 260, 60), line("Type", 500, 260, 60), line("Title", 100, 290, 60), line("Text", 500, 290, 60)])
    assert got == [{"heading": "3.1 Scope", "text": "The system shall allow an administrator to create an event with a title.\n• FR-01: The learner must get a reminder before the event\n"
                                                   "• FR-02: Nobody can join twice\nField | Type\nTitle | Text\n"}]


def test_two_columns_are_read_one_after_the_other_and_a_crooked_page_keeps_its_rows():
    two = [line(f"left {i} " + "x" * 30, 100, 100 + 30 * i, 380) for i in range(5)] + [line(f"right {i} " + "x" * 30, 540, 100 + 30 * i, 380) for i in range(5)]
    words = ocr.arrange(two)[0]["text"]
    assert words.index("left 4") < words.index("right 0")
    slope = 0.03      # over the width of the page the right cell stands a whole row lower
    rows = [line(t, x, 100 + 30 * i + x * slope, 60, slope=slope) for i, r in enumerate((("a", "b"), ("c", "d"))) for t, x in zip(r, (100, 900))]
    rows.append(line("A long line that shows how crooked the page is", 100, 200 + 3, 700, slope=slope))
    assert ocr.arrange(rows)[0]["text"].startswith("a | b\nc | d\n")


class Engine:
    """Answers for (turn, language) with lines; the picture knows how far it was turned."""

    def __init__(self, monkeypatch, answers):
        self.asked = []
        monkeypatch.setattr(ocr, "_find", lambda image, *_: (image.turn, image.turn))
        monkeypatch.setattr(ocr, "_read", lambda turn, _, language, *__: self.asked.append((turn, language)) or [dict(x) for x in answers.get((turn, language), [])])


class Page:
    def __init__(self, turn=0):
        self.turn = turn

    def rotate(self, turn, expand):
        return Page(turn)


def test_the_direction_and_the_language_follow_from_what_can_be_read(monkeypatch):
    good, hindi, bad = line("The portal must answer in time", 0, 0, 600), line("पासवर्ड बदलना चाहिए", 0, 40, 400), line("", 0, 40, 400, score=0.0)
    bad["size"] = 20
    tall = [{**line("x", 0, 0, 20, 600, score=0.5), "size": 30}]
    e = Engine(monkeypatch, {(0, "en"): [good]})
    assert ocr.read_page(Page(), ["en", "hi"], "", 1) == {"confidence": 0.99, "turned": 0, "lines": [good]} and e.asked == [(0, "en")]
    # one line in another language on a page that is fine otherwise
    Engine(monkeypatch, {(0, "en"): [good, bad], (0, "hi"): [{**good, "score": 0.9}, hindi]})
    assert [x["text"] for x in ocr.read_page(Page(), ["en", "hi"], "", 1)["lines"]] == [good["text"], hindi["text"]]
    Engine(monkeypatch, {(0, "en"): tall, (90, "en"): [{**good, "score": 0.4}], (270, "en"): [good]})
    assert ocr.read_page(Page(), ["en"], "", 1)["turned"] == 270
    Engine(monkeypatch, {(0, "en"): [{**good, "score": 0.5}], (180, "en"): [good]})
    assert ocr.read_page(Page(), ["en"], "", 1)["turned"] == 180
    Engine(monkeypatch, {})
    assert ocr.read_page(Page(), ["en"], "", 1)["confidence"] is None


def answer(page, c=0.99, text="The system shall keep a list of trainers.", left_out=0, error=None):
    return {"page": page, "confidence": c, "turned": 0, "left_out": left_out, "sections": [{"heading": "", "text": text}] if text else [], "error": error}


def complete(monkeypatch, answers, ready=True, missing=(), **settings):
    asked = []

    async def run_cpu(fn, path, pages, *_):
        asked.extend(pages)
        return [answers[p] for p in pages]

    async def map_isolated(items, fn):
        return [N(item=i, ok=True, value=await fn(i)) for i in items]

    monkeypatch.setattr(scans, "ocr_state", lambda s: {"ready": ready, "languages": ["en"], "missing": list(missing)})
    c = N(settings=Settings(_env_file=None, **settings), cache=build_cache(None, 60, ""), workers=N(run_cpu=run_cpu, map_isolated=map_isolated))
    start_with = lambda: {"status": "extracted", "extractor": "pypdf", "warnings": [], "scanned": list(answers),  # noqa: E731
                          "sections": [{"heading": "Page 1", "text": "Typed", "page": 1}, {"heading": "Page 2", "text": "stamp 12", "page": 2}]}
    first = asyncio.run(scans.complete(c, b"file", start_with()))
    n = len(asked)
    second = asyncio.run(scans.complete(c, b"file", start_with()))
    assert first == second and len(asked) == n + sum(bool(a["error"]) for a in answers.values()) * ready       # the cache; an error is tried again
    return first


def test_scanned_pages_join_the_typed_ones_and_a_person_is_told(monkeypatch):
    r = complete(monkeypatch, {2: answer(2), 3: answer(3, 0.8), 4: answer(4, 0.4, ""), 5: answer(5, None, ""), 6: answer(6, None, "", error="broken")}, missing=["Hindi"])
    assert [(s["page"], s["text"], s.get("ocr")) for s in r["sections"]] == [(1, "Typed", None), (2, "The system shall keep a list of trainers.", 0.99), (3, "The system shall keep a list of trainers.", 0.8)]
    assert r["status"] == "needs_review" and r["extractor"] == "pypdf + rapidocr"
    said = " ".join(r["warnings"])
    assert "Pages 2, 3 were read from a scan" in said and "Page 3 is hard to read" in said and "Pages 4, 6 could not be read" in said and "Page 5 has no text" in said and "Hindi cannot be read here yet" in said


def test_a_lost_line_a_long_document_and_a_missing_engine_are_said(monkeypatch):
    assert "Page 2 is hard to read" in " ".join(complete(monkeypatch, {2: answer(2, left_out=1)})["warnings"])
    r = complete(monkeypatch, {n: answer(n) for n in range(2, 7)}, ocr_max_pages=2)
    assert "Pages 4 to 6 were not read: at most 2" in " ".join(r["warnings"])
    r = complete(monkeypatch, {3: answer(3)}, ready=False)
    assert r["status"] == "needs_review" and "OCR is not installed" in r["warnings"][0]
    assert len(r["sections"]) == 2


def scan_of(*lines, typed=None) -> bytes:
    """A PDF with one scanned page, and one typed page before it."""
    from PIL import Image, ImageDraw, ImageFont

    from app.tools.mock_data import minimal_pdf
    img = Image.new("RGB", (1240, 1754), "white")
    for i, t in enumerate(lines):
        ImageDraw.Draw(img).text((100, 120 + 60 * i), t, fill="black", font=ImageFont.load_default(size=28))
    buf = io.BytesIO()
    img.save(buf, "PDF", resolution=150)
    if not typed:
        return buf.getvalue()
    from pypdf import PdfReader, PdfWriter
    w, out = PdfWriter(), io.BytesIO()
    for part in (minimal_pdf(typed), buf.getvalue()):
        for p in PdfReader(io.BytesIO(part)).pages:
            w.add_page(p)
    w.write(out)
    return out.getvalue()


def read(data: bytes) -> dict:
    return ex.extract_bytes(base64.b64encode(data).decode(), "application/pdf", "x.pdf")


def test_without_the_tools_a_scan_is_still_recognised(monkeypatch):
    monkeypatch.setattr(ocr, "installed", lambda: False)
    assert read(scan_of("Old text"))["scanned"] == [1]


@needs_tools
def test_only_scans_are_read_from_their_picture():
    typed = [f"The learner can open the calendar of events, line {i}." for i in range(6)]
    assert read(scan_of("Old text", typed=typed))["scanned"] == [2]
    assert ocr.garbled("" * 10) and not ocr.garbled("५ कार्यात्मक आवश्यकताएँ और नियम")


@needs_tools
def test_a_scan_goes_through_step_8_and_its_page_can_be_seen(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, _ = to_gate_b(client)
        assert client.get(f"/api/runs/{run_id}/ocr").json()["ready"]
        docs = client.get(f"/api/runs/{run_id}/extracted", params={"with_text": True}).json()["features"]
        image = next(d for f in docs for d in f["documents"] if d["title"].endswith(".png"))
        assert image["extractor"] == "rapidocr" and "gateway" in image["sections"][0]["text"] and image["status"] == "needs_review"
        r = client.get(f"/api/runs/{run_id}/extracted/{image['id']}/page")
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:2] == b"\xff\xd8"
        assert client.get(f"/api/runs/{run_id}/extracted/{image['id']}/page", params={"page": 7}).status_code == 404
        other = next(d for f in docs for d in f["documents"] if d["kind"] == "jira_issue")
        assert client.get(f"/api/runs/{run_id}/extracted/{other['id']}/page").status_code == 404
        assert client.get(f"/api/runs/{run_id}/snippets/{image['sections'][0]['id'].replace('#', '%23')}").json()["ocr"] > 0.8


@needs_tools
def test_the_engine_reads_a_page():
    r = ocr.read_page(ocr_picture(scan_of("The portal must answer within 3 seconds.", "Payments above Rs 1,25,000 need approval.")), ["en"], "", 2)
    text = " ".join(x["text"] for x in r["lines"])
    assert "within 3 seconds" in text and "1,25,000" in text and r["confidence"] > ocr.SURE


def ocr_picture(data: bytes):
    import tempfile
    with tempfile.NamedTemporaryFile() as f:
        f.write(data)
        f.flush()
        return ocr.picture(f.name, 1, True)


def test_spaces_lost_around_a_time_are_put_back():
    from app.domain.ocr import spaced_times
    assert spaced_times("Notifications go out from08:00to20:00.") == "Notifications go out from 08:00 to 20:00."
    assert spaced_times("Mo-Fr08:00-18:00Uhr") == "Mo-Fr 08:00-18:00 Uhr"
    for same in ("at 10:00, then", "v1.20beta", "ratio 3:2", "ID AB12:345", "14:30-15:00"):
        assert spaced_times(same) == same
