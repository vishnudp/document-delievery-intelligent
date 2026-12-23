import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import type { MasterFeature } from "../types";
import { useLoad } from "./useLoad";

interface Row { id: string; parent: string | null }
const MAX_LEVELS = 3;
const GROUPS = [["other", "Platform topics"], ["product", "Features"]] as const;

/** Parents first, each followed by the ones under it. The order of `rows` decides among brothers and sisters. */
export function flatten(rows: Row[]): (Row & { level: number })[] {
  const ids = new Set(rows.map((r) => r.id));
  const out: (Row & { level: number })[] = [];
  const walk = (parent: string | null, level: number) => rows.filter((r) => (r.parent && ids.has(r.parent) ? r.parent : null) === parent)
    .forEach((r) => { out.push({ ...r, level }); walk(r.id, level + 1); });
  walk(null, 0);
  return out;
}

/** Order of the features in the docs site menu, and the feature each one stands under. */
export function ArrangeMenu({ projectId, onClose, onSaved }: { projectId: string; onClose: () => void; onSaved: () => Promise<unknown> }) {
  const ref = useRef<HTMLDialogElement>(null);
  const { data, error } = useLoad(() => api.masterFeatures(projectId), [projectId]);
  const [rows, setRows] = useState<Row[]>([]);
  const [drag, setDrag] = useState<string | null>(null);
  const [over, setOver] = useState<{ id: string; after: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  const by = useMemo(() => new Map((data?.features ?? []).map((f) => [f.id, f])), [data]);
  useEffect(() => {
    const rank = (f: MasterFeature) => f.position ?? Infinity;
    if (data) setRows([...data.features].sort((a, b) => (rank(a) === rank(b) ? a.name.localeCompare(b.name) : rank(a) - rank(b))).map((f) => ({ id: f.id, parent: f.parent_id })));
  }, [data]);

  const flat = flatten(rows);
  const below = (id: string): string[] => rows.filter((r) => r.parent === id).flatMap((r) => [r.id, ...below(r.id)]);
  const height = (id: string): number => 1 + Math.max(0, ...rows.filter((r) => r.parent === id).map((r) => height(r.id)));
  const level = (id: string | null) => (id ? flat.find((r) => r.id === id)!.level + 1 : 0);
  const fits = (id: string, parent: string | null) => parent !== id && !below(id).includes(parent ?? "") && level(parent) + height(id) <= MAX_LEVELS;
  const group = (r: Row): string => (r.parent && by.has(r.parent) ? group(rows.find((x) => x.id === r.parent)!) : by.get(r.id)!.category);

  /** Put `id` next to `target`, at its level. */
  function place(id: string, target: string, after: boolean) {
    const to = rows.find((r) => r.id === target)!;
    const me = rows.find((r) => r.id === id)!;
    // a feature at the top level stays in the list of its kind
    if (id === target || !fits(id, to.parent) || (!to.parent && by.get(id)!.category !== by.get(target)!.category)) return;
    const rest = rows.filter((r) => r.id !== id);
    const at = rest.findIndex((r) => r.id === target) + (after ? 1 : 0);
    setRows([...rest.slice(0, at), { ...me, parent: to.parent }, ...rest.slice(at)]);
  }
  const siblings = (r: Row) => flat.filter((x) => x.parent === r.parent && (r.parent || by.get(x.id)!.category === by.get(r.id)!.category));
  function step(r: Row, by: 1 | -1) {
    const all = siblings(r);
    const next = all[all.findIndex((x) => x.id === r.id) + by];
    if (next) place(r.id, next.id, by > 0);
  }
  async function save() {
    setBusy(true);
    setProblem(null);
    try {
      await api.saveMenu(projectId, flat.map((r) => ({ id: r.id, parent_id: r.parent })));
      await onSaved();
      ref.current?.close();
    } catch (e) { setProblem((e as Error).message); setBusy(false); }
  }
  return (
    <dialog ref={ref} className="library library--form arrange" aria-label="Arrange the menu" onClose={onClose}>
      <div className="library__head"><h1>Arrange the menu</h1><div className="library__tools"><button type="button" className="secondary" onClick={() => ref.current?.close()}>Close</button></div></div>
      <p className="small muted">Drag a feature to its place, or use the arrows. Choose a feature under “Shown under” to make it a submenu entry. A feature without documents
        can be a heading for others. The menu can have {MAX_LEVELS} levels.</p>
      {(error || problem) && <div className="notice notice--error" role="alert">{error ?? problem}</div>}
      {data && GROUPS.map(([kind, title]) => {
        const mine = flat.filter((r) => by.has(r.id) && group(r) === kind);
        return mine.length > 0 && (
          <section key={kind}>
            <h2>{title}</h2>
            <ul className="arrange__list">
              {mine.map((r) => {
                const f = by.get(r.id)!;
                const all = siblings(r);
                const at = all.findIndex((x) => x.id === r.id);
                return (
                  <li key={r.id} draggable style={{ paddingLeft: `${0.75 + r.level * 1.75}rem` }}
                    className={`${drag === r.id ? "is-dragged" : ""} ${over?.id === r.id && drag !== r.id ? (over.after ? "is-after" : "is-before") : ""}`}
                    onDragStart={(e) => { e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", r.id); setDrag(r.id); }}
                    onDragEnd={() => { setDrag(null); setOver(null); }}
                    onDragOver={(e) => { e.preventDefault(); const b = e.currentTarget.getBoundingClientRect(); setOver({ id: r.id, after: e.clientY > b.top + b.height / 2 }); }}
                    onDrop={(e) => { e.preventDefault(); if (drag && over) place(drag, r.id, over.after); setDrag(null); setOver(null); }}>
                    <span className="arrange__grip" aria-hidden="true">⠿</span>
                    <span className="arrange__name">{f.name}{!f.documents && <span className="muted small"> no documents</span>}</span>
                    <select aria-label={`${f.name}: shown under`} value={r.parent ?? ""} onChange={(e) => {
                      const parent = e.target.value || null;
                      setRows((x) => [...x.filter((y) => y.id !== r.id), { id: r.id, parent }]);
                    }}>
                      <option value="">Top level</option>
                      {flat.filter((x) => x.id === r.parent || fits(r.id, x.id)).map((x) => <option key={x.id} value={x.id}>{"  ".repeat(x.level)}{by.get(x.id)?.name}</option>)}
                    </select>
                    <span className="arrange__move">
                      <button type="button" aria-label={`Move ${f.name} up`} disabled={at === 0} onClick={() => step(r, -1)}>↑</button>
                      <button type="button" aria-label={`Move ${f.name} down`} disabled={at === all.length - 1} onClick={() => step(r, 1)}>↓</button>
                    </span>
                  </li>
                );
              })}
            </ul>
          </section>
        );
      })}
      <div className="actions">
        <button type="button" className="primary" disabled={busy || !data} onClick={save}>{busy ? "Saving…" : "Save menu"}</button>
        <button type="button" className="link" disabled={busy} onClick={() => setRows((x) => [...x].sort((a, b) => by.get(a.id)!.name.localeCompare(by.get(b.id)!.name)))}>Sort A–Z</button>
      </div>
    </dialog>
  );
}
