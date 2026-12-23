import { Children, createContext, isValidElement, useContext, useEffect, useRef, useState, type ReactElement, type ReactNode } from "react";
import "./folds.css";

const Open = createContext<{ open: Set<string>; toggle: (id: string) => void } | null>(null);

/**
 * A page of many settings, as sections that fold. The first is open, the others closed; Expand all and Collapse all above them.
 * A closed section is not drawn, so what it reads is only read when it is opened.
 */
export function Folds({ children, label, initial = "first", noun = "sections" }: { children: ReactNode; label: string; noun?: string; /** all: every section open, as for the results of a search */ initial?: "first" | "all" }) {
  const ids = Children.toArray(children).filter((c): c is ReactElement<FoldProps> => isValidElement(c) && typeof (c.props as FoldProps).id === "string").map((c) => c.props.id);
  const [open, setOpen] = useState<Set<string>>(() => new Set(initial === "all" ? ids : ids.slice(0, 1)));
  // sections that arrive later (read from the server) follow the same rule, until somebody opens or closes one
  const touched = useRef(false);
  const first = ids[0];
  useEffect(() => { if (!touched.current && first) setOpen(new Set(initial === "all" ? ids : [first])); }, [first, ids.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const toggle = (id: string) => {
    touched.current = true;
    setOpen((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  };
  const every = ids.every((id) => open.has(id)), none = ids.every((id) => !open.has(id));
  return (
    <Open.Provider value={{ open, toggle }}>
      <div className="folds__bar" role="group" aria-label={label}>
        <span className="small muted">{ids.length} {ids.length === 1 ? noun.replace(/s$/, "") : noun} · {ids.filter((id) => open.has(id)).length} open</span>
        <button type="button" className="folds__all" disabled={every} onClick={() => { touched.current = true; setOpen(new Set(ids)); }}>Expand all</button>
        <button type="button" className="folds__all" disabled={none} onClick={() => { touched.current = true; setOpen(new Set()); }}>Collapse all</button>
      </div>
      <div className="folds">{children}</div>
    </Open.Provider>
  );
}

interface FoldProps { id: string; title: string; note?: string; children: ReactNode }

export function Fold({ id, title, note, children }: FoldProps) {
  const ctx = useContext(Open);
  const [own, setOwn] = useState(false);
  const shown = ctx ? ctx.open.has(id) : own;
  const flip = () => (ctx ? ctx.toggle(id) : setOwn(!own));
  return (
    <section className={`fold ${shown ? "fold--open" : ""}`} aria-labelledby={`fold-${id}`}>
      <h2 className="fold__head">
        <button type="button" id={`fold-${id}`} className="fold__toggle" aria-expanded={shown} aria-controls={`fold-body-${id}`} onClick={flip}>
          <span className="fold__title">{title}</span>{note && <span className="fold__note small muted">{note}</span>}
        </button>
      </h2>
      {shown && <div className="fold__body" id={`fold-body-${id}`}>{children}</div>}
    </section>
  );
}
