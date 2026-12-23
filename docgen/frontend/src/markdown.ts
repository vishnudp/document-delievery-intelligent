import DOMPurify from "dompurify";
import { marked } from "marked";

/**
 * Generated markdown to safe HTML. Footnote citations ([^3]) become superscript links to a "Sources" list,
 * and relative diagram images are loaded from `diagramBase`.
 */
export function markdownToHtml(markdown: string, diagramBase?: string): string {
  const defs: string[] = [];
  const body = markdown
    .split("\n")
    .filter((line) => {
      const m = line.match(/^\[\^(\d+)\]:\s*(.*)$/);
      if (m) defs[Number(m[1])] = m[2];
      return !m;
    })
    .join("\n")
    .replace(/\n---\n*$/, "\n")
    .replace(/\[\^(\d+)\]/g, (_, n) => `<sup class="fn"><a href="#src-${n}" title="${(defs[Number(n)] ?? "").replace(/"/g, "&quot;")}">${n}</a></sup>`);
  let out = marked.parse(body, { async: false, gfm: true }) as string;
  const list = defs.map((d, i) => (d ? `<li id="src-${i}" value="${i}">${marked.parseInline(d, { async: false })}</li>` : "")).join("");
  if (list) out += `<section class="md-sources"><details><summary>Sources (${defs.filter(Boolean).length})</summary><ol>${list}</ol></details></section>`;
  if (diagramBase) out = out.replace(/(<img[^>]+src=")diagrams\/([^"]+)"/g, (_, a, f) => `${a}${diagramBase}${encodeURIComponent(f)}"`);
  return DOMPurify.sanitize(out, { ADD_ATTR: ["target"] });
}

/** One part of a document. Its citations show their source (`sources`: number -> text) when the pointer rests on them. */
export function partToHtml(markdown: string, sources: Map<string, string>, diagramBase?: string): string {
  const body = markdown.replace(/\[\^(\d+)\]/g, (_, n) => `<sup class="fn" title="${(sources.get(n) ?? "No source listed").replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;")}">${n}</sup>`);
  let out = marked.parse(body, { async: false, gfm: true }) as string;
  if (diagramBase) out = out.replace(/(<img[^>]+src=")diagrams\/([^"]+)"/g, (_, a, f) => `${a}${diagramBase}${encodeURIComponent(f)}"`);
  return DOMPurify.sanitize(out);
}

/* ---------------------------------------------------------------- diagrams */

const drawn = new Map<string, Promise<string>>();
let seq = 0;

const toDataUri = (svg: string) => `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;

async function draw(code: string): Promise<string> {
  const { default: mermaid } = await import("mermaid"); // large: loaded only when a page has a diagram to draw
  // Plain SVG text (no embedded HTML), so the result also works as an image file.
  mermaid.initialize({ startOnLoad: false, securityLevel: "strict", htmlLabels: false, flowchart: { htmlLabels: false } });
  const { svg } = await mermaid.render(`mmd-${++seq}`, code);
  // Mermaid sizes to its container (width 100%); an image needs its own size.
  const box = svg.match(/viewBox="[-\d.]+ [-\d.]+ ([\d.]+) ([\d.]+)"/);
  return toDataUri(box ? svg.replace(/width="100%"/, `width="${Math.ceil(Number(box[1]))}" height="${Math.ceil(Number(box[2]))}"`) : svg);
}

/** Mermaid code to an image address. Each diagram is drawn once per page load. */
export function diagramImage(code: string): Promise<string> {
  let p = drawn.get(code);
  if (!p) {
    p = draw(code);
    p.catch(() => drawn.delete(code));
    drawn.set(code, p);
  }
  return p;
}

/** Replace Mermaid code blocks under `root` with images. A block that cannot be drawn keeps its code and says why. */
export async function drawDiagrams(root: ParentNode): Promise<void> {
  await Promise.all([...root.querySelectorAll("pre > code.language-mermaid")].map(async (code) => {
    const pre = code.parentElement!;
    const doc = pre.ownerDocument;
    try {
      const src = await diagramImage(code.textContent ?? "");
      const img = doc.createElement("img");
      img.src = src;
      img.alt = "Diagram";
      pre.replaceWith(img);
    } catch (e) {
      const note = doc.createElement("p");
      note.textContent = `This diagram could not be drawn: ${(e as Error).message.split("\n")[0]}`;
      pre.before(note);
    }
  }));
}

/* ---------------------------------------------------------------- download */

const PAGE_CSS = `body{font:15px/1.6 system-ui,sans-serif;color:#19223d;max-width:850px;margin:2rem auto;padding:0 1rem}
h1{font-size:1.6rem}h2{font-size:1.15rem;margin-top:1.8rem}table{border-collapse:collapse;width:100%;font-size:.9rem}
td,th{border:1px solid #d9dde6;padding:.4rem .6rem;text-align:left;vertical-align:top}img{max-width:100%;height:auto}
pre{background:#f5f6f8;padding:.7rem;overflow-x:auto;font-size:.8rem;white-space:pre-wrap}
blockquote{margin:.75rem 0;padding-left:.75rem;border-left:3px solid #d9dde6}.md-sources{font-size:.85rem}`;

export function saveBlob(name: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

const asDataUri = (b: Blob) => new Promise<string>((done, failed) => {
  const r = new FileReader();
  r.onload = () => done(r.result as string);
  r.onerror = () => failed(r.error);
  r.readAsDataURL(b);
});

/** Save a document as one HTML file with its diagrams inside, readable (and printable to PDF) without this app. */
export async function downloadHtml(name: string, title: string, markdown: string, diagramBase: string) {
  const doc = new DOMParser().parseFromString(markdownToHtml(markdown, diagramBase), "text/html");
  doc.querySelector(".md-sources details")?.setAttribute("open", "");     // a link to a closed list would lead nowhere in print
  await drawDiagrams(doc);
  await Promise.all([...doc.querySelectorAll("img")].map(async (img) => {
    const src = img.getAttribute("src") ?? "";
    if (/^(data|https?|blob):/.test(src)) return;
    const r = await fetch(src);
    if (!r.ok) throw new Error(`The diagram '${img.alt}' could not be loaded, so the file was not saved.`);
    img.setAttribute("src", src.split("?")[0].endsWith(".svg") || r.headers.get("content-type")?.includes("svg") ? toDataUri(await r.text()) : await asDataUri(new Blob([await r.arrayBuffer()], { type: /\.webp(\?|$)/.test(src) ? "image/webp" : r.headers.get("content-type") ?? "image/png" })));
  }));
  const head = doc.createElement("title");
  head.textContent = title;
  const page = `<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">${head.outerHTML}<style>${PAGE_CSS}</style></head><body>${doc.body.innerHTML}</body></html>\n`;
  saveBlob(name, new Blob([page], { type: "text/html" }));
}
