import { useState, type FormEvent, useEffect } from "react";
import { useLoad } from "../components/useLoad";
import { usePaged } from "../components/Listing";
import { scopeTitle } from "./common";
import { day, di, STATUS_TITLE, type Item, type Period, type Worklog } from "./client";
import { ItemEditor, PARENTS } from "./ItemEditor";
import { FoldBar, FoldHead, latestOf, runningFirst, useFolds } from "./fold";

const today = () => new Date().toISOString().slice(0, 10);

/** Change an item; when its estimate is committed (active or closed sprint) and the server asks why, ask the person and send it again. */
export async function changeWithReason(ws: string, id: string, body: Partial<Item> & { estimate_reason?: string }, reasons: string[]) {
  try { return await di.changeItem(ws, id, body); } catch (e) {
    const msg = (e as Error).message;
    if (!/say why its estimate changes/.test(msg)) throw e;
    const r = window.prompt(`${msg}\n\nType one of: ${reasons.join(", ")}`, reasons[0] ?? "");
    if (!r) throw new Error("Not saved: a reason is needed to change a committed estimate.");
    return di.changeItem(ws, id, { ...body, estimate_reason: r.trim() });
  }
}

/** Periods and work items of the project, kept in the platform itself. */
export function Work({ ws, can, onChanged, onDecisions }: { ws: string; can: Set<string>; onChanged: () => Promise<unknown>; onDecisions: () => void }) {
  const [period, setPeriod] = useState("");
  const [status, setStatus] = useState("");
  // the home page can ask for one item (sessionStorage di.work.open = {id, key}): search for its key and open it, once
  const [asked] = useState<{ id: string; key: string } | null>(() => {
    try { const raw = sessionStorage.getItem("di.work.open"); return raw ? JSON.parse(raw) : null; } catch { return null; }
  });
  useEffect(() => { if (!asked) return; const t = setTimeout(() => sessionStorage.removeItem("di.work.open"), 1500); return () => clearTimeout(t); }, [asked]);
  const [q, setQ] = useState(asked?.key ?? "");
  const [archived, setArchived] = useState(false);
  const [open, setOpen] = useState<string | null>(asked?.id ?? null);
  const [problem, setProblem] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const periods = useLoad(() => di.periods(ws), [ws]);
  const items = useLoad(() => di.items(ws, { period_id: period || undefined, status: status || undefined, q: q || undefined, archived: archived ? "true" : undefined }), [ws, period, status, q, archived]);
  const cfg = useLoad(() => di.config(ws), [ws]);
  const every = useLoad(() => di.items(ws, {}), [ws]);
  const page = usePaged(items.data?.items ?? [], "di-work", 25);
  // the item asked for by the home page: bring it into view once it is listed
  const listed = !!items.data;
  useEffect(() => {
    if (!asked || !listed) return;
    const t = setTimeout(() => document.querySelector(".di-items tr.row-open")?.scrollIntoView({ behavior: "smooth", block: "center" }), 600);
    return () => clearTimeout(t);
  }, [asked, listed]);
  const keyOf = new Map((every.data?.items ?? []).map((x) => [x.id, x]));
  const list = (key: string) => (cfg.data?.settings.find((s) => s.key === key)?.value as string[] | undefined) ?? [];
  const work = can.has("delivery_work");
  const ps = periods.data?.periods ?? [];
  const refresh = async () => { await Promise.all([periods.reload(), items.reload(), every.reload(), onChanged()]); };
  async function act(f: () => Promise<unknown>, done?: string) {
    setProblem(null);
    setNote(null);
    try { await f(); await refresh(); if (done) setNote(done); } catch (e) { setProblem((e as Error).message); }
  }
  return (
    <div>
      {problem && <div className="notice notice--error" role="alert">{problem}</div>}
      {note && <div className="notice notice--ok" role="status">{note}</div>}
      <Periods ws={ws} periods={ps} work={work} act={act} onDecisions={onDecisions} />
      <section className="di-block" aria-labelledby="di-items-h">
      <div className="di-block__head"><h2 id="di-items-h" className="settings__h">Work items</h2>
        {items.data && <span className="muted small">{items.data.items.length}{items.data.more ? "+" : ""} {archived ? "archived " : ""}{items.data.items.length === 1 ? "item" : "items"}{period || status || q ? " match the filters" : ""}</span>}</div>
      <div className="di-filters">
        <select aria-label="Period" value={period} onChange={(e) => setPeriod(e.target.value)}><option value="">All periods</option><option value="none">No sprint or phase</option>
          {ps.map((p) => <option key={p.id} value={p.id}>{p.kind}: {p.name}</option>)}</select>
        <select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option>{list("work.statuses").map((s) => <option key={s} value={s}>{STATUS_TITLE[s] ?? s}</option>)}</select>
        <input aria-label="Search" placeholder="Search title or key" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="small"><input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Show archived items only</label>
      </div>
      {work && !archived && <div className="di-addbox"><h3>Add a work item</h3><NewItem ws={ws} periods={ps} all={every.data?.items ?? []} kinds={list("work.kinds")} sizes={list("work.tshirt_sizes")} act={act} /></div>}
      {items.error && <div className="notice notice--error" role="alert">{items.error}</div>}
      <div className="table-wrap"><table className="di-items">
        <thead><tr><th>Key</th><th>Title</th><th>Kind</th><th>Parent</th><th>Status</th><th>Sprint / phase</th><th>Assignee</th><th>Size</th><th>Points</th><th>Estimate h</th><th>Spent h</th></tr></thead>
        <tbody>{page.rows.map((i) => <ItemRow key={i.id} ws={ws} i={i} sizes={list("work.tshirt_sizes")} parent={i.parent_id ? keyOf.get(i.parent_id) : undefined} periods={ps} open={open === i.id} onOpen={() => setOpen(open === i.id ? null : i.id)}
          work={work} statuses={list("work.statuses")} categories={list("estimation.effort_categories")} reasons={list("estimation.revision_reasons")} variance={list("estimation.variance_reasons")}
          act={act} onGone={() => setOpen(null)} />)}</tbody>
      </table></div>
      {page.pager}
      {items.data?.more && <p className="muted small">Only the first 500 are shown. Narrow the list with the filters.</p>}
      {items.data && items.data.items.length === 0 && <p className="muted">No {archived ? "archived " : ""}work items{period || status || q ? " match" : archived ? "" : " yet"}.</p>}
      </section>
    </div>
  );
}

