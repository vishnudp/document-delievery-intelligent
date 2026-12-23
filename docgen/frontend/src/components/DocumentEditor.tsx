import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import { changeRow, fresh, join, plain, replace, sections, split, table, tail, type Part } from "../editing";
import { partToHtml } from "../markdown";
import { STATUS_TEXT } from "../status";
import type { DocFull } from "../types";
import { useLoad } from "./useLoad";

/** What is open: a part, one row of a table (`row`; `add`: a new one at that place), or a new part or section after `id`. */
type Open = { id: number; row?: number; add?: boolean } | { after: number; section?: boolean } | null;

/** Change the text of a document part by part and save it as the next version. No model is asked. */
export function DocumentEditor({ doc, onClose, onSaved }: {
  doc: { id: string; run_id: string; title: string }; onClose: () => void; /** The new version is there. The editor shows what happened until it is closed. */ onSaved: (saved: DocFull) => void | Promise<void>;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const { data, error } = useLoad(() => api.document(doc.run_id, doc.id), [doc.id]);
  const [parts, setParts] = useState<Part[]>([]);
  const [past, setPast] = useState<Part[][]>([]);
  const [at, setAt] = useState<number | null>(null);
  const [open, setOpen] = useState<Open>(null);
  const [raw, setRaw] = useState<string | null>(null);      // the whole text in one field
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [leaving, setLeaving] = useState(false);
  const [saved, setSaved] = useState<DocFull | null>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  useEffect(() => { if (data) { const p = split(data.markdown); setParts(p); setAt(sections(p)[1]?.id ?? p[0]?.id ?? null); } }, [data]);

  const text = raw ?? join(parts);
  const dirty = !!data && !saved && text !== data.markdown;
  const unsaved = dirty || open !== null;
  useEffect(() => {
    if (!unsaved || saved) return;
    const stay = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", stay);
    return () => window.removeEventListener("beforeunload", stay);
  }, [unsaved, saved]);

  const list = useMemo(() => sections(parts), [parts]);
  const sources = useMemo(() => new Map(parts.slice(tail(parts)).flatMap((p) => p.text.split("\n")).flatMap((l) => {
    const m = l.match(/^\[\^(\d+)\]:\s*(.*)$/);
    return m ? [[m[1], m[2].replace(/\\\|/g, "|")] as const] : [];
  })), [parts]);
  const section = list.find((s) => s.id === at) ?? list[0];
  const base = `/api/runs/${doc.run_id}/diagrams/`;

  const change = (next: Part[], show?: number) => { setPast([...past, parts]); setParts(next); setOpen(null); if (show !== undefined) setAt(show); };
  const where = (id: number) => parts.findIndex((p) => p.id === id);
  const undo = () => { setParts(past[past.length - 1]); setPast(past.slice(0, -1)); setOpen(null); };
  const write = (id: number, t: string) => {
    const i = where(id), items = fresh(t);
    if (items.length) items[items.length - 1] = { ...items[items.length - 1], gap: parts[i].gap };
    change(replace(parts, i, 1, items), id === section?.id && items.length ? items[0].id : undefined);
  };
  const remove = (from: number, count: number) => {
    const next = replace(parts, from, count, []);
    change(next, section && where(section.id) >= from && where(section.id) < from + count ? (sections(next).filter((s) => s.from <= from).pop()?.id) : undefined);
  };
  const insert = (after: number, t: string, isSection?: boolean) => {
    const items = fresh(t);
    if (items.length) change(replace(parts, after, 0, items), isSection ? items[0].id : undefined);
    else setOpen(null);
  };
  const toRaw = () => { setRaw(join(parts)); setOpen(null); };
  const toParts = () => { if (raw !== join(parts)) { const p = split(raw!); setPast([...past, parts]); setParts(p); setAt(sections(p)[0]?.id ?? null); } setRaw(null); };
  const close = () => { if (unsaved && !saved) setLeaving(true); else ref.current?.close(); };

  async function save(approve: boolean) {
    setBusy(true); setProblem(null);
    try {
      const v = await api.editDocument(doc.run_id, doc.id, text, comment.trim(), approve);
      setSaved(v); setLeaving(false);
      await onSaved(v);
    } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }

  const unfinished = open !== null;
  const errors = saved?.issues.filter((i) => i.severity === "error") ?? [];
  return (
    <dialog ref={ref} className="library editor" aria-label={`Edit ${doc.title}`} onClose={onClose} onCancel={(e) => { if (unsaved && !saved) { e.preventDefault(); setLeaving(true); } }}>
      <div className="library__head">
        <div>
          <h1>{doc.title}</h1>
          <p className="muted small">{data ? `Version ${data.version}, ${STATUS_TEXT[data.status].toLowerCase()}. ` : ""}Saving makes a new version and keeps this one. No AI model is used.</p>
        </div>
        <div className="library__tools">
          {data?.can_edit && !saved && <>
            <button type="button" className="secondary" disabled={!past.length || raw !== null} onClick={undo}>Undo</button>
            <button type="button" className="secondary" disabled={unfinished} onClick={raw === null ? toRaw : toParts}>{raw === null ? "Edit as one text" : "Edit part by part"}</button>
          </>}
          <button type="button" className="secondary" onClick={close}>Close</button>
        </div>
      </div>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && !data.can_edit && !saved && <div className="notice notice--warn" role="status">This version cannot be changed: either a newer one exists, or your role does not allow it.</div>}

      {saved ? (
        <div className={`notice ${errors.length ? "notice--warn" : ""}`} role="status">
          <p><strong>Saved as version {saved.version}, {STATUS_TEXT[saved.status].toLowerCase()}.</strong>{" "}
            {saved.status === "approved" ? "To show it to readers, choose this version with \"Show in docs site\" under Features and documents."
              : "It is a draft: readers keep the version they see now until you approve this one and choose it for the docs site."}</p>
          {errors.length > 0 && <><p>These checks need a look before you approve it:</p><ul>{errors.slice(0, 8).map((i, k) => <li key={k}>{i.message}</li>)}</ul>{errors.length > 8 && <p>And {errors.length - 8} more.</p>}</>}
          <div className="actions"><button type="button" className="primary" onClick={() => ref.current?.close()}>Done</button></div>
        </div>
      ) : data?.can_edit && (
        <>
          {raw !== null ? (
            <div className="editor__raw">
              <p className="small muted">Titles begin with #, list items with a hyphen. [^3] is the number of a source, listed at the end.</p>
              <label className="sr-only" htmlFor="ed-raw">Whole text</label>
              <textarea id="ed-raw" className="md-edit" value={raw} onChange={(e) => setRaw(e.target.value)} spellCheck />
            </div>
          ) : (
            <div className="editor__body">
              <nav className="editor__nav" aria-label="Sections">
                <ul>{list.map((s) => <li key={s.id}><button type="button" aria-current={s.id === section?.id ? "true" : undefined} disabled={unfinished && s.id !== section?.id} onClick={() => setAt(s.id)}>{s.title || "Without a title"}</button></li>)}</ul>
              </nav>
              {section && (
                <div className="editor__section" key={section.id}>
                  {parts.slice(section.from, section.to).map((p, i) => (
                    <div key={p.id}>
                      {open && "id" in open && open.id === p.id && open.row === undefined ? (
                        p.kind === "heading" ? <TitleField text={p.text} onDone={(t) => write(p.id, t)} onCancel={() => setOpen(null)} />
                          : <TextField label="Text" text={p.text} sources={sources} base={base} onDone={(t) => write(p.id, t)} onCancel={() => setOpen(null)} />
                      ) : p.kind === "table" && table(p.text) ? (
                        <TablePart part={p} sources={sources} open={open && "id" in open && open.id === p.id ? open : null} locked={unfinished} setOpen={setOpen}
                          onChange={(t) => change(parts.map((x) => (x.id === p.id ? { ...x, text: t } : x)))} onRemove={() => remove(where(p.id), 1)} onAdd={() => setOpen({ after: p.id })} />
                      ) : p.text.trim() ? (
                        <div className={`part part--${p.kind}`}>
                          <Html html={partToHtml(p.text, sources, base)} />
                          <span className="part__tools">
                            {p.kind !== "image" && p.kind !== "rule" && <button type="button" className="link" disabled={unfinished} onClick={() => setOpen({ id: p.id })} aria-label={`Edit: ${plain(p.text).slice(0, 60)}`}>{p.kind === "heading" ? "Rename" : "Edit"}</button>}
                            <button type="button" className="link" disabled={unfinished} onClick={() => setOpen({ after: p.id })} aria-label={`Add text below: ${plain(p.text).slice(0, 60)}`}>Add below</button>
                            {p.kind === "heading" ? i === 0 && p.level! > 1 && <button type="button" className="link bad" disabled={unfinished} onClick={() => remove(section.from, section.to - section.from)}>Remove section</button>
                              : <button type="button" className="link bad" disabled={unfinished} onClick={() => remove(where(p.id), 1)} aria-label={`Remove: ${plain(p.text).slice(0, 60)}`}>Remove</button>}
                          </span>
                        </div>
                      ) : null}
                      {open && "after" in open && !open.section && open.after === p.id && (
                        <TextField label="New text" text="" sources={sources} base={base} onDone={(t) => insert(where(p.id) + 1, t)} onCancel={() => setOpen(null)} />
                      )}
                    </div>
                  ))}
                  {open && "after" in open && open.section ? (
                    <NewSection sources={sources} base={base} onDone={(t) => insert(section.to, t, true)} onCancel={() => setOpen(null)} />
                  ) : <button type="button" className="secondary editor__add" disabled={unfinished} onClick={() => setOpen({ after: section.id, section: true })}>Add a section after this one</button>}
                </div>
              )}
            </div>
          )}
          {problem && <div className="notice notice--error" role="alert">{problem}</div>}
          {leaving ? (
            <div className="editor__save" role="alertdialog" aria-label="Unsaved changes">
              <strong>Your changes are not saved.</strong>
              <button type="button" className="secondary danger" onClick={() => ref.current?.close()}>Close without saving</button>
              <button type="button" className="secondary" autoFocus onClick={() => setLeaving(false)}>Keep editing</button>
            </div>
          ) : (
            <div className="editor__save">
              <label className="sr-only" htmlFor="ed-comment">What you changed</label>
              <input id="ed-comment" placeholder="What you changed (optional)" maxLength={2000} value={comment} onChange={(e) => setComment(e.target.value)} />
              {unfinished ? <span className="small muted" role="status">Press Apply or Cancel on the part you are editing first.</span> : !dirty && <span className="small muted">Nothing changed yet.</span>}
              <button type="button" className={data.can_approve ? "secondary" : "primary"} disabled={busy || !dirty || unfinished} onClick={() => save(false)}>{busy ? "Saving…" : "Save as draft"}</button>
              {data.can_approve && <button type="button" className="primary" disabled={busy || !dirty || unfinished} onClick={() => save(true)}>Save and approve</button>}
            </div>
          )}
        </>
      )}
    </dialog>
  );
}

