"""Reading CSV and XLSX files safely, without extra libraries.

XLSX is a zip of XML parts. Only what is needed is read: the workbook (sheet names), the shared strings and one sheet. The
cached value of a cell is used; a formula is never evaluated, macros and external links are never followed. A formula without
a cached value is reported. Limits on the file size, the size of every part, rows and columns keep a hostile file small.
`.xls` (the old binary format) is not read: save it as .xlsx.

Anything written back out (the error report) is escaped against formula injection (cells starting with = + - @ tab or CR).
"""
from __future__ import annotations

import csv
import io
import posixpath
import re
import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

from fastapi import HTTPException

MAX_FILE = 10 * 1024 * 1024
MAX_PART = 60 * 1024 * 1024          # unpacked size of one XML part
MAX_ROWS = 5000
MAX_COLS = 100
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "rel": "http://schemas.openxmlformats.org/package/2006/relationships"}


@dataclass
class Table:
    columns: list[str]
    rows: list[dict[str, str]]                  # header -> text of the cell; row numbers start at 2
    sheets: list[str] = field(default_factory=list)
    sheet: str = ""
    notes: list[str] = field(default_factory=list)


def read(name: str, data: bytes, sheet: str | None = None) -> Table:
    if len(data) > MAX_FILE:
        raise HTTPException(413, f"The file is larger than {MAX_FILE // (1024 * 1024)} MB.")
    low = name.lower()
    if low.endswith(".xls"):
        raise HTTPException(422, "Old .xls files are not read. Open the file and save it as .xlsx or .csv.")
    if low.endswith((".xlsx", ".xlsm")) or data[:2] == b"PK":
        return _xlsx(data, sheet)
    if low.endswith((".csv", ".txt")):
        return _csv(data)
    raise HTTPException(422, "Upload a .xlsx or .csv file.")


def _table(grid: list[list[str]], notes: list[str]) -> Table:
    while grid and not any(c.strip() for c in grid[0]):
        grid.pop(0)
    if not grid:
        raise HTTPException(422, "The sheet is empty.")
    head = [c.strip() for c in grid[0]][:MAX_COLS]
    seen: dict[str, int] = {}
    columns = []
    for i, h in enumerate(head):
        h = h or f"Column {i + 1}"
        if h in seen:
            seen[h] += 1
            h = f"{h} ({seen[h]})"
        else:
            seen[h] = 1
        columns.append(h)
    body = grid[1:]
    if len(body) > MAX_ROWS:
        raise HTTPException(413, f"The sheet has more than {MAX_ROWS} rows. Split it, or upload one period at a time.")
    rows = []
    for r in body:
        cells = {c: (r[i].strip() if i < len(r) else "") for i, c in enumerate(columns)}
        rows.append(cells)
    if len(grid[0]) > MAX_COLS:
        notes.append(f"Only the first {MAX_COLS} columns are read.")
    return Table(columns, rows, notes=notes)


def _csv(data: bytes) -> Table:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    grid = [row for row in csv.reader(io.StringIO(text), dialect)][: MAX_ROWS + 2]
    t = _table(grid, [])
    t.sheets, t.sheet = ["CSV"], "CSV"
    return t


def _part(z: zipfile.ZipFile, path: str) -> bytes | None:
    try:
        info = z.getinfo(path)
    except KeyError:
        return None
    if info.file_size > MAX_PART:
        raise HTTPException(413, "A part of the workbook is too large.")
    return z.read(info)


def _xml(raw: bytes) -> ET.Element:
    if b"<!DOCTYPE" in raw[:2000] or b"<!ENTITY" in raw[:2000]:
        raise HTTPException(422, "The workbook contains declarations that are not allowed.")
    return ET.fromstring(raw)


def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _xlsx(data: bytes, want: str | None) -> Table:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise HTTPException(422, "The file is not a valid .xlsx workbook.") from e
    with z:
        if sum(i.file_size for i in z.infolist()) > 4 * MAX_PART:
            raise HTTPException(413, "The workbook is too large when unpacked.")
        wb = _part(z, "xl/workbook.xml")
        if wb is None:
            raise HTTPException(422, "The file is not a valid .xlsx workbook.")
        rels = {r.get("Id"): r.get("Target") for r in _xml(_part(z, "xl/_rels/workbook.xml.rels") or b"<r/>").findall("rel:Relationship", NS)}
        sheets = []
        node = _xml(wb).find("m:sheets", NS)
        for s in (list(node) if node is not None else []):
            target = rels.get(s.get(f"{{{NS['r']}}}id"), "")
            target = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
            sheets.append((s.get("name"), target, s.get("state", "visible")))
        visible = [s for s in sheets if s[2] == "visible"] or sheets
        if not visible:
            raise HTTPException(422, "The workbook has no sheets.")
        chosen = next((s for s in sheets if s[0] == want), None) if want else visible[0]
        if chosen is None:
            raise HTTPException(422, f"There is no sheet called {want}.")
        shared = []
        if (ss := _part(z, "xl/sharedStrings.xml")) is not None:
            for si in _xml(ss).findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        raw = _part(z, chosen[1])
        if raw is None:
            raise HTTPException(422, f"The sheet {chosen[0]} cannot be read.")
        notes: list[str] = []
        if any(n.endswith("vbaProject.bin") for n in z.namelist()):
            notes.append("The workbook contains macros. They were not run.")
        if any(n.startswith("xl/externalLinks/") for n in z.namelist()):
            notes.append("The workbook links to other files. The links were not followed; the values stored in this file are used.")
        grid: list[list[str]] = []
        no_value = 0
        for r in _xml(raw).iter(f"{{{NS['m']}}}row"):
            idx = int(r.get("r", len(grid) + 1)) - 1
            if idx > MAX_ROWS + 1:
                raise HTTPException(413, f"The sheet has more than {MAX_ROWS} rows. Split it, or upload one period at a time.")
            while len(grid) <= idx:
                grid.append([])
            cells = grid[idx]
            for c in r.findall("m:c", NS):
                i = _col(c.get("r", "A1")) if c.get("r") else len(cells)
                if i >= MAX_COLS + 1:
                    continue
                t, v, f = c.get("t", "n"), c.find("m:v", NS), c.find("m:f", NS)
                if t == "s" and v is not None:
                    text = shared[int(v.text)] if v.text and v.text.isdigit() and int(v.text) < len(shared) else ""
                elif t == "inlineStr":
                    text = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
                elif t == "b":
                    text = "TRUE" if v is not None and v.text == "1" else "FALSE"
                else:
                    text = v.text if v is not None and v.text is not None else ""
                    if t == "n" and text and re.fullmatch(r"-?\d+\.0+", text):
                        text = text.split(".")[0]
                if f is not None and (v is None or v.text is None):
                    no_value += 1
                while len(cells) <= i:
                    cells.append("")
                cells[i] = text
        if no_value:
            notes.append(f"{no_value} cell(s) hold a formula without a stored value; they are read as empty. Open and save the file in Excel to store the values.")
        t = _table(grid, notes)
        t.sheets, t.sheet = [s[0] for s in visible], chosen[0]
        return t


def safe_cell(v) -> str:
    """For a CSV the app writes: a cell that a spreadsheet would run as a formula is made plain text."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def write_csv(rows: list[list]) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    for r in rows:
        w.writerow([safe_cell(c) for c in r])
    return out.getvalue()