type Act = (f: () => Promise<unknown>, done?: string) => Promise<void>;

/** The quarters, each a card that folds with its sprints, releases and phases inside: the running quarter first and open. */
function Periods({ ws, periods, work, act, onDecisions }: { ws: string; periods: Period[]; work: boolean; act: Act; onDecisions: () => void }) {
  const [form, setForm] = useState({ kind: "sprint", name: "", parent_id: "", starts_on: "", ends_on: "", capacity_hours: "" });
  const [scope, setScope] = useState<Period | null>(null);
  const [edit, setEdit] = useState<Period | null>(null);
  const remove = (p: Period) => { if (window.confirm(`Delete the ${p.kind} ${p.name}? Only an empty, planned period can be deleted.`)) void act(() => di.deletePeriod(ws, p.id), `${p.name} deleted.`); };
  const add = (e: FormEvent) => {
    e.preventDefault();
    void act(() => di.addPeriod(ws, { kind: form.kind, name: form.name, parent_id: form.parent_id || null, starts_on: form.starts_on || null, ends_on: form.ends_on || null,
      capacity_hours: form.capacity_hours ? Number(form.capacity_hours) : null }), `Added ${form.name}.`).then(() => setForm({ ...form, name: "" }));
  };
  const close = (p: Period) => void act(() => di.propose(ws, { action: "period.close", title: `Close ${p.kind} ${p.name}`, summary: "Open items leave the period when it is closed.", payload: { period_id: p.id } }),
    `Proposed closing ${p.name}. It is closed when somebody approves it in Decisions.`);

  // each period under the quarter it is in (also through a release or phase); the rest under "Not in a quarter"
  const byId = new Map(periods.map((p) => [p.id, p]));
  const quarterOf = (p: Period): string | null => { let x: Period | undefined = p; const seen = new Set<string>();
    while (x && !seen.has(x.id)) { seen.add(x.id); if (x.kind === "quarter") return x.id; x = x.parent_id ? byId.get(x.parent_id) : undefined; } return null; };
  const quarters = runningFirst(periods.filter((p) => p.kind === "quarter"), (p) => p);
  const inside = (qid: string | null) => runningFirst(periods.filter((p) => p.kind !== "quarter" && quarterOf(p) === qid), (p) => p);
  const loose = inside(null);
  const groups: { id: string; q: Period | null; rows: Period[] }[] = [...quarters.map((q) => ({ id: `wq:${q.id}`, q, rows: inside(q.id) })), ...(loose.length ? [{ id: "wq:none", q: null, rows: loose }] : [])];
  const now = latestOf(quarters, (p) => p);
  const fold = useFolds(groups.map((g) => g.id), now ? [`wq:${now.id}`] : groups.slice(0, 1).map((g) => g.id), false);
  const summary = (p: Period) => Object.entries(p.items ?? {}).map(([s, n]) => `${STATUS_TITLE[s] ?? s} ${n}`).join(", ") || "no items";
  const count = (rows: Period[]) => { const k = (kind: string) => rows.filter((r) => r.kind === kind).length; return [["sprint", k("sprint")], ["release", k("release")], ["phase", k("phase") + k("milestone")]]
    .filter(([, n]) => n).map(([w, n]) => `${n} ${w}${n === 1 ? "" : "s"}`).join(", ") || "nothing inside yet"; };
  const actions = (p: Period) => work && p.status !== "closed" ? <span className="di-rowbtns">
    {p.status === "planned" && <button type="button" onClick={() => void act(() => di.changePeriod(ws, p.id, { status: "active" }), `${p.name} is active.`)}>Start</button>}
    <button type="button" onClick={() => setScope(scope?.id === p.id ? null : p)}>Change scope</button>
    <button type="button" onClick={() => close(p)}>Propose closing</button>
    <button type="button" className="di-editbtn" onClick={() => setEdit(edit?.id === p.id ? null : p)}>Edit</button>
    {p.status === "planned" && <button type="button" className="link bad" onClick={() => remove(p)}>Delete</button>}
  </span> : null;
  const panels = (ids: Set<string>) => <>
    {edit && ids.has(edit.id) && <PeriodEditor ws={ws} p={edit} periods={periods} act={act} onDone={() => setEdit(null)} />}
    {scope && ids.has(scope.id) && <ScopeChange ws={ws} period={scope} act={act} onDone={() => { setScope(null); onDecisions(); }} />}
  </>;
  return (
    <section className="di-block" aria-labelledby="di-periods-h">
      <div className="di-block__head"><h2 id="di-periods-h" className="settings__h">Quarters, sprints, releases and phases</h2></div>
      {groups.length > 0 && <FoldBar ids={groups.map((g) => g.id)} open={fold.open} all={fold.all} none={fold.none}
        what={`${quarters.length} ${quarters.length === 1 ? "quarter" : "quarters"}, the running one first`} />}
      {groups.map(({ id, q, rows }) => {
        const isOpen = fold.open.has(id);
        return (
          <section key={id} className={`di-quarter di-fold${isOpen ? " di-fold--open" : ""}`}>
            <FoldHead id={id} open={isOpen} flip={fold.flip} level={2}
              title={<>{q ? q.name : "Not in a quarter"} {q && <span className={`pill ${q.status === "active" ? "pill--ok" : ""}`}>{q.status}</span>}</>}
              aside={<>{q && <>{day(q.starts_on)} – {day(q.ends_on)} · </>}{count(rows)}{q && !isOpen ? ` · ${summary(q)}` : ""}</>} />
            {isOpen && <div id={`fold-${id}`} className="di-fold__body">
              {q && <div className="di-qline"><span className="small"><strong>Items of the quarter:</strong> {summary(q)}{q.capacity_hours ? ` · capacity ${q.capacity_hours} h` : ""}</span>{actions(q)}</div>}
              {rows.length ? <div className="table-wrap"><table className="di-periods">
                <thead><tr><th>Kind</th><th>Name</th><th>Dates</th><th>Status</th><th>Items</th>{work && <th />}</tr></thead>
                <tbody>{rows.map((p) => <tr key={p.id} className={p.status === "active" ? "is-active" : undefined}>
                  <td>{p.kind}</td><td>{p.name}{p.parent_id && byId.get(p.parent_id)?.kind !== "quarter" && <span className="muted small"> in {byId.get(p.parent_id)?.name}</span>}</td>
                  <td className="nowrap">{day(p.starts_on)} – {day(p.ends_on)}</td><td><span className={`pill ${p.status === "active" ? "pill--ok" : ""}`}>{p.status}</span></td>
                  <td className="small">{summary(p)}</td>
                  {work && <td className="nowrap">{actions(p)}</td>}
                </tr>)}</tbody>
              </table></div> : <p className="muted small">No sprint, release or phase in this quarter yet.</p>}
              {panels(new Set([...(q ? [q.id] : []), ...rows.map((r) => r.id)]))}
            </div>}
          </section>
        );
      })}
      {!groups.length && <p className="muted">No quarters yet. Add the first one below.</p>}
      {work && <div className="di-addbox"><h3>Add a quarter, sprint, release or phase</h3><form className="di-inline" onSubmit={add}>
        <select aria-label="Kind" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>{["quarter", "sprint", "release", "milestone", "phase"].map((k) => <option key={k}>{k}</option>)}</select>
        <input aria-label="Name" placeholder="Name, e.g. Sprint 5" value={form.name} required onChange={(e) => setForm({ ...form, name: e.target.value })} />
        <select aria-label="Inside" value={form.parent_id} onChange={(e) => setForm({ ...form, parent_id: e.target.value })}><option value="">Not inside another</option>
          {periods.filter((p) => p.kind !== "sprint").map((p) => <option key={p.id} value={p.id}>{p.kind}: {p.name}</option>)}</select>
        <input aria-label="Starts" type="date" value={form.starts_on} onChange={(e) => setForm({ ...form, starts_on: e.target.value })} />
        <input aria-label="Ends" type="date" value={form.ends_on} onChange={(e) => setForm({ ...form, ends_on: e.target.value })} />
        <input aria-label="Capacity in hours" placeholder="Capacity h" type="number" min="0" value={form.capacity_hours} onChange={(e) => setForm({ ...form, capacity_hours: e.target.value })} />
        <button type="submit">Add</button>
      </form></div>}
    </section>
  );
}

