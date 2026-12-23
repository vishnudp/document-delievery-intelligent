/**
 * A document as a list of parts that a person can change one by one. The parts put together give back exactly the text
 * they came from, so whatever was not touched stays as it is, to the last space.
 */
export type Kind = "heading" | "text" | "table" | "image" | "code" | "rule" | "sources";
export interface Part { id: number; kind: Kind; text: string; /** The empty lines after it. */ gap: string; level?: number }

const FENCE = /^\s*(```|~~~)/;
const SOURCE = /^\[\^\d+\]:/;
const HEADING = /^(#{1,6})\s+/;
let next = 1;

function kindOf(first: string): Kind {
  if (FENCE.test(first)) return "code";
  if (HEADING.test(first)) return "heading";
  if (SOURCE.test(first)) return "sources";
  if (/^\s*\|/.test(first)) return "table";
  if (/^!\[[^\]]*\]\([^)]*\)\s*$/.test(first)) return "image";
  return /^(-{3,}|\*{3,})\s*$/.test(first) ? "rule" : "text";
}

export function split(markdown: string): Part[] {
  const lines = markdown.split("\n");
  const parts: Part[] = [];
  let i = 0;
  // empty lines before the first text belong to no part, so they become an empty one
  while (i < lines.length) {
    const start = i;
    const kind = lines[i].trim() ? kindOf(lines[i]) : "text";
    if (lines[i].trim()) {
      i++;
      if (kind === "code") {
        const fence = lines[start].match(FENCE)![1];
        while (i < lines.length && !lines[i].trimStart().startsWith(fence)) i++;
        if (i < lines.length) i++;
      } else if (kind !== "heading" && kind !== "rule") {
        while (i < lines.length && lines[i].trim() && !HEADING.test(lines[i]) && !FENCE.test(lines[i]) && (kind === "table") === /^\s*\|/.test(lines[i]) && (kind === "sources") === SOURCE.test(lines[i])) i++;
      }
    }
    const end = i;
    while (i < lines.length && !lines[i].trim()) i++;
    const more = i < lines.length;
    const text = lines.slice(start, end).join("\n");
    const gap = end === start ? lines.slice(start, i).join("\n") + (more ? "\n" : "") : (i > end || more ? "\n" : "") + lines.slice(end, i).join("\n") + (i > end && more ? "\n" : "");
    const h = kind === "heading" ? text.match(HEADING) : null;
    parts.push({ id: next++, kind, text, gap, ...(h ? { level: h[1].length } : {}) });
  }
  return parts;
}

export const join = (parts: Part[]) => parts.map((p) => p.text + p.gap).join("");

/** Parts written by a person, with an empty line after each. */
export const fresh = (markdown: string): Part[] => split(markdown.trim()).filter((p) => p.text.trim()).map((p) => ({ ...p, gap: "\n\n" }));

/** The list of sources at the end, with the line above it. It is kept up to date by itself. */
export function tail(parts: Part[]): number {
  let i = parts.length;
  while (i > 0 && parts[i - 1].kind === "sources") i--;
  return i < parts.length && i > 0 && parts[i - 1].kind === "rule" ? i - 1 : i;
}

export interface Section { id: number; title: string; from: number; to: number; level: number }

/** Where each section begins and ends: a title and everything up to the next title of the first two levels. */
export function sections(parts: Part[]): Section[] {
  const end = tail(parts);
  const out: Section[] = [];
  parts.slice(0, end).forEach((p, i) => {
    if (p.kind === "heading" && p.level! <= 2) out.push({ id: p.id, title: plain(p.text.replace(HEADING, "")), from: i, to: end, level: p.level! });
    else if (!out.length) out.push({ id: p.id, title: "Beginning", from: 0, to: end, level: 1 });
    if (out.length > 1 && out[out.length - 1].from === i) out[out.length - 2].to = i;
  });
  return out;
}

export const plain = (s: string) => s.replace(/\[\^\d+\]/g, "").replace(/[*_`]/g, "").trim();

/** `items` in place of `count` parts at `at`. There is always an empty line between two parts. */
export function replace(parts: Part[], at: number, count: number, items: Part[]): Part[] {
  const before = parts.slice(0, at);
  const last = before[before.length - 1];
  if (last && items.length && (last.gap.match(/\n/g) ?? []).length < 2) before[before.length - 1] = { ...last, gap: "\n\n" };
  return [...before, ...items, ...parts.slice(at + count)];
}

/* ---------------------------------------------------------------- tables */

/** The cells of one line of a table, as a person reads them. */
export function cells(line: string): string[] {
  const inner = line.trim().replace(/^\|/, "").replace(/(^|[^\\])\|$/, "$1");
  const out = [""];
  for (let i = 0; i < inner.length; i++) {
    if (inner[i] === "\\" && inner[i + 1] === "|") { out[out.length - 1] += "|"; i++; }
    else if (inner[i] === "|") out.push("");
    else out[out.length - 1] += inner[i];
  }
  return out.map((c) => c.trim().replace(/<br\s*\/?>/gi, "\n"));
}

export const row = (cs: string[]) => `| ${cs.map((c) => c.trim().replace(/\|/g, "\\|").replace(/\s*\n\s*/g, "<br>")).join(" | ")} |`;

/** The lines of a table: titles, the line below them, rows. Null when it is not a complete table. */
export function table(text: string): { head: string[]; rows: string[][] } | null {
  const lines = text.split("\n");
  return lines.length > 1 && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[1]) ? { head: cells(lines[0]), rows: lines.slice(2).map(cells) } : null;
}

/** Change (`cs`), remove (null) or add (`add`) one row. The other lines stay exactly as they were. */
export function changeRow(text: string, i: number, cs: string[] | null, add = false): string {
  const lines = text.split("\n");
  lines.splice(i + 2, add ? 0 : 1, ...(cs ? [row(cs)] : []));
  return lines.join("\n");
}
