import type { PromptSection } from "../types";

/** What each section of a document should say: the text in use, to change in place. Only what differs is saved. */
export function PromptFields({ id, title, sections, own, onOwn, extra, onExtra }: {
  id: string; title: string; sections: PromptSection[]; own: Record<string, string>; onOwn: (key: string, text: string) => void;
  extra: string; onExtra: (text: string) => void;
}) {
  return (
    <div className="prompt-fields">
      {sections.map((s) => {
        const text = own[s.key] ?? s.guidance;
        return (
          <div key={s.key}>
            <div className="own__head">
              <label htmlFor={`${id}-${s.key}`}>{s.title}{s.diagram && <span className="pill">diagram</span>}{s.table && <span className="pill">table</span>}</label>
              {text.trim() !== s.guidance && <button type="button" className="link small" onClick={() => onOwn(s.key, s.guidance)}>Back to default</button>}
            </div>
            {s.table && <p className="small muted prompt-fields__cols">Columns: {s.table.join(", ")}</p>}
            <textarea id={`${id}-${s.key}`} rows={Math.min(6, Math.max(2, Math.ceil(text.length / 110)))} maxLength={4000} value={text} onChange={(e) => onOwn(s.key, e.target.value)} />
          </div>
        );
      })}
      <div>
        <div className="own__head"><label htmlFor={`${id}-extra`}>Extra instructions for the whole document</label></div>
        <textarea id={`${id}-extra`} rows={3} maxLength={10000} value={extra} placeholder={`Optional, only for ${title}`} onChange={(e) => onExtra(e.target.value)} />
      </div>
    </div>
  );
}