function PeriodEditor({ ws, p, periods, act, onDone }: { ws: string; p: Period; periods: Period[]; act: Act; onDone: () => void }) {
  const [f, setF] = useState({ name: p.name, parent_id: p.parent_id ?? "", starts_on: p.starts_on ?? "", ends_on: p.ends_on ?? "", capacity_hours: p.capacity_hours === null ? "" : String(p.capacity_hours), goal: p.goal ?? "" });
  const save = (e: FormEvent) => {
    e.preventDefault();
    void act(() => di.changePeriod(ws, p.id, { name: f.name, parent_id: f.parent_id || null, starts_on: f.starts_on || null, ends_on: f.ends_on || null,
      capacity_hours: f.capacity_hours ? Number(f.capacity_hours) : null, goal: f.goal }), `${f.name} saved.`).then(onDone);
  };
  return (
    <form className="panel di-edit" onSubmit={save}>
      <div className="di-row"><h3>Edit the {p.kind} {p.name}</h3><button type="button" className="link" onClick={onDone}>Close</button></div>
      <div className="di-fields">
        <label className="field"><span>Name</span><input required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label className="field"><span>Inside</span><select value={f.parent_id} onChange={(e) => setF({ ...f, parent_id: e.target.value })}><option value="">Not inside another</option>
          {periods.filter((x) => x.id !== p.id && x.kind !== "sprint").map((x) => <option key={x.id} value={x.id}>{x.kind}: {x.name}</option>)}</select></label>
        <label className="field"><span>Starts</span><input type="date" value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} /></label>
        <label className="field"><span>Ends</span><input type="date" value={f.ends_on} onChange={(e) => setF({ ...f, ends_on: e.target.value })} /></label>
        <label className="field"><span>Capacity (hours)</span><input type="number" min="0" step="any" value={f.capacity_hours} onChange={(e) => setF({ ...f, capacity_hours: e.target.value })} /></label>
        <label className="field"><span>Goal</span><input value={f.goal} onChange={(e) => setF({ ...f, goal: e.target.value })} /></label>
      </div>
      <button type="submit" className="primary">Save</button>
    </form>
  );
}

