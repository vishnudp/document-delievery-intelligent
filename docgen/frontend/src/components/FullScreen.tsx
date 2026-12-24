import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

/** A panel that slides in from the right, over the page. Esc, Close or a click beside it shuts it. */
export function SidePanel({ title, subtitle, tools, onClose, children }: {
  title: string; subtitle?: ReactNode; tools?: ReactNode; onClose: () => void; children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  // on the page itself, not inside the line that holds its link: it takes none of that line's styles (alignment, font size)
  return createPortal(
    <dialog ref={ref} className="sidepanel" aria-label={title} onClose={onClose}
      onClick={(e) => { if (e.target === ref.current) ref.current?.close(); }}>
      <div className="sidepanel__head">
        <div className="sidepanel__title"><h1>{title}</h1>{subtitle && <p className="muted small">{subtitle}</p>}</div>
        <div className="sidepanel__tools">
          {tools}
          <button type="button" className="cta-pill cta-pill--quiet" autoFocus onClick={() => ref.current?.close()}><CtaLabel icon="close" text="Close" /></button>
        </div>
      </div>
      <div className="sidepanel__body">{children}</div>
    </dialog>, document.body);
}

const ICONS = {
  eye: "M12 5C6.5 5 2.3 8.6 1 12c1.3 3.4 5.5 7 11 7s9.7-3.6 11-7c-1.3-3.4-5.5-7-11-7Zm0 11.5a4.5 4.5 0 1 1 0-9 4.5 4.5 0 0 1 0 9Zm0-2.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z",
  download: "M11 3h2v9.2l3.3-3.3 1.4 1.4L12 16 6.3 10.3l1.4-1.4L11 12.2V3ZM4 18h16v2H4v-2Z",
  close: "M6.4 5 12 10.6 17.6 5 19 6.4 13.4 12l5.6 5.6-1.4 1.4-5.6-5.6L6.4 19 5 17.6l5.6-5.6L5 6.4 6.4 5Z",
};

/** The inside of a pill button (class cta-pill, or preview-cta): an icon and its words. */
export function CtaLabel({ icon, text }: { icon: keyof typeof ICONS; text: string }) {
  return <><svg className="preview-cta__icon" viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" focusable="false">
    <path d={ICONS[icon]} fill="currentColor" /></svg><span>{text}</span></>;
}

/** The look of every preview button: a pill with an eye. */
export function PreviewLabel({ text }: { text: string }) {
  return <CtaLabel icon="eye" text={text} />;
}

/** A link that opens content in the side panel. */
export function FullViewButton({ title, subtitle, className = "preview-cta", label = "Preview", children }: {
  title: string; subtitle?: ReactNode; className?: string; label?: string; children: () => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className={className} onClick={() => setOpen(true)}><PreviewLabel text={label} /></button>
      {open && <SidePanel title={title} subtitle={subtitle} onClose={() => setOpen(false)}>{children()}</SidePanel>}
    </>
  );
}

/** The notes of a meeting in the side panel, as they were recorded, with line numbers. */
export function NotesPreview({ title, load, label = "Preview notes" }: { title: string; load: () => Promise<string>; label?: string }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (open && text === null) load().then(setText).catch((e) => setError((e as Error).message));
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <>
      <button type="button" className="preview-cta" aria-label={`${label}: ${title}`} onClick={() => setOpen(true)}><PreviewLabel text={label} /></button>
      {open && (
        <SidePanel title={title} subtitle="Meeting notes, as recorded" onClose={() => setOpen(false)}>
          {error && <div className="notice notice--error" role="alert">{error}</div>}
          {text === null ? !error && <p className="muted">Loading…</p>
            : !text.trim() ? <p className="muted">These notes are empty.</p>
              : <ol className="notes-preview__lines">{text.split("\n").map((ln, i) => <li key={i}>{ln || "\u00a0"}</li>)}</ol>}
        </SidePanel>
      )}
    </>
  );
}
