import { useState } from "react";
import { LEVEL_TITLE, type Setting } from "./client";

const shown = (s: Setting, v: unknown) =>
  v === null || v === undefined ? (s.key.startsWith("autonomy.") ? "Default policy" : "–") : Array.isArray(v) ? v.join(", ")
    : s.kind === "map" && typeof v === "object" ? Object.entries(v as Record<string, number>).map(([k, n]) => `${k} = ${n}`).join(", ")
    : s.kind === "tables" && typeof v === "object" ? (Object.entries(v as Record<string, Record<string, number>>).map(([name, t]) => `${name}: ${Object.entries(t).map(([k, n]) => `${k}=${n}`).join(", ")}`).join("; ") || "none")
    : typeof v === "boolean" ? (v ? "On" : "Off") : String(v);

/** Settings of one level, grouped, each with where its value comes from. A value locked above cannot be changed here. */
export function SettingsTable({ settings, level, canChange, canLock, onSet, groups }: {
  settings: Setting[]; level: string; canChange: boolean; canLock: boolean;
  onSet: (key: string, value: unknown, locked: boolean) => Promise<void>; groups?: string[];
}) {
  const list = groups ? settings.filter((s) => groups.includes(s.group)) : settings;
  const byGroup = list.reduce<Record<string, Setting[]>>((acc, s) => ({ ...acc, [s.group]: [...(acc[s.group] ?? []), s] }), {});
  return <>{Object.entries(byGroup).map(([g, rows]) => (
    <section key={g} className="di-settings">
      <h3 className="settings__h">{g}</h3>
      <div className="table-wrap"><table>
        <thead><tr><th>Setting</th><th>Value</th><th>Comes from</th>{canChange && <th />}</tr></thead>
        <tbody>{rows.map((s) => <Row key={s.key} s={s} level={level} canChange={canChange} canLock={canLock} onSet={onSet} />)}</tbody>
      </table></div>
    </section>))}</>;
}

function Row({ s, level, canChange, canLock, onSet }: { s: Setting; level: string; canChange: boolean; canLock: boolean; onSet: (key: string, value: unknown, locked: boolean) => Promise<void> }) {
  const [edit, setEdit] = useState<string | null>(null);
  const [lock, setLock] = useState(s.locked_here);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const locked = !!s.locked_above;
  const start = () => { setProblem(null); setLock(s.locked_here); setEdit(s.kind === "list" ? ((s.value as string[]) ?? []).join(", ") : s.kind === "map" ? shown(s, s.value) : s.kind === "tables" ? (Object.keys((s.value as object) ?? {}).length ? shown(s, s.value) : "") : s.value === null || s.value === undefined ? "" : String(s.value)); };
  const parse = (t: string): unknown => s.kind === "bool" ? t === "true" : s.kind === "int" || s.kind === "float" ? Number(t)
    : s.kind === "list" ? t.split(",").map((x) => x.trim()).filter(Boolean)
    : s.kind === "map" ? Object.fromEntries(t.split(",").map((x) => x.split("=").map((y) => y.trim())).filter(([k]) => k).map(([k, n]) => [k, Number(n)]))
    : s.kind === "tables" ? Object.fromEntries(t.split(";").map((part) => part.split(":")).filter(([name, rest]) => name?.trim() && rest)
        .map(([name, rest]) => [name.trim(), Object.fromEntries(rest.split(",").map((x) => x.split("=").map((y) => y.trim())).filter(([k]) => k).map(([k, n]) => [k, Number(n)]))]))
    : t === "" ? null : t;
  async function act(value: unknown, locked: boolean) {
    setBusy(true);
    setProblem(null);
    try { await onSet(s.key, value, locked); setEdit(null); } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <tr>
      <td><strong>{s.title}</strong>{s.help && <div className="muted small">{s.help}</div>}<div className="muted small"><code>{s.key}</code></div></td>
      <td>
        {edit === null ? shown(s, s.value) : s.kind === "bool" ? (
          <select value={edit} onChange={(e) => setEdit(e.target.value)} aria-label={s.title}><option value="true">On</option><option value="false">Off</option></select>
        ) : s.kind === "enum" ? (
          <select value={edit} onChange={(e) => setEdit(e.target.value)} aria-label={s.title}>
            {s.default === null && <option value="">Default policy</option>}
            {s.choices.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        ) : (
          <input value={edit} onChange={(e) => setEdit(e.target.value)} aria-label={s.title} type={s.kind === "int" || s.kind === "float" ? "number" : "text"}
            step={s.kind === "float" ? "any" : undefined} min={s.minimum ?? undefined} max={s.maximum ?? undefined} />
        )}
        {problem && <div className="field__error" role="alert">{problem}</div>}
      </td>
      <td>
        <span className={`pill ${s.set_here ? "pill--ok" : ""}`}>{s.set_here ? "Set here" : `From ${LEVEL_TITLE[s.origin] ?? s.origin}`}</span>
        {s.locked_here && <span className="pill pill--warn">Locked here</span>}
        {locked && <span className="pill pill--warn" title="A level above locked it">Locked by {LEVEL_TITLE[s.locked_above!]}</span>}
      </td>
      {canChange && <td className="nowrap">
        {locked ? <span className="muted small">Cannot change here</span> : edit === null ? <>
          <button type="button" onClick={start}>Change</button>
          {s.set_here && <button type="button" className="link" disabled={busy} onClick={() => void act(null, false)} title={`Use the value of the level above ${LEVEL_TITLE[level] ?? level}`}>Inherit</button>}
        </> : <>
          {canLock && <label className="small"><input type="checkbox" checked={lock} onChange={(e) => setLock(e.target.checked)} /> Lock for levels below</label>}
          <button type="button" className="primary" disabled={busy} onClick={() => void act(parse(edit), lock)}>Save</button>
          <button type="button" className="link" onClick={() => setEdit(null)}>Cancel</button>
        </>}
      </td>}
    </tr>
  );
}
