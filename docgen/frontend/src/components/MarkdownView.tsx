import { useEffect, useMemo, useRef, useState } from "react";
import { diagramImage, drawDiagrams, markdownToHtml } from "../markdown";

/** Rendered markdown; Mermaid blocks (diagrams not yet rendered to files) are drawn as images. */
export function MarkdownView({ markdown, diagramBase }: { markdown: string; diagramBase?: string }) {
  const html = useMemo(() => discussed(markdownToHtml(markdown, diagramBase)), [markdown, diagramBase]);
  // memoised: a new object would make React reset the content and undo the drawn diagrams
  const content = useMemo(() => ({ __html: html }), [html]);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { if (ref.current) void drawDiagrams(ref.current); }, [html]);
  return <div className="md" ref={ref} dangerouslySetInnerHTML={content} onClick={(e) => {
    const a = (e.target as HTMLElement).closest<HTMLAnchorElement>('a[href^="#src-"]');
    const to = a && ref.current?.querySelector(`[id="${a.getAttribute("href")!.slice(1)}"]`);
    if (!to) return;
    e.preventDefault();     // the address of the app stays as it is
    to.closest("details")?.setAttribute("open", "");
    to.scrollIntoView({ block: "center", behavior: "smooth" });
  }} />;
}

/** One Mermaid diagram as an image. */
export function MermaidImage({ code, title }: { code: string; title: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let on = true;
    setSrc(null);
    setError(null);
    diagramImage(code).then((s) => { if (on) setSrc(s); }).catch((e) => { if (on) setError((e as Error).message.split("\n")[0]); });
    return () => { on = false; };
  }, [code]);
  if (error) return <><p className="small bad">This diagram could not be drawn: {error}</p><pre className="md-source">{code}</pre></>;
  return src ? <img src={src} alt={title} /> : <p className="muted small">Drawing the diagram…</p>;
}

/** What changed after a discussion is marked in yellow: requirements reworded or added by the reviewer, questions answered before the
 * approval, contradictions decided (docbuild.py writes these phrases). */
const DISCUSSED = /wording edited by the reviewer|Answer \(answered|Not needed: |was kept; the other version was rejected|This adds requirement/;
function discussed(html: string): string {
  const mark = (tag: string) => (all: string, attrs: string, body: string) =>
    DISCUSSED.test(body) ? `<${tag}${attrs} class="md-discussed">${body}</${tag}>` : all;
  return html.replace(/<tr([^>]*)>((?:(?!<\/tr>)[\s\S])*)<\/tr>/g, mark("tr")).replace(/<li([^>]*)>((?:(?!<\/li>)[\s\S])*)<\/li>/g, mark("li"));
}
