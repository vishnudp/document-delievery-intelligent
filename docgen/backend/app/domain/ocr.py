"""Reading scanned pages (OCR), on this computer only. No page and no text leaves it.

The engine is RapidOCR: the models of PaddleOCR, run by ONNX Runtime on the processor. It is optional
(`pip install -r requirements-ocr.txt`). English comes with it; `python -m app.ocr_setup` fetches the other languages once.

What is decided here, for each page of a PDF:
* `pages_to_read`: whether it is a scan. A page with a good text layer is never read by OCR.
* `read_page`: which way up it stands, and for each line in which language it is. Every answer of the engine has a confidence.
  What is read upside down or with the wrong alphabet gets a low one, so the best answer is kept and a bad one is never used
  silently. The same goes for a long line of which only a letter or two came back.
* `arrange`: lines become paragraphs, table rows and headings, in reading order, also when the page has two columns.

Top-level functions without state apart from the loaded models, so they run in the process pool.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
from statistics import median

VERSION = 2             # part of the cache key: raise it when the same page would be read differently
DPI = 200
MAX_SIDE = 4000         # pixels. A poster is drawn smaller, so that it fits in memory
SURE = 0.88             # above: the page is upright and in this language, nothing else is tried
USABLE = 0.70           # below: the text of the page is not used at all
LINE = 0.50             # below: the line is left out, and the page is marked
# code -> (name, the language in RapidOCR, the file of its model). None: it is part of the package.
LANGUAGES = {"en": ("English", None, None),
             "hi": ("Hindi and other languages in Devanagari", "devanagari", "devanagari_PP-OCRv5_rec_mobile.onnx"),
             "ta": ("Tamil", "ta", "ta_PP-OCRv5_rec_mobile.onnx"),
             "te": ("Telugu", "te", "te_PP-OCRv5_rec_mobile.onnx")}
HOW = "pip install -r requirements-ocr.txt, then python -m app.ocr_setup, in the backend folder"
_FOREIGN = re.compile(r"[぀-ヿ㐀-鿿가-힯]")      # the English model also knows Chinese and guesses it for what it cannot read
_MIXED = re.compile(r"(?=\d*[0-9])(?=\d*[^\D0-9])\d{2,}")      # "9०": one number in two kinds of digits is a slip of the engine
# The engine often drops the spaces around a time of day: "from08:00to20:00". A time is put back between spaces.
_TIME_AFTER_WORD = re.compile(r"(?<=[^\W\d_])(?=[0-2]?\d:[0-5]\d(?!\d))")
_WORD_AFTER_TIME = re.compile(r"(?<=(?<!\d)[0-2]\d:[0-5]\d)(?=[^\W\d_])|(?<=(?<!\d)\d:[0-5]\d)(?=[^\W\d_])")
_BULLET = re.compile(r"^\s*(?:[-•▪◦●*·]|\(?\d{1,2}[.)]|\(?[a-z][.)]|[A-Z]{1,5}-\d+)\s*")


# ------------------------------------------------------------------ what this installation can do

def installed() -> bool:
    return all(find_spec(m) for m in ("rapidocr", "onnxruntime", "pypdfium2"))


def wanted(languages: str) -> list[str]:
    return [x for x in dict.fromkeys(p.strip().lower() for p in languages.split(",")) if x in LANGUAGES] or ["en"]


def state(on: bool, languages: str, models_dir: str) -> dict:
    """For the screens, and for the step: which languages can be read now, and what is missing."""
    ask = wanted(languages)
    have = [x for x in ask if LANGUAGES[x][2] is None or (Path(models_dir) / LANGUAGES[x][2]).is_file()]
    ready = on and installed() and bool(have)
    return {"on": on, "ready": ready, "languages": have if ready else [], "names": [LANGUAGES[x][0] for x in have] if ready else [],
            "missing": [LANGUAGES[x][0] for x in ask if x not in have], "how": HOW if on and (not ready or len(have) < len(ask)) else None}


# ------------------------------------------------------------------ which pages are scans

def _letters(text: str) -> int:
    return sum(ch.isalnum() for ch in text)


def garbled(text: str) -> bool:
    """A text layer that cannot be used: fonts without a mapping to letters, as some old PDF printers made them."""
    seen = [ch for ch in text if not ch.isspace()]
    bad = sum(ch == "�" or "" <= ch <= "" or ord(ch) < 32 for ch in seen)
    return len(seen) >= 20 and bad > len(seen) * 0.2


def pages_to_read(data: bytes, texts: list[str]) -> list[int]:
    """The numbers of the pages (from 1) whose text has to be read from the picture. `texts`: the text layer of every page."""
    if not any(_letters(t) < 150 or garbled(t) for t in texts):
        return []
    import pypdfium2 as pdfium
    out = []
    pdf = pdfium.PdfDocument(data)
    try:
        for n, (page, text) in enumerate(zip(pdf, texts), 1):
            letters = _letters(text)
            if garbled(text):
                out.append(n)
            elif letters < 150:
                w, h = page.get_size()
                covered, anything = 0.0, False
                for o in page.get_objects(max_depth=4):
                    anything = True
                    if o.type == pdfium.raw.FPDF_PAGEOBJ_IMAGE:
                        x0, y0, x1, y1 = o.get_bounds()
                        covered += max(0.0, min(x1, w) - max(x0, 0)) * max(0.0, min(y1, h) - max(y0, 0))
                # no text at all but something drawn, or only a stamp or page number over a picture of the page
                if (letters < 20 and anything and (letters == 0 or covered > 0)) or covered > w * h * 0.5:
                    out.append(n)
            page.close()
    finally:
        pdf.close()
    return out


# ------------------------------------------------------------------ reading one page

def picture(path: str, page: int, is_pdf: bool, dpi: int = DPI):
    """One page as an upright-as-stored colour picture (PIL)."""
    if is_pdf:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(path)
        try:
            p = pdf[page - 1]
            return p.render(scale=min(dpi / 72, MAX_SIDE / max(p.get_size()))).to_pil().convert("RGB")
        finally:
            pdf.close()
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)      # a phone stores how it was held
        if "A" in im.getbands() or "transparency" in im.info:
            im = im.convert("RGBA")
            im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im)
        im = im.convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        return im


@lru_cache(maxsize=4)
def _engine(language: str, models_dir: str, threads: int):
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
    _, lang, file = LANGUAGES[language]
    # Its check whether a line stands upside down is for Chinese: it turns lines of Hindi over, which then cannot be read.
    # `read_page` finds the direction of the whole page instead.
    params = {"Global.log_level": "critical", "Global.use_cls": False, "Global.text_score": 0.0,
              "EngineConfig.onnxruntime.intra_op_num_threads": threads}
    if lang:
        params |= {"Rec.lang_type": LangRec(lang), "Rec.ocr_version": OCRVersion.PPOCRV5, "Rec.model_type": ModelType.MOBILE,
                   "Rec.model_path": str(Path(models_dir) / file)}      # a path: nothing is downloaded while a step runs
    return RapidOCR(params=params)


def _find(image, models_dir: str, threads: int) -> tuple[list, list]:
    """Where lines of text are: their corners, and a small picture of each. The steps of the engine are called one by one, because
    as a whole it drops a line that it finds but cannot read, without saying so."""
    import numpy as np
    from rapidocr.utils.process_img import map_boxes_to_original
    e = _engine("en", models_dir, threads)
    original = e.load_img(np.asarray(image)[:, :, ::-1])
    img, record = e.preprocess_img(original)
    e.use_rec = False
    found, _, _, crops = e.run_ocr_steps(img, record)
    if found.boxes is None:
        return [], []
    boxes = map_boxes_to_original(found.boxes, record, *original.shape[:2])
    return [[[float(x), float(y)] for x, y in box] for box in boxes], crops


def _read(boxes: list, crops: list, language: str, models_dir: str, threads: int) -> list[dict]:
    """One entry for every line that was found, also when nothing could be read: then its score is 0."""
    if not boxes:
        return []
    r = _engine(language, models_dir, threads).recognize_txt(crops)
    out = []
    for box, text, score in zip(boxes, r.txts, r.scores, strict=True):
        text = _MIXED.sub(lambda m: "".join(str(int(ch)) for ch in m.group()), " ".join((text or "").split()))
        text = spaced_times(text)
        a, b = math.dist(box[0], box[1]), math.dist(box[0], box[3])
        room = max(a, b) / max(1.0, min(a, b))      # so many square letters fit; letters are narrower, so a full line has more
        bad = not text or _FOREIGN.search(text) or len(text) < 0.6 * room - 1
        out.append({"box": box, "text": text, "score": 0.0 if bad else float(score), "size": max(len(text), room)})
    return out


def spaced_times(text: str) -> str:
    """Put back the spaces the engine lost around a time of day: "from08:00to20:00" is "from 08:00 to 20:00"."""
    return _WORD_AFTER_TIME.sub(" ", _TIME_AFTER_WORD.sub(" ", text))


def confidence(lines: list[dict]) -> float:
    """Of a whole page. Long lines count more: a page number that is read well says little."""
    total = sum(x["size"] for x in lines)
    return sum(x["score"] * x["size"] for x in lines) / total if total else 0.0


def _standing(lines: list[dict]) -> int:
    return sum(math.dist(x["box"][0], x["box"][3]) > 1.5 * math.dist(x["box"][0], x["box"][1]) for x in lines)


def _unread(lines: list[dict]) -> bool:
    return any(x["score"] < 0.8 and x["size"] > 4 for x in lines)


def read_page(image, languages: list[str], models_dir: str, threads: int) -> dict:
    """{"confidence", "turned", "lines"}. The lines belong to the picture as it was turned."""

    def reading(turn: int) -> list[dict]:
        boxes, crops = _find(image.rotate(turn, expand=True) if turn else image, models_dir, threads)
        lines: list[dict] = []
        for x in languages:
            now = _read(boxes, crops, x, models_dir, threads)
            lines = [max(p, key=lambda i: i["score"]) for p in zip(lines, now)] if lines else now      # the better answer for each line
            if confidence(lines) >= SURE and not _unread(lines) or _standing(lines) > len(lines) / 2:
                break
        return lines

    tries = {0: reading(0)}
    if not tries[0]:
        return {"confidence": None, "turned": 0, "lines": []}      # nothing is written on it
    if _standing(tries[0]) > len(tries[0]) / 2:
        tries = {t: reading(t) for t in (90, 270)}
    elif confidence(tries[0]) < SURE:
        tries[180] = reading(180)
    turned = max(tries, key=lambda t: confidence(tries[t]))
    return {"confidence": round(confidence(tries[turned]), 3), "turned": turned, "lines": tries[turned]}


# ------------------------------------------------------------------ from lines to text

def _straight(lines: list[dict]) -> list[dict]:
    """Boxes as left, right, top, bottom and height, after taking out the slope of a page that went in at an angle."""
    wide = [x["box"] for x in lines if math.dist(x["box"][0], x["box"][1]) > 5 * math.dist(x["box"][0], x["box"][3])]
    a = median(math.atan2(b[1][1] - b[0][1], b[1][0] - b[0][0]) for b in wide) if wide else 0.0
    cos, sin = math.cos(-a), math.sin(-a)
    out = []
    for x in lines:
        pts = [(px * cos - py * sin, px * sin + py * cos) for px, py in x["box"]]
        h = math.dist(x["box"][0], x["box"][3])
        mid = sum(p[1] for p in pts) / 4
        out.append({"text": x["text"], "x0": min(p[0] for p in pts), "x1": max(p[0] for p in pts), "y": mid, "h": h})
    return out


def _columns(boxes: list[dict]) -> list[list[dict]]:
    """The page in reading order, as groups of boxes: one for normal pages, left then right for text in two columns."""
    left, right = min(b["x0"] for b in boxes), max(b["x1"] for b in boxes)
    best = None
    for k in range(35, 66):
        x = left + (right - left) * k / 100
        l, r = [b for b in boxes if b["x1"] <= x + 4], [b for b in boxes if b["x0"] >= x - 4]
        across = len(boxes) - len(l) - len(r)
        if min(len(l), len(r)) < 4 or across > len(boxes) * 0.4:
            continue
        # lines of running text fill their column; the cells of a table do not
        if median(b["x1"] - b["x0"] for b in l) < 0.6 * (x - left) or median(b["x1"] - b["x0"] for b in r) < 0.6 * (right - x):
            continue
        if best is None or across < best[0]:
            best = (across, x)
    if best is None:
        return [boxes]
    x, groups, band = best[1], [], []

    def close():
        for side in ([b for b in band if b["x1"] <= x + 4], [b for b in band if b["x1"] > x + 4]):
            if side:
                groups.append(side)
        band.clear()

    for b in sorted(boxes, key=lambda b: b["y"]):
        if b["x0"] < x - 4 and b["x1"] > x + 4:       # a title over both columns
            close()
            if groups and groups[-1][-1].get("across"):
                groups[-1].append({**b, "across": True})
            else:
                groups.append([{**b, "across": True}])
        else:
            band.append(b)
    close()
    return groups


def _rows(boxes: list[dict]) -> list[list[dict]]:
    rows: list[list[dict]] = []
    for b in sorted(boxes, key=lambda b: b["y"]):
        if rows and abs(b["y"] - sum(x["y"] for x in rows[-1]) / len(rows[-1])) < 0.5 * min(b["h"], rows[-1][0]["h"]):
            rows[-1].append(b)
        else:
            rows.append([b])
    return [sorted(r, key=lambda b: b["x0"]) for r in rows]


def arrange(lines: list[dict]) -> list[dict]:
    """[{"heading", "text"}] for one page."""
    if not lines:
        return []
    boxes = _straight(lines)
    usual = median(b["h"] for b in boxes)
    out = [{"heading": "", "text": ""}]
    for group in _columns(boxes):
        edge = max(b["x1"] for b in group)
        width = edge - min(b["x0"] for b in group)
        before = None      # the row above, when it was running text
        for i, row in enumerate(_rows(group)):
            text, last = "", None
            for b in row:
                text += ("" if last is None else " | " if b["x0"] - last["x1"] > 1.5 * usual else " ") + b["text"]
                last = b
            h, y = max(b["h"] for b in row), row[0]["y"]
            cells = " | " in text
            if not cells and h > 1.25 * usual and len(text) < 100 and not text.endswith((".", ";", ",")):
                if out[-1]["heading"] and not out[-1]["text"]:
                    out[-1]["heading"] += " " + text      # a heading on two lines
                else:
                    out.append({"heading": text, "text": ""})
                before = None
                continue
            # the same paragraph: the line above ran to the edge, this one follows closely and does not start a list item
            over = i == 0 and out[-1]["text"] and not re.search(r"[.:;!?।|]\s*$", out[-1]["text"]) and text[:1].islower()      # on into the next column
            joins = over or (before is not None and not cells and not _BULLET.match(text) and y - before["y"] < 2.1 * usual
                     and before["x1"] > edge - 0.2 * width)
            if joins:
                s = out[-1]["text"].rstrip("\n")
                out[-1]["text"] = (s[:-1] if re.search(r"[a-z]-$", s) and text[:1].islower() else s + " ") + text + "\n"
            else:
                out[-1]["text"] += text + "\n"
            before = None if cells else {"y": y, "x1": row[-1]["x1"]}
    return [s for s in out if s["heading"] or s["text"].strip()]


def jpeg(data: bytes, page: int, is_pdf: bool, turned: int = 0) -> bytes:
    """A page as a picture, for a person who compares it with the text."""
    import io
    import tempfile
    with tempfile.NamedTemporaryFile(prefix="docgen-page-") as f:
        f.write(data)
        f.flush()
        im = picture(f.name, page, is_pdf, dpi=110)
    im = im.rotate(turned, expand=True) if turned else im
    im.thumbnail((1400, 1400))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=80)
    return buf.getvalue()


def read_pages(path: str, pages: list[int], is_pdf: bool, languages: list[str], models_dir: str, threads: int) -> list[dict]:
    """[{"page", "confidence", "turned", "left_out", "sections", "error"}], one for each page."""
    out = []
    for n in pages:
        row = {"page": n, "confidence": None, "turned": 0, "left_out": 0, "sections": [], "error": None}
        try:
            r = read_page(picture(path, n, is_pdf), languages, models_dir, threads)
            good = [x for x in r["lines"] if x["score"] >= LINE]
            row |= {k: r[k] for k in ("confidence", "turned")} | {"left_out": len(r["lines"]) - len(good)}
            if r["confidence"] is not None and r["confidence"] >= USABLE:
                row["sections"] = arrange(good)
        except Exception as e:      # one broken page must not lose the others
            row["error"] = f"{type(e).__name__}: {e}"[:200]
        out.append(row)
    return out