function Html({ html, inline }: { html: string; inline?: boolean }) {
  const content = useMemo(() => ({ __html: html }), [html]);
  // a link in the text must not take the person away from unsaved changes
  const stay = (e: React.MouseEvent) => { const a = (e.target as HTMLElement).closest("a"); if (a) { e.preventDefault(); if (/^https?:/.test(a.href) && !a.getAttribute("href")!.startsWith("#")) window.open(a.href, "_blank", "noopener"); } };
  return inline ? <span dangerouslySetInnerHTML={content} onClick={stay} /> : <div className="md" dangerouslySetInnerHTML={content} onClick={stay} />;
}

type Field = { onDone: (text: string) => void; onCancel: () => void };
const keys = (apply: () => void, cancel: () => void) => (e: React.KeyboardEvent) => {
  if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancel(); }
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); apply(); }
};

function TitleField({ text, onDone, onCancel }: { text: string } & Field) {
  const mark = text.match(/^#+/)![0];
  const [t, setT] = useState(text.slice(mark.length).trim());
  const apply = () => t.trim() && onDone(`${mark} ${t.trim()}`);
  return (
    <form className="part part--open" onSubmit={(e) => { e.preventDefault(); apply(); }} onKeyDown={keys(apply, onCancel)}>
      <label>Title<input autoFocus value={t} onChange={(e) => setT(e.target.value)} /></label>
      <Buttons disabled={!t.trim()} onCancel={onCancel} />
    </form>
  );
}

function Buttons({ disabled, onCancel }: { disabled?: boolean; onCancel: () => void }) {
  return <div className="actions"><button type="submit" className="primary" disabled={disabled}>Apply</button><button type="button" className="secondary" onClick={onCancel}>Cancel</button></div>;
}

function TextField({ label, text, sources, base, onDone, onCancel, children }: { label: string; text: string; sources: Map<string, string>; base: string; children?: ReactNode } & Field) {
  const [t, setT] = useState(text);
  const box = useRef<HTMLTextAreaElement>(null);
  const around = (a: string, b = a) => {
    const el = box.current!, [s, e] = [el.selectionStart, el.selectionEnd];
    setT(t.slice(0, s) + a + (t.slice(s, e) || "text") + b + t.slice(e));
    el.focus();
  };
  const bullets = () => {
    const el = box.current!, s = t.lastIndexOf("\n", el.selectionStart - 1) + 1, e = Math.max(el.selectionEnd, s);
    setT(t.slice(0, s) + (t.slice(s, e) || "").split("\n").map((l) => (l.startsWith("- ") ? l : `- ${l}`)).join("\n") + t.slice(e));
    el.focus();
  };
  const apply = () => t.trim() && onDone(t);
  return (
    <form className="part part--open" onSubmit={(e) => { e.preventDefault(); apply(); }} onKeyDown={keys(apply, onCancel)}>
      {children}
      <div className="editor__marks" role="group" aria-label="Format">
        <button type="button" onClick={() => around("**")}><b>Bold</b></button>
        <button type="button" onClick={() => around("_")}><i>Italic</i></button>
        <button type="button" onClick={bullets}>List</button>
        <span className="small muted">Keep numbers such as [^3]: they link a statement to its source.</span>
      </div>
      <label><span className="sr-only">{label}</span>
        <textarea ref={box} autoFocus={!children} rows={Math.min(18, Math.max(4, Math.ceil(t.length / 95) + t.split("\n").length))} value={t} onChange={(e) => setT(e.target.value)} spellCheck placeholder="Write here. An empty line begins a new paragraph." /></label>
      {t.trim() && t !== text && <div className="editor__preview"><p className="small muted">How it will look</p><Html html={partToHtml(t, sources, base)} /></div>}
      <Buttons disabled={!t.trim()} onCancel={onCancel} />
    </form>
  );
}

function NewSection({ onDone, ...p }: { sources: Map<string, string>; base: string } & Field) {
  const [title, setTitle] = useState("");
  return <TextField label="Text of the section" text="" {...p} onDone={(t) => title.trim() && onDone(`## ${title.trim()}\n\n${t}`)}>
    <label>Title of the new section<input autoFocus required value={title} onChange={(e) => setTitle(e.target.value)} /></label>
  </TextField>;
}

const MANY = 15;

function TablePart({ part, sources, open, locked, setOpen, onChange, onRemove, onAdd }: {
  part: Part; sources: Map<string, string>; open: { row?: number; add?: boolean } | null; locked: boolean; setOpen: (o: Open) => void; onChange: (text: string) => void; onRemove: () => void; onAdd: () => void;
}) {
  const t = useMemo(() => table(part.text)!, [part.text]);
  const [find, setFind] = useState("");
  const shown = useMemo(() => t.rows.map((r, i) => [r, i] as const).filter(([r]) => !find.trim() || r.join(" ").toLowerCase().includes(find.trim().toLowerCase())), [t, find]);
  const body = useMemo(() => new Map(shown.map(([r, i]) => [i, r.map((c) => partToHtml(c.replace(/\n/g, "<br>"), sources))])), [shown, sources]);
  const edit = (i: number, add?: boolean) => (
    <tr key={add ? "new" : i}><td colSpan={t.head.length + 1}>
      <RowFields head={t.head} cells={add ? t.head.map(() => "") : t.rows[i]} onCancel={() => setOpen(null)} onDone={(cs) => onChange(changeRow(part.text, i, cs, add))} /></td></tr>
  );
  return (
    <div className="part part--table">
      <div className="part__bar">
        <span className="small muted">Table, {t.rows.length} row{t.rows.length === 1 ? "" : "s"}{find.trim() ? `, ${shown.length} shown` : ""}</span>
        {t.rows.length > MANY && <label className="small">Find <input type="search" value={find} onChange={(e) => setFind(e.target.value)} /></label>}
        <span className="part__tools">
          <button type="button" className="link" disabled={locked} onClick={() => { setFind(""); setOpen({ id: part.id, row: 0, add: true }); }}>Add a row</button>
          <button type="button" className="link" disabled={locked} onClick={onAdd}>Add text below</button>
          <button type="button" className="link bad" disabled={locked} onClick={onRemove}>Remove table</button>
        </span>
      </div>
      <div className="table-wrap">
        <table>
          <thead><tr>{t.head.map((h, i) => <th key={i}>{plain(h)}</th>)}<th><span className="sr-only">Change</span></th></tr></thead>
          <tbody>
            {open?.add && open.row === 0 && edit(0, true)}
            {shown.map(([r, i]) => (open && !open.add && open.row === i ? edit(i) : [
              <tr key={i}>{(body.get(i) ?? []).map((h, k) => <td key={k}><Html inline html={h} /></td>)}
                <td><span className="part__tools">
                  <button type="button" className="link" disabled={locked} onClick={() => setOpen({ id: part.id, row: i })} aria-label={`Edit row ${plain(r[0]).slice(0, 40)}`}>Edit</button>
                  <button type="button" className="link" disabled={locked} onClick={() => setOpen({ id: part.id, row: i + 1, add: true })} aria-label={`Add a row below ${plain(r[0]).slice(0, 40)}`}>Add below</button>
                  <button type="button" className="link bad" disabled={locked} onClick={() => onChange(changeRow(part.text, i, null))} aria-label={`Remove row ${plain(r[0]).slice(0, 40)}`}>Remove</button>
                </span></td></tr>,
              open?.add && open.row === i + 1 ? edit(i + 1, true) : null,
            ]))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function RowFields({ head, cells, onDone, onCancel }: { head: string[]; cells: string[]; onDone: (cells: string[]) => void; onCancel: () => void }) {
  const [cs, setCs] = useState(() => [...cells, ...head.slice(cells.length).map(() => "")]);
  const apply = () => cs.some((c) => c.trim()) && onDone(cs);
  return (
    <form className="part--open row-fields" onSubmit={(e) => { e.preventDefault(); apply(); }} onKeyDown={keys(apply, onCancel)}>
      {cs.map((c, i) => <label key={i} className={(cells[i] ?? "").length > 60 ? "wide" : undefined}>{plain(head[i] ?? "") || `Column ${i + 1}`}
        <textarea autoFocus={i === 0} rows={Math.min(8, Math.max(1, Math.ceil(c.length / ((cells[i] ?? "").length > 60 ? 110 : 40))))} value={c} onChange={(e) => setCs(cs.map((x, k) => (k === i ? e.target.value : x)))} /></label>)}
      <Buttons disabled={!cs.some((c) => c.trim())} onCancel={onCancel} />
    </form>
  );
}