/** Moving work into or out of a period is proposed, and carried out when a person with the right approves it. */
function ScopeChange({ ws, period, act, onDone }: { ws: string; period: Period; act: Act; onDone: () => void }) {
  const inside = useLoad(() => di.items(ws, { period_id: period.id }), [period.id]);
  const outside = useLoad(() => di.items(ws, { free_of: period.kind }), [period.id]);
  const [add, setAdd] = useState<string[]>([]);
  const [remove, setRemove] = useState<string[]>([]);
  const [why, setWhy] = useState("");
  const flip = (l: string[], set: (x: string[]) => void, id: string) => set(l.includes(id) ? l.filter((x) => x !== id) : [...l, id]);
  const pick = (title: string, rows: Item[], l: string[], set: (x: string[]) => void) => (
    <fieldset className="di-pick"><legend>{title}</legend>{rows.length === 0 ? <p className="muted small">None.</p> : rows.map((i) =>
      <label key={i.id} className="small"><input type="checkbox" checked={l.includes(i.id)} onChange={() => flip(l, set, i.id)} /> {i.key} {i.title}</label>)}</fieldset>
  );
  return (
    <section className="panel di-scope">
      <h3>Change the scope of {period.name}</h3>
      <p className="muted small">{period.status === "active" ? "This period is active: the change is proposed and decided in the register." : "The change is recorded in the register like every scope change."}</p>
      <div className="di-two">{pick(`Take in (open items in no ${period.kind})`, outside.data?.items ?? [], add, setAdd)}{pick(`Take out of ${period.name}`, inside.data?.items ?? [], remove, setRemove)}</div>
      <label className="field"><span>Why</span><textarea rows={2} value={why} onChange={(e) => setWhy(e.target.value)} /></label>
      <button type="button" className="primary" disabled={!add.length && !remove.length}
        onClick={() => void act(() => di.propose(ws, { action: "work.scope_change", title: scopeTitle(period.name, add.length, remove.length), summary: why, payload: { period_id: period.id, add, remove } }),
          "Proposed. It waits in Decisions.").then(onDone)}>Propose</button>
    </section>
  );
}

