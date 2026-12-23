"""Draws the diagrams of the documents as images, at the start of the document check (step 14).

Every Mermaid diagram in the latest documents is rendered to SVG with the Mermaid CLI, checked (the file must
exist and be an SVG), and embedded in place of the Mermaid source. Identical diagrams are rendered once. The CLI
is a development dependency of the frontend, so `npm install` there is enough; it draws with the Chrome or
Chromium already on the machine. If it is missing or a diagram fails, the document keeps the Mermaid source, which
the app still draws in the browser, and the problem is reported.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
from pathlib import Path

from sqlalchemy import select

from app.domain import docbuild
from app.domain.storage import run_dir
from app.models import DocumentVersion
from app.pipeline.context import StageContext


FRONTEND_CLI = Path(__file__).resolve().parents[3] / "frontend" / "node_modules" / ".bin" / "mmdc"
BROWSERS = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser", "microsoft-edge")
# Plain SVG text instead of embedded HTML: it shows in every image viewer, not only in browsers.
MERMAID_CONFIG = {"htmlLabels": False, "flowchart": {"htmlLabels": False}}


def find_cli(name: str) -> str | None:
    return shutil.which(name) or (str(FRONTEND_CLI) if FRONTEND_CLI.exists() else None)


def cli_config(out_dir: Path, puppeteer: str | None) -> list[str]:
    """Arguments naming the Mermaid config and, unless one is set or Puppeteer has its own, the installed browser."""
    mm = out_dir / "mermaid-config.json"
    mm.write_text(json.dumps(MERMAID_CONFIG), encoding="utf-8")
    args = ["-c", str(mm)]
    if puppeteer:
        return [*args, "-p", puppeteer]
    browser = None if os.environ.get("PUPPETEER_EXECUTABLE_PATH") else next(filter(None, map(shutil.which, BROWSERS)), None)
    if browser:
        pp = out_dir / "puppeteer-config.json"
        pp.write_text(json.dumps({"executablePath": browser}), encoding="utf-8")
        args += ["-p", str(pp)]
    return args


async def render_one(cli: str, config: list[str], mermaid: str, out_dir, name: str) -> tuple[str, str | None]:
    out = out_dir / name
    if out.exists() and out.stat().st_size > 100:
        return "rendered", None
    src = out_dir / (name + ".mmd")
    src.write_text(mermaid, encoding="utf-8")
    args = [cli, "-i", str(src), "-o", str(out), "-b", "white", "-q", *config]
    try:
        proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        _, err = await asyncio.wait_for(proc.communicate(), timeout=120)
    except asyncio.TimeoutError:
        proc.kill()
        return "failed", "Rendering took longer than 2 minutes."
    except OSError as e:
        return "failed", f"Could not start the Mermaid CLI: {e}"
    finally:
        src.unlink(missing_ok=True)
    if proc.returncode != 0 or not out.exists():
        msg = (err or b"").decode(errors="replace").strip().splitlines()
        return "failed", (next((ln for ln in msg if "rror" in ln), msg[0]) if msg else f"exit code {proc.returncode}")[:300]
    if out.suffix == ".png":
        return "rendered", None
    head = out.read_text(encoding="utf-8", errors="replace")[:400]
    if "<svg" not in head:
        out.unlink(missing_ok=True)
        return "failed", "The renderer did not produce an SVG."
    return "rendered", None


async def draw(ctx: StageContext) -> tuple[dict, list[str]]:
    """Counts, and what a person has to know. A diagram that is drawn already is not drawn again."""
    c = ctx.container
    s = c.settings
    counts = {"total": 0, "rendered": 0, "failed": 0, "not_rendered": 0}
    out_dir, docs = run_dir(ctx.run_id, "diagrams"), []
    with c.session_factory() as db:
        for v in db.scalars(select(DocumentVersion).where(DocumentVersion.run_id == ctx.run_id, DocumentVersion.is_latest.is_(True))):
            counts["total"] += len(v.diagrams)
            if v.diagrams and all(d.get("status") == "rendered" and (out_dir / str(d.get("svg"))).exists() for d in v.diagrams) and "```mermaid" not in v.markdown:
                counts["rendered"] += len(v.diagrams)
            elif v.diagrams:
                docs.append((v.id, v.title, [dict(d) for d in v.diagrams]))
    total = sum(len(d[2]) for d in docs)
    if not total:
        return counts, []
    cli = find_cli(s.mermaid_cli)
    config = cli_config(out_dir, s.mermaid_puppeteer_config) if cli else []
    ctx.progress(f"Drawing {total} diagram(s) in {len(docs)} document(s)"
                 + ("" if cli else f"; the Mermaid CLI ('{s.mermaid_cli}') is not installed, so only the app draws them"),
                 pct=3, level="info" if cli else "warning")
    sem = asyncio.Semaphore(max(1, s.render_concurrency))
    done, failed = 0, []

    async def one_doc(vid, title, diags):
        nonlocal done
        for d in diags:
            if not d["mermaid"]:        # a picture of a screen: there is nothing to draw
                counts[d["status"]] += 1
                done += 1
                continue
            name = f"{d['key']}-{hashlib.sha1(d['mermaid'].encode()).hexdigest()[:10]}.svg"
            if not cli:
                d.update(status="not_rendered", svg=None, error="Mermaid CLI not installed")
            else:
                async with sem:
                    st, err = await render_one(cli, config, d["mermaid"], out_dir, name)
                d.update(status=st, svg=name if st == "rendered" else None, error=err)
                if err:
                    failed.append(f"{title}, {d['title']}: {err}")
            counts[d["status"]] += 1
            done += 1
            if cli:
                ctx.progress(f"Diagram {done} of {total}: {title}, {d['title']}" + (" could not be drawn" if d["error"] else ""),
                             pct=3 + 35 * done / total, level="warning" if d["error"] else "info")
        with c.session_factory() as db:
            v = db.get(DocumentVersion, vid)
            v.diagrams = diags
            files = {d["key"]: f"diagrams/{d['svg']}" for d in diags if d["status"] == "rendered"}
            if v.origin != "human":
                v.markdown = docbuild.render(v.title, v.content, files)
            db.commit()

    await asyncio.gather(*(one_doc(*d) for d in docs))
    warnings = []
    if failed:
        warnings.append(f"{len(failed)} diagram(s) could not be drawn and stay as Mermaid code in the files. For example {failed[0]}")
    if counts["not_rendered"]:
        warnings.append("The Mermaid CLI is not installed on the server, so the published files keep diagrams as Mermaid "
                        "code. Previews in this app still show them as images. Run npm install in the frontend folder, "
                        "then run this step again to put images in the files.")
    return counts, warnings
