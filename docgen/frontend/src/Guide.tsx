import { useEffect, useRef, useState } from "react";
import { MarkdownView } from "./components/MarkdownView";
import "./docs.css";
import source from "./guide/how-to-use.md?raw";
import { downloadHtml } from "./markdown";

// The pictures in guide/img show a demo project with made-up data: this page needs no account
const PICTURES = import.meta.glob("./guide/img/*.{webp,svg}", { query: "?url", import: "default", eager: true }) as Record<string, string>;
/** Points img/… in a guide's Markdown at the built pictures. */
export const withPictures = (md: string) => md.replace(/\]\(img\/([\w.-]+)\)/g, (all, f) => (PICTURES[`./guide/img/${f}`] ? `](<${PICTURES[`./guide/img/${f}`]}>)` : all));
const text = withPictures(source);

/** How to use the app. The text is guide/how-to-use.md. */
export const Guide = () => <GuidePage text={text} file="how-to-use.html" title="How to use the documentation pipeline" />;

export function GuidePage({ text, file, title }: { text: string; file: string; title: string }) {
  const body = useRef<HTMLDivElement>(null);
  const [outline, setOutline] = useState<{ id: string; text: string; sub: boolean }[]>([]);
  useEffect(() => {
    setOutline([...(body.current?.querySelectorAll<HTMLElement>("h2, h3") ?? [])].map((h, i) => {
      h.id = `guide-${i}`;
      return { id: h.id, text: h.textContent ?? "", sub: h.tagName === "H3" };
    }));
  }, []);
  return (
    <main className="main guide">
      <div className="site__body">
        <article>
          <p className="site__meta small"><button type="button" className="link" onClick={() => void downloadHtml(file, title, text, "")}>Download this guide (HTML)</button></p>
          <div ref={body}><MarkdownView markdown={text} diagramBase="" /></div>
        </article>
        <nav className="site__outline" aria-label="On this page">
          <h2>On this page</h2>
          <ul>{outline.map((h) => <li key={h.id} className={h.sub ? "is-sub" : ""}><button type="button" className="link"
            onClick={() => document.getElementById(h.id)?.scrollIntoView({ block: "start", behavior: "smooth" })}>{h.text}</button></li>)}</ul>
        </nav>
      </div>
    </main>
  );
}
