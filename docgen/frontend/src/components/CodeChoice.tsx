import { useEffect, useRef } from "react";
import type { AgainPreview } from "../types";
import { KINDS } from "./RepoCatalog";

type Doc = AgainPreview["documents"][number];
export type CodeRepo = Doc["repositories"][number];

const short = (r: string) => r.split("/").pop();
const title = (k: string) => KINDS.find(([x]) => x === k)?.[1] ?? k;

/** The repositories that these documents can use. Empty when they do not belong to one feature: then each keeps its own choice. */
export function reposOf(documents: Doc[]): CodeRepo[] {
  if (new Set(documents.map((d) => d.feature_id)).size !== 1) return [];
  const out = new Map<string, CodeRepo>();
  for (const r of documents.flatMap((d) => (d.kept ? [] : d.repositories))) out.set(r.repo, { ...r, used: r.used || !!out.get(r.repo)?.used });
  return [...out.values()];
}

/** Which analysed repositories the documents are written from, by kind. Optional: without a change, as last time, and at first all of them. */
export function CodeChoice({ repos, unread, value, differ, onChange }: {
  repos: CodeRepo[]; unread: Doc["unread"]; value: Set<string>; /** The documents used different repositories so far. */ differ: boolean; onChange: (v: Set<string>) => void;
}) {
  const kinds = KINDS.map(([k]) => k).filter((k) => repos.some((r) => r.kind === k));
  const set = (names: string[], on: boolean) => { const n = new Set(value); for (const x of names) { if (on) n.add(x); else n.delete(x); } onChange(n); };
  const single = repos.length === 1;
  return (
    <fieldset className="code-choice">
      <legend>Code to use (optional)</legend>
      <p className="small muted">{single ? "This is the only repository that was read for this feature." : "All are used unless you untick some. Tick a part, such as Frontend, or single repositories."}</p>
      {differ && <p className="small">These documents used different repositories so far. Each keeps its own until you change something here.</p>}
      {kinds.map((k) => {
        const mine = repos.filter((r) => r.kind === k).map((r) => r.repo);
        return (
          <div key={k} className="code-choice__kind">
            <Part label={title(k)} all={mine.every((r) => value.has(r))} some={mine.some((r) => value.has(r))} disabled={single} onChange={(on) => set(mine, on)} />
            <ul>
              {repos.filter((r) => r.kind === k).map((r) => (
                <li key={r.repo}><label className="check"><input type="checkbox" checked={value.has(r.repo)} disabled={single} onChange={(e) => set([r.repo], e.target.checked)} />
                  <span>{short(r.repo)}{r.branch && <span className="muted small"> {r.branch}</span>}</span></label></li>
              ))}
            </ul>
          </div>
        );
      })}
      {!value.size && <p className="field__error" role="alert">Tick at least one repository.</p>}
      {unread.length > 0 && <p className="small muted">Not read for this feature: {unread.map((r) => `${short(r.repo)} (${title(r.kind)})`).join(", ")}. To use {unread.length === 1 ? "it" : "them"}, add {unread.length === 1 ? "it" : "them"} in step 6 and run the steps after it again.</p>}
    </fieldset>
  );
}

function Part({ label, all, some, disabled, onChange }: { label: string; all: boolean; some: boolean; disabled: boolean; onChange: (on: boolean) => void }) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => { if (ref.current) ref.current.indeterminate = some && !all; }, [some, all]);
  return <label className="check code-choice__part"><input ref={ref} type="checkbox" checked={all} disabled={disabled} onChange={() => onChange(!all)} /><span>{label}</span></label>;
}
