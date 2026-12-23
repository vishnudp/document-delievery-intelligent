import { useState } from "react";

const num = (q: string) => Number(q.slice(1));
export const sortQuarters = (qs: string[]) => [...new Set(qs)].sort((a, b) => num(a) - num(b));

/** Quarter chips with a field to add one that is not in the list. */
export function QuarterPicker({ options, picked, onOptions, onPicked }: {
  options: string[]; picked: string[]; onOptions: (o: string[]) => void; onPicked: (p: string[]) => void;
}) {
  const next = `Q${Math.min(99, Math.max(0, ...options.map(num)) + 1)}`;
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);

  function add() {
    const raw = (text.trim() || next).toUpperCase();
    const q = /^\d+$/.test(raw) ? `Q${raw}` : raw;
    if (!/^Q[1-9]\d?$/.test(q)) return setError("Enter a quarter from Q1 to Q99, for example Q15.");
    setError(null);
    setText("");
    onOptions(sortQuarters([...options, q]));
    onPicked(sortQuarters([...picked, q]));
  }

  return (
    <>
      <div className="chips" role="group" aria-label="Quarters">
        {options.map((r) => (
          <label key={r} className={`chip ${picked.includes(r) ? "chip--on" : ""}`}>
            <input type="checkbox" checked={picked.includes(r)}
              onChange={() => onPicked(picked.includes(r) ? picked.filter((x) => x !== r) : sortQuarters([...picked, r]))} />
            {r}
          </label>
        ))}
      </div>
      <div className="row-actions">
        <button type="button" className="link" onClick={() => onPicked(options)}>Select all</button>
        <button type="button" className="link" onClick={() => onPicked([])}>Clear</button>
        <span className="muted">{picked.length} of {options.length} selected</span>
      </div>
      <div className="quarter-add">
        <label htmlFor="quarter-new">Add a quarter</label>
        <input id="quarter-new" value={text} placeholder={next} size={5} maxLength={3} onChange={(e) => { setText(e.target.value); setError(null); }}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} />
        <button type="button" className="secondary" onClick={add}>Add {(/^\d+$/.test(text.trim()) ? `Q${text.trim()}` : text.trim().toUpperCase()) || next}</button>
      </div>
      {error && <p className="field__error">{error}</p>}
    </>
  );
}