function NewItem({ ws, periods, all, kinds, sizes, act }: { ws: string; periods: Period[]; all: Item[]; kinds: string[]; sizes: string[]; act: Act }) {
  const blank = { title: "", kind: "story", parent_id: "", tshirt_size: "", story_points: "", estimate_hours: "", period_id: "", quarter_id: "", assignee: "" };
  const [f, setF] = useState(blank);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void act(() => di.addItem(ws, { title: f.title, kind: f.kind, parent_id: f.parent_id || null, tshirt_size: f.tshirt_size, story_points: f.story_points ? Number(f.story_points) : null,
      estimate_hours: f.estimate_hours ? Number(f.estimate_hours) : null, period_id: f.period_id || null, quarter_id: f.quarter_id || null, assignee: f.assignee }), "Added.").then(() => setF({ ...blank, kind: f.kind, parent_id: f.parent_id, period_id: f.period_id, quarter_id: f.quarter_id }));
  };
  const allowed = PARENTS[f.kind];
  const parents = all.filter((x) => !allowed || allowed.includes(x.kind)).filter((x) => x.status !== "done" && x.status !== "cancelled");
  const follows = (f.kind === "task" || f.kind === "subtask") && !!f.parent_id;
  return (
    <form className="di-inline" onSubmit={submit}>
      <input aria-label="Title" placeholder="New work item" required value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} className="di-grow" />
      <select aria-label="Kind" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value, parent_id: "", ...(e.target.value === "epic" ? { period_id: "" } : {}) })}>{kinds.map((k) => <option key={k}>{k}</option>)}</select>
      {(!allowed || allowed.length > 0) && <select aria-label="Parent" value={f.parent_id} onChange={(e) => setF({ ...f, parent_id: e.target.value })} title={allowed ? `A ${f.kind} belongs to a ${allowed.join(" or ")}` : undefined}>
        <option value="">{allowed ? `No ${allowed[0]}` : "No parent"}</option>{parents.map((x) => <option key={x.id} value={x.id}>{x.kind}: {x.key} {x.title.slice(0, 40)}</option>)}</select>}
      <select aria-label="T-shirt size" value={f.tshirt_size} onChange={(e) => setF({ ...f, tshirt_size: e.target.value })}><option value="">Size</option>{sizes.map((k) => <option key={k}>{k}</option>)}</select>
      <input aria-label="Story points" placeholder="Points" type="number" min="0" step="any" value={f.story_points} onChange={(e) => setF({ ...f, story_points: e.target.value })} />
      <input aria-label="Estimate in hours" placeholder="Hours" type="number" min="0" step="any" value={f.estimate_hours} onChange={(e) => setF({ ...f, estimate_hours: e.target.value })} />
      {follows ? <span className="muted small">In the sprint of its parent</span> : <>
        {f.kind !== "epic" && <select aria-label="Sprint or phase" value={f.period_id} onChange={(e) => setF({ ...f, period_id: e.target.value })}><option value="">No sprint</option>
          {periods.filter((p) => ["sprint", "phase", "milestone"].includes(p.kind) && p.status === "planned").map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>}
        <select aria-label="Quarter" value={f.quarter_id} onChange={(e) => setF({ ...f, quarter_id: e.target.value })}><option value="">{f.period_id || f.parent_id ? "Quarter from sprint or parent" : "No quarter"}</option>
          {periods.filter((p) => p.kind === "quarter" && p.status !== "closed").map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></>}
      <input aria-label="Assignee" placeholder="Assignee" value={f.assignee} onChange={(e) => setF({ ...f, assignee: e.target.value })} />
      <button type="submit">Add</button>
    </form>
  );
}

