import { useState } from "react";
import { CATEGORIES } from "../FeatureLibrary";
import type { MasterFeature } from "../types";

/** Tick features of the master to document them in this run. */
export function FeaturePicker({ features, busy, onAdd }: { features: MasterFeature[]; busy: boolean; onAdd: (ids: string[]) => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [category, setCategory] = useState("");
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const shown = features.filter((f) => (!category || f.category === category) && `${f.name} ${f.jira_key ?? ""}`.toLowerCase().includes(q.trim().toLowerCase()));
  if (!open) return <button type="button" className="secondary" onClick={() => setOpen(true)}>Add features to this run</button>;
  return (
    <section className="card picker" aria-label="Add features to this run">
      <h2>Add features to this run</h2>
      <div className="picker__tools">
        <div className="seg seg--small" role="radiogroup" aria-label="Kind of feature">
          {CATEGORIES.map(([k, t]) => <button key={k} type="button" role="radio" aria-checked={category === k} className={category === k ? "is-on" : ""} onClick={() => setCategory(k)}>{t}</button>)}
        </div>
        <input type="search" aria-label="Search features" placeholder="Search by name or Jira key" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <ul className="picker__list">
        {shown.map((f) => (
          <li key={f.id}><label className="check">
            <input type="checkbox" checked={picked.includes(f.id)} onChange={() => setPicked((p) => (p.includes(f.id) ? p.filter((x) => x !== f.id) : [...p, f.id]))} />
            <span>{f.name} <span className="muted small">{f.jira_key ?? ""}{f.versions ? ` ${f.documents} document${f.documents === 1 ? "" : "s"} exist` : ""}</span></span>
          </label></li>
        ))}
        {shown.length === 0 && <li className="muted small">{features.length ? "No feature matches." : "Every feature is already in this run."} Add new ones under Features and documents.</li>}
      </ul>
      <div className="actions">
        <button type="button" className="primary" disabled={busy || !picked.length}
          onClick={() => onAdd(picked).then(() => { setPicked([]); setOpen(false); })}>{picked.length > 1 ? `Add ${picked.length} features` : "Add feature"}</button>
        <button type="button" className="link" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </section>
  );
}