/** A number that is saved when the field is left or Enter is pressed, and only when it changed. */
function NumCell({ label, value, onSave }: { label: string; value: number | null; onSave: (v: number | null) => void }) {
  const [t, setT] = useState(value === null ? "" : String(value));
  const [seen, setSeen] = useState(value);
  if (seen !== value) { setSeen(value); setT(value === null ? "" : String(value)); }
  const commit = () => { const v = t.trim() === "" ? null : Number(t); if (v !== value && !(v !== null && Number.isNaN(v))) onSave(v); };
  return <input className="di-num" aria-label={label} type="number" min="0" step="any" value={t} placeholder="–" onChange={(e) => setT(e.target.value)}
    onBlur={commit} onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />;
}

function ItemRow({ ws, i, sizes, parent, periods, open, onOpen, work, statuses, categories, reasons, variance, act, onGone }: {
  ws: string; i: Item; sizes: string[]; parent?: Item; periods: Period[]; open: boolean; onOpen: () => void; work: boolean; statuses: string[]; categories: string[];
  reasons: string[]; variance: string[]; act: Act; onGone: () => void;
}) {
  const est = (body: Partial<Item>, done: string) => void act(() => changeWithReason(ws, i.id, { ...body, revision: i.revision }, reasons), done);
  const sprint = periods.find((p) => p.id === i.period_id);
  return <>
    <tr className={open ? "row-open" : ""}>
      <td><div className="di-keycell"><button type="button" className="link di-keycell__key" onClick={onOpen} aria-expanded={open}>{i.key}</button>
        {work && <>{" "}<button type="button" className="di-editbtn" onClick={onOpen} aria-expanded={open} title="Edit the estimate, parent, sprint and effort">{open ? "Close" : "Edit"}</button></>}</div></td>
      <td>{i.title}{i.unplanned && <span className="pill pill--warn" title="Taken in after the period started">unplanned</span>}</td>
      <td>{i.kind}</td>
      <td>{parent ? <span title={parent.title}>{parent.key}</span> : "–"}</td>
      <td>{work ? <select aria-label={`Status of ${i.key}`} value={i.status} onChange={(e) => void act(() => di.changeItem(ws, i.id, { status: e.target.value, revision: i.revision }))}>
        {statuses.map((s) => <option key={s} value={s}>{STATUS_TITLE[s] ?? s}</option>)}</select> : <span className={`di-status di-status--${i.status}`}>{STATUS_TITLE[i.status] ?? i.status}</span>}</td>
      <td>{sprint?.name ?? "–"}</td><td>{i.assignee || "–"}</td>{work ? <>
        <td><select aria-label={`T-shirt size of ${i.key}`} value={i.tshirt_size || ""} onChange={(e) => est({ tshirt_size: e.target.value }, `${i.key}: size saved.`)}>
          <option value="">–</option>{sizes.map((x) => <option key={x} value={x}>{x}</option>)}</select></td>
        <td><NumCell label={`Story points of ${i.key}`} value={i.story_points} onSave={(v) => est({ story_points: v }, `${i.key}: points saved.`)} /></td>
        <td><NumCell label={`Estimate in hours of ${i.key}`} value={i.estimate_hours} onSave={(v) => est({ estimate_hours: v }, `${i.key}: estimate saved.`)} /></td>
      </> : <><td>{i.tshirt_size || "–"}</td><td>{i.story_points ?? "–"}</td><td>{i.estimate_hours ?? "–"}</td></>}<td>{i.spent_hours ?? 0}</td>
    </tr>
    {open && <tr className="row-open"><td colSpan={11}><ItemDetail ws={ws} id={i.id} work={work} categories={categories} variance={variance} act={act} onGone={onGone} /></td></tr>}
  </>;
}

function ItemDetail({ ws, id, work, categories, variance, act, onGone }: { ws: string; id: string; work: boolean; categories: string[]; variance: string[]; act: Act; onGone: () => void }) {
  const [editLog, setEditLog] = useState<Worklog | null>(null);
  const [vr, setVr] = useState({ category: "", hours: "", note: "" });
  const { data, reload } = useLoad(() => di.item(ws, id), [id]);
  const [log, setLog] = useState({ hours: "", on_date: today(), category: "development", note: "" });
  const [dep, setDep] = useState({ key: "", kind: "blocks" });
  const all = useLoad(() => di.items(ws, {}), [ws]);
  if (!data) return null;
  const run = (f: () => Promise<unknown>, done?: string) => act(f, done).then(() => reload());
  return (
    <div className="di-detail">
      {data.description && <p>{data.description}</p>}
      {work && !data.archived && <ItemEditor ws={ws} id={id} onSaved={() => act(async () => undefined)} />}
      <p className="small muted">Source: {data.source_system} · revision {data.revision}{data.done_on ? ` · done ${day(data.done_on)}` : ""}{data.archived ? " · archived" : ""}</p>
      {work && <div className="di-inline">
        {data.archived
          ? <button type="button" onClick={() => void run(() => di.changeItem(ws, id, { archived: false, revision: data.revision }), `${data.key} restored.`).then(onGone)}>Restore</button>
          : <button type="button" onClick={() => { if (window.confirm(`Archive ${data.key}? It leaves the lists and figures, and keeps its history. It can be restored.`)) void run(() => di.changeItem(ws, id, { archived: true, revision: data.revision }), `${data.key} archived.`).then(onGone); }}>Archive</button>}
        <button type="button" className="link bad" onClick={() => { if (window.confirm(`Delete ${data.key} for good? Only an item without effort, parts, source or decisions can be deleted.`)) void act(() => di.deleteItem(ws, id), `${data.key} deleted.`).then(onGone); }}>Delete</button>
      </div>}
      {data.sources.length > 0 && <p className="small muted">Imported from {data.sources.map((s) => `${s.file}${s.sheet ? `, sheet ${s.sheet}` : ""}, row ${s.row} (${day(s.at)})`).join("; ")}</p>}
      <h4>Estimate history</h4>
      {data.estimates.length === 0 ? <p className="muted small">No estimate yet.</p> : <table className="small"><thead><tr><th>When</th><th /><th>Size</th><th>Points</th><th>Hours</th><th>Why</th><th>By</th></tr></thead><tbody>
        {data.estimates.map((e) => <tr key={e.id}><td>{day(e.at)}</td><td>{e.kind}{e.period_status ? <span className="muted"> ({e.period_status})</span> : null}</td>
          <td>{e.tshirt_size ?? "–"}{e.size_hours !== null ? <span className="muted"> {e.size_hours} h</span> : null}</td><td>{e.story_points ?? "–"}</td><td>{e.estimate_hours ?? "–"}</td>
          <td>{e.reason.replace(/_/g, " ")}{e.note ? <span className="muted"> · {e.note}</span> : null}{e.source !== "native" ? <span className="muted"> · {e.source}</span> : null}</td><td>{e.by}</td></tr>)}</tbody></table>}
      <h4>Effort</h4>
      {data.worklogs.length === 0 ? <p className="muted small">No effort recorded.</p> : <table className="small"><tbody>{data.worklogs.map((w) =>
        <tr key={w.id}><td>{day(w.on_date)}</td><td>{w.person}</td><td>{w.category}</td><td>{w.hours} h</td><td>{w.note}</td>
          {work && w.source_system === "native" && <td className="nowrap"><button type="button" className="link" onClick={() => setEditLog(editLog?.id === w.id ? null : w)}>edit</button>{" "}
            <button type="button" className="link bad" onClick={() => { if (window.confirm(`Remove ${w.hours} h of ${w.person} on ${w.on_date}?`)) void run(() => di.deleteWorklog(ws, w.id), "Effort removed."); }}>remove</button></td>}</tr>)}</tbody></table>}
      {editLog && <form className="di-inline" onSubmit={(e) => { e.preventDefault(); void run(() => di.changeWorklog(ws, editLog.id, { hours: Number(editLog.hours), on_date: editLog.on_date, category: editLog.category, note: editLog.note }), "Effort changed.").then(() => setEditLog(null)); }}>
        <span className="small">Change:</span>
        <input aria-label="Hours" type="number" min="0.1" max="24" step="any" required value={editLog.hours} onChange={(e) => setEditLog({ ...editLog, hours: Number(e.target.value) })} />
        <input aria-label="Day" type="date" max={today()} value={editLog.on_date} onChange={(e) => setEditLog({ ...editLog, on_date: e.target.value })} />
        <select aria-label="Category" value={editLog.category} onChange={(e) => setEditLog({ ...editLog, category: e.target.value })}>{categories.map((c) => <option key={c}>{c}</option>)}</select>
        <input aria-label="Note" value={editLog.note} onChange={(e) => setEditLog({ ...editLog, note: e.target.value })} className="di-grow" />
        <button type="submit">Save</button><button type="button" className="link" onClick={() => setEditLog(null)}>Cancel</button>
      </form>}
      {work && <form className="di-inline" onSubmit={(e) => { e.preventDefault(); void run(() => di.addWorklog(ws, id, { hours: Number(log.hours), on_date: log.on_date, category: log.category, note: log.note }), "Effort recorded.").then(() => setLog({ ...log, hours: "", note: "" })); }}>
        <input aria-label="Hours" placeholder="Hours" type="number" min="0.1" max="24" step="any" required value={log.hours} onChange={(e) => setLog({ ...log, hours: e.target.value })} />
        <input aria-label="Day" type="date" max={today()} value={log.on_date} onChange={(e) => setLog({ ...log, on_date: e.target.value })} />
        <select aria-label="Category" value={log.category} onChange={(e) => setLog({ ...log, category: e.target.value })}>{categories.map((c) => <option key={c}>{c}</option>)}</select>
        <input aria-label="Note" placeholder="Note" value={log.note} onChange={(e) => setLog({ ...log, note: e.target.value })} className="di-grow" />
        <button type="submit">Record</button>
      </form>}
      <h4>Why effort differed from the estimate</h4>
      {data.variance_reasons.length === 0 ? <p className="muted small">No reason recorded.</p> : <ul className="small">{data.variance_reasons.map((v) =>
        <li key={v.id}>{v.category.replace(/_/g, " ")}{v.hours !== null ? ` · ${v.hours} h` : ""}{v.note ? ` · ${v.note}` : ""} <span className="muted">({v.by}, {day(v.at)})</span>{" "}
          {work && <button type="button" className="link bad" onClick={() => void run(() => di.deleteVariance(ws, v.id), "Reason removed.")}>remove</button>}</li>)}</ul>}
      {work && <form className="di-inline" onSubmit={(e) => { e.preventDefault(); void run(() => di.addVariance(ws, id, { category: vr.category, hours: vr.hours ? Number(vr.hours) : null, note: vr.note }), "Reason recorded.").then(() => setVr({ category: "", hours: "", note: "" })); }}>
        <select aria-label="Reason" required value={vr.category} onChange={(e) => setVr({ ...vr, category: e.target.value })}><option value="">Reason…</option>{variance.map((c) => <option key={c} value={c}>{c.replace(/_/g, " ")}</option>)}</select>
        <input aria-label="Hours it explains" placeholder="Hours" type="number" min="0" step="any" value={vr.hours} onChange={(e) => setVr({ ...vr, hours: e.target.value })} />
        <input aria-label="Note" placeholder="Note" value={vr.note} onChange={(e) => setVr({ ...vr, note: e.target.value })} className="di-grow" />
        <button type="submit">Add</button>
      </form>}
      <h4>Dependencies</h4>
      {data.dependencies.length === 0 ? <p className="muted small">None.</p> : <ul className="small">{data.dependencies.map((d) =>
        <li key={d.id}>{d.from_key} {d.kind.replace("_", " ")} {d.to_key} {work && <button type="button" className="link" onClick={() => void run(() => di.dropDependency(ws, d.id))}>remove</button>}</li>)}</ul>}
      {work && <form className="di-inline" onSubmit={(e) => {
        e.preventDefault();
        const to = all.data?.items.find((x) => x.key.toLowerCase() === dep.key.trim().toLowerCase());
        if (!to) { void act(async () => { throw new Error(`There is no work item ${dep.key}.`); }); return; }
        void run(() => di.addDependency(ws, id, { to_item_id: to.id, kind: dep.kind }), "Dependency recorded.").then(() => setDep({ ...dep, key: "" }));
      }}>
        <span className="small">{data.key}</span>
        <select aria-label="Kind of dependency" value={dep.kind} onChange={(e) => setDep({ ...dep, kind: e.target.value })}><option value="blocks">blocks</option><option value="depends_on">depends on</option><option value="relates">relates to</option></select>
        <input aria-label="Other item key" placeholder="Key of the other item" value={dep.key} onChange={(e) => setDep({ ...dep, key: e.target.value })} />
        <button type="submit">Add</button>
      </form>}
    </div>
  );
}
