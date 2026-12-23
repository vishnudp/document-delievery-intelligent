import { Fragment, useMemo, useState } from "react";
import "../components/folds.css";
import { useLoad } from "../components/useLoad";
import { DeviationReport, EstimateHistory, EstimateSheet } from "./Estimation";
import { ItemEditor } from "./ItemEditor";
import { ItemView, type PlanFigures } from "./ItemView";
import { FoldBar, FoldHead, latestOf, runningFirst, useFolds } from "./fold";
import { di, day, pct, STATUS_TITLE, type AgentRun, type PlanData, type PlanNode, type PlanQuarter } from "./client";

/** The plan as a hierarchy: quarter → sprint → story → task, or epic → story → task, with the estimate roll-up, capacity and
 *  effort at every level (backend/app/delivery/hierarchy.py), and estimation by T-shirt size. */

type View = "time" | "epic" | "estimation";
interface Ed { ws: string; can: boolean; reload: () => Promise<void> }
interface Filters { quarter: string; sprint: string; epic: string; status: string; assignee: string; kind: string; flagged: boolean; q: string }
const NONE: Filters = { quarter: "", sprint: "", epic: "", status: "", assignee: "", kind: "", flagged: false, q: "" };

const FLAG: Record<string, [string, string]> = {
  no_estimate: ["No estimate", "Neither hours, a size nor estimated parts"],
  parts_over: ["Parts above size", "Its parts add up to more than its size allows (setting estimation.size_tolerance)"],
  parts_under: ["Parts below size", "Its parts add up to less than its size: parts may be missing, or the size is too big"],
  overrun: ["Over estimate", "Done, and took more than the estimate plus the tolerance"],
};
const BASIS: Record<string, string> = { hours: "own hours", size: "from its T-shirt size", parts: "sum of its parts" };
const h = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${Math.round(v * 10) / 10}`);

function all(p: PlanData): PlanNode[] {
  const out: PlanNode[] = [];
  const walk = (n: PlanNode) => { out.push(n); n.children.forEach(walk); };
  [...p.epics, ...p.without_epic].forEach(walk);
  return out;
}

export function Plan({ ws, can }: { ws: string; can: Set<string> }) {
  const { data, error, reload } = useLoad(() => di.plan(ws), [ws]);
  // the home page can ask for a view (sessionStorage di.plan.open = "deviation"): the deviation report, items over their estimate
  const [view, setView] = useState<View>(() => (sessionStorage.getItem("di.plan.open") ? "estimation" : "time"));
  const [f, setF] = useState<Filters>(NONE);
  const set = (k: keyof Filters, v: string | boolean) => setF((x) => ({ ...x, [k]: v, ...(k === "quarter" ? { sprint: "" } : {}) }));
  const nodes = useMemo(() => (data ? all(data) : []), [data]);
  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);
  const epicOf = (n: PlanNode): string | null => { let x: PlanNode | undefined = n; const seen = new Set<string>(); while (x && !seen.has(x.id)) { seen.add(x.id); if (x.kind === "epic") return x.id; x = x.parent_id ? byId.get(x.parent_id) : undefined; } return null; };
  const people = [...new Set(nodes.map((n) => n.assignee).filter(Boolean))].sort();
  const kinds = [...new Set(nodes.map((n) => n.kind))];
  const statuses = [...new Set(nodes.map((n) => n.status))];
  const quarters = data?.quarters ?? [];
  const sprints = quarters.filter((q) => !f.quarter || q.period?.id === f.quarter).flatMap((q) => q.sprints.map((s) => s.period));

  /** a node is shown when it or something below it matches */
  const own = (n: PlanNode) => (!f.status || n.status === f.status) && (!f.assignee || n.assignee === f.assignee) && (!f.kind || n.kind === f.kind)
    && (!f.flagged || n.flags.length > 0) && (!f.q || `${n.key} ${n.title}`.toLowerCase().includes(f.q.toLowerCase())) && (!f.epic || epicOf(n) === f.epic);
  const keep = (list: PlanNode[]): PlanNode[] => list.flatMap((n) => { const c = keep(n.children); return own(n) || c.length ? [{ ...n, children: c }] : []; });
  const ed: Ed = { ws, can: can.has("delivery_work"), reload: async () => { await reload(); } };
  const filtering = f.status || f.assignee || f.kind || f.flagged || f.q || f.epic;

  return (
    <div>
      {error && <div className="notice notice--error" role="alert">{error}</div>}
      <HowItWorks data={data} />
      <div className="tabs tabs--small" role="tablist" aria-label="Plan views">
        {([["time", "By quarter and sprint"], ["epic", "By epic"], ["estimation", "Estimation"]] as [View, string][]).map(([k, t]) =>
          <button key={k} type="button" role="tab" aria-selected={view === k} onClick={() => setView(k)}>{t}</button>)}
      </div>
      {view !== "estimation" && <div className="di-filters" aria-label="Filters">
        <select aria-label="Quarter" value={f.quarter} onChange={(e) => set("quarter", e.target.value)}><option value="">All quarters</option>{quarters.map((q) => q.period && <option key={q.period.id} value={q.period.id}>{q.period.name}</option>)}</select>
        {view === "time" && <select aria-label="Sprint" value={f.sprint} onChange={(e) => set("sprint", e.target.value)}><option value="">All sprints</option>{sprints.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
        <select aria-label="Epic" value={f.epic} onChange={(e) => set("epic", e.target.value)}><option value="">All epics</option>{data?.epics.map((e) => <option key={e.id} value={e.id}>{e.key} {e.title}</option>)}</select>
        <select aria-label="Status" value={f.status} onChange={(e) => set("status", e.target.value)}><option value="">Any status</option>{statuses.map((s) => <option key={s} value={s}>{STATUS_TITLE[s] ?? s}</option>)}</select>
        <select aria-label="Kind" value={f.kind} onChange={(e) => set("kind", e.target.value)}><option value="">Any kind</option>{kinds.map((k) => <option key={k} value={k}>{k}</option>)}</select>
        <select aria-label="Assignee" value={f.assignee} onChange={(e) => set("assignee", e.target.value)}><option value="">Anybody</option>{people.map((p) => <option key={p} value={p}>{p}</option>)}</select>
        <label className="small"><input type="checkbox" checked={f.flagged} onChange={(e) => set("flagged", e.target.checked)} /> Only flagged</label>
        <input aria-label="Search" placeholder="Key or title" value={f.q} onChange={(e) => set("q", e.target.value)} />
        {JSON.stringify(f) !== JSON.stringify(NONE) && <button type="button" className="link" onClick={() => setF(NONE)}>Clear filters</button>}
        <button type="button" className="link" onClick={() => void reload()}>Refresh</button>
      </div>}
      {!data ? <p className="muted">Loading…</p>
        : view === "time" ? <ByTime data={data} f={f} keep={keep} filtering={!!filtering} ed={ed} />
        : view === "epic" ? <ByEpic data={data} f={f} keep={keep} ed={ed} />
        : <Estimation ws={ws} data={data} nodes={nodes} can={can} reload={ed.reload} />}
    </div>
  );
}

function HowItWorks({ data }: { data: PlanData | null }) {
  return (
    <details className="di-how">
      <summary>How the plan and estimation work</summary>
      <div className="di-two">
        <div>
          <h4>The structure</h4>
          <ul className="small">
            <li><strong>Quarter</strong> holds <strong>sprints</strong> and <strong>releases</strong> (and phases and milestones in hybrid projects).</li>
            <li><strong>Epic</strong> is planned for a quarter (and release). It spans sprints, so it is never put into one sprint.</li>
            <li><strong>Story</strong>, requirement, spike or support item belongs to an epic and is committed to a <strong>sprint</strong>.</li>
            <li><strong>Task</strong> and <strong>sub-task</strong> belong to a story or bug and are always in the sprint of their parent; they move with it.</li>
          </ul>
        </div>
        <div>
          <h4>The estimation flow</h4>
          <ol className="small">
            <li><strong>Quarter planning</strong>: each epic gets a T-shirt size, which the sizing table turns into hours. Compared with the capacity of the quarter's sprints.</li>
            <li><strong>Refinement</strong>: stories get story points and a size or hours.</li>
            <li><strong>Sprint planning</strong>: tasks get hours. What the sprint commits is compared with its capacity.</li>
            <li><strong>Work</strong>: effort is recorded by category; QA categories count as QA.</li>
            <li><strong>Roll-up</strong>: a parent's estimate is the sum of its parts when they are estimated, otherwise its own. An epic shows its size next to what its stories add up to.</li>
            <li><strong>Review and calibration</strong>: at the sprint review and quarter closure, effort is compared with the estimate. A new sizing table is proposed, and changes only when someone who may approve estimation approves it.</li>
          </ol>
        </div>
      </div>
      {data && <p className="small">Sizing table: {Object.entries(data.sizes).map(([s, n]) => `${s} = ${n} h`).join(" · ")}. Tolerance {pct(data.tolerance)}. QA categories: {data.qa_categories.join(", ") || "none"}. Change these on the Settings tab (group Estimation).</p>}
    </details>
  );
}

function Bar({ value, max, label }: { value: number; max: number | null; label: string }) {
  if (!max) return <span className="muted small">{label}: {h(value)} h, no capacity set</span>;
  const r = value / max;
  return (
    <span className="di-bar" title={`${label}: ${h(value)} of ${h(max)} h`}>
      <span className="di-bar__track"><span className={`di-bar__fill ${r > 1 ? "di-bar__fill--over" : r > 0.9 ? "di-bar__fill--full" : ""}`} style={{ width: `${Math.min(r, 1) * 100}%` }} /></span>
      <span className="small">{label}: <strong>{h(value)}</strong> of {h(max)} h ({pct(r)})</span>
    </span>
  );
}

function ByTime({ data, f, keep, filtering, ed }: { data: PlanData; f: Filters; keep: (l: PlanNode[]) => PlanNode[]; filtering: boolean; ed: Ed }) {
  const quarters = runningFirst(data.quarters.filter((q) => !f.quarter || q.period?.id === f.quarter), (q) => q.period);
  const blocks: PlanQuarter[] = [...quarters,
    ...(!f.quarter && (data.outside_quarters.sprints.length || data.outside_quarters.not_in_a_sprint.length) ? [data.outside_quarters] : [])];
  const qid = (q: PlanQuarter) => `q:${q.period?.id ?? "none"}`;
  const sprintsOf = (q: PlanQuarter) => runningFirst(q.sprints.filter((s) => !f.sprint || s.period.id === f.sprint), (s) => s.period);
  const ids = blocks.flatMap((q) => [qid(q), ...sprintsOf(q).map((s) => `s:${s.period.id}`)]);
  const lq = latestOf(quarters, (q) => q.period) ?? blocks[0];
  const ls = lq && latestOf(lq.sprints, (s) => s.period);
  const fold = useFolds(ids, [lq && qid(lq), ls && `s:${ls.period.id}`].filter(Boolean) as string[], filtering || !!f.sprint);
  const [open, setOpen] = useState<string | null>(null);
  if (!blocks.length) return <p className="muted">No quarters yet. Add a quarter, then sprints inside it, on the Work tab.</p>;
  const nS = blocks.reduce((n, q) => n + sprintsOf(q).length, 0);
  return <>
    <FoldBar ids={ids} open={fold.open} all={fold.all} none={fold.none}
      what={`${blocks.length} ${blocks.length === 1 ? "quarter" : "quarters"}, ${nS} ${nS === 1 ? "sprint" : "sprints"}, the running one first`} />
    {blocks.map((q) => {
    const sprints = sprintsOf(q);
    const loose = keep(q.not_in_a_sprint.map((n) => ({ ...n, children: [] })));
    const epics = q.epics.filter((e) => (!f.epic || e.id === f.epic) && (!f.flagged || e.flags.length));
    const id = qid(q), isOpen = fold.open.has(id);
    return (
      <section key={id} className={`di-quarter di-fold${isOpen ? " di-fold--open" : ""}`}>
        <FoldHead id={id} open={isOpen} flip={fold.flip} level={2}
          title={<>{q.period ? q.period.name : "Not in a quarter"} {q.period && <span className={`pill ${q.period.status === "active" ? "pill--ok" : ""}`}>{q.period.status}</span>}</>}
          aside={<>{q.period && <>{day(q.period.starts_on)} – {day(q.period.ends_on)}{q.releases.length ? ` · ${q.releases.map((r) => r.name).join(", ")}` : ""}</>}
            {!isOpen && <>{q.period ? " · " : ""}{sprints.length} {sprints.length === 1 ? "sprint" : "sprints"}{q.period ? ` · committed ${h(q.committed_h)} of ${h(q.capacity_h)} h` : ""}</>}</>} />
        {isOpen && <div id={`fold-${id}`} className="di-fold__body">
        {q.period && <div className="di-bars">
          <Bar value={q.epic_size_h ?? 0} max={q.capacity_h} label="Epics by size" />
          <Bar value={q.committed_h} max={q.capacity_h} label="Committed to sprints" />
        </div>}
        {!f.sprint && epics.length > 0 && <div className="table-wrap"><table className="di-plan">
          <thead><tr><th>Epic</th><th>Size</th><th className="num">Size h</th><th className="num">Stories add up to</th><th className="num">Spent h</th><th>Flags</th><th /></tr></thead>
          <tbody>{epics.map((e) => <Fragment key={e.id}><tr><td><code>{e.key}</code> {e.title} <span className="muted small">{STATUS_TITLE[e.status] ?? e.status}</span></td><td>{e.size ?? "–"}</td>
            <td className="num">{h(e.size_h)}</td><td className="num">{h(e.estimate_h)}</td><td className="num">{h(e.spent_h)}</td><td><Flags flags={e.flags} /></td>
            <td><RowButtons id={e.id} open={open} setOpen={setOpen} canEdit={ed.can} /></td></tr>
            {open?.endsWith(`:${e.id}`) && <tr className="row-open"><td colSpan={7}><OpenRow id={e.id} open={open} setOpen={setOpen} ed={ed} plan={e} /></td></tr>}</Fragment>)}</tbody>
        </table></div>}
        {sprints.length > 1 && (() => {
          const sids = sprints.map((s) => `s:${s.period.id}`), n = sids.filter((x) => fold.open.has(x)).length;
          return <div className="folds__bar di-foldbar di-foldbar--inner" role="group" aria-label={`Open or close the sprints of ${q.period?.name ?? "this block"}`}>
            <span className="small muted">{sprints.length} sprints, the running one first · {n} open</span>
            <button type="button" className="folds__all" disabled={n === sids.length} onClick={() => fold.some(sids, true)}>Expand all sprints</button>
            <button type="button" className="folds__all" disabled={n === 0} onClick={() => fold.some(sids, false)}>Collapse all sprints</button>
          </div>;
        })()}
        {sprints.map((s) => {
          const rows = keep(s.items);
          if (filtering && !rows.length) return null;
          const t = s.totals;
          const sid = `s:${s.period.id}`, sOpen = fold.open.has(sid);
          return (
            <div key={s.period.id} className={`di-sprint di-fold${sOpen ? " di-fold--open" : ""}`}>
              <FoldHead id={sid} open={sOpen} flip={fold.flip} level={3}
                title={<>{s.period.name} <span className={`pill ${s.period.status === "active" ? "pill--ok" : s.period.status === "closed" ? "" : "pill--warn"}`}>{s.period.status}</span></>}
                aside={<>{day(s.period.starts_on)} – {day(s.period.ends_on)}{!sOpen && <> · {t.done} of {t.items} done · committed {h(t.committed_h)} of {h(t.capacity_h)} h</>}</>} />
              {sOpen && <div id={`fold-${sid}`} className="di-fold__body">
                <div className="di-bars">
                  <Bar value={t.committed_h} max={t.capacity_h} label="Committed" />
                  <span className="small">{t.done} of {t.items} done · {h(t.points)} points · spent {h(t.spent_h)} h (dev {h(t.spent_dev_h)}, QA {h(t.spent_qa_h)}) · remaining {h(t.remaining_h)} h{t.unestimated ? <> · <span className="warn-text">{t.unestimated} without an estimate</span></> : ""}</span>
                </div>
                {rows.length ? <Tree rows={rows} ed={ed} /> : <p className="muted small">Nothing in this sprint{filtering ? " matches the filters" : ""}.</p>}
              </div>}
            </div>
          );
        })}
        {!f.sprint && loose.length > 0 && <div className="di-sprint"><h3>Not in a sprint yet</h3><Tree rows={loose} ed={ed} /></div>}
        </div>}
      </section>
    );
  })}</>;
}

function ByEpic({ data, f, keep, ed }: { data: PlanData; f: Filters; keep: (l: PlanNode[]) => PlanNode[]; ed: Ed }) {
  const inQ = (n: PlanNode) => !f.quarter || n.quarter_id === f.quarter;
  const lq = latestOf(data.quarters, (q) => q.period)?.period?.id;
  const rank = (n: PlanNode) => data.quarters.find((q) => q.period?.id === n.quarter_id)?.period?.starts_on ?? "";
  const epics = keep(data.epics.filter(inQ)).sort((a, b) => Number(b.quarter_id === lq) - Number(a.quarter_id === lq) || rank(b).localeCompare(rank(a)));  // the running quarter's epics on top, then the newest
  const rest = f.epic ? [] : keep(data.without_epic.filter(inQ));
  const ids = [...epics.map((e) => `e:${e.id}`), ...(rest.length ? ["e:rest"] : [])];
  const latest = epics.filter((e) => lq && e.quarter_id === lq).map((e) => `e:${e.id}`);
  const filtering = !!(f.status || f.assignee || f.kind || f.flagged || f.q || f.epic);
  const fold = useFolds(ids, latest.length ? latest : ids.slice(0, 1), filtering);
  const [open, setOpen] = useState<string | null>(null);
  return <>
    {ids.length > 0 && <FoldBar ids={ids} open={fold.open} all={fold.all} none={fold.none} what={`${epics.length} ${epics.length === 1 ? "epic" : "epics"}, the running quarter first`} />}
    {epics.map((e) => {
      const id = `e:${e.id}`, isOpen = fold.open.has(id);
      return (
      <section key={e.id} className={`di-sprint di-fold${isOpen ? " di-fold--open" : ""}`}>
        <FoldHead id={id} open={isOpen} flip={fold.flip} level={3}
          title={<><code>{e.key}</code> {e.title} {e.size && <span className="pill">{e.size} = {h(e.size_h)} h</span>} <Flags flags={e.flags} /></>}
          aside={<>{e.children_done} of {e.children_total} done · estimate {h(e.estimate_h)} h ({e.basis ? BASIS[e.basis] : "none"}) · spent {h(e.spent_h)} h</>} />
        {isOpen && <div id={`fold-${id}`} className="di-fold__body">
          <div className="di-fold__tools"><span className="small muted">The epic:</span> <RowButtons id={e.id} open={open} setOpen={setOpen} canEdit={ed.can} /></div>
          {open?.endsWith(`:${e.id}`) && <OpenRow id={e.id} open={open} setOpen={setOpen} ed={ed} plan={e} />}
          {e.size_h ? <div className="di-bars"><Bar value={e.children_h ?? 0} max={e.size_h} label="Stories against the epic's size" /><Bar value={e.spent_h ?? 0} max={e.estimate_h} label="Effort against estimate" /></div> : null}
          {e.children.length ? <Tree rows={e.children} sprintColumn ed={ed} /> : <p className="muted small">No stories yet: split the epic into stories in refinement.</p>}
        </div>}
      </section>);
    })}
    {rest.length > 0 && <section className={`di-sprint di-fold${fold.open.has("e:rest") ? " di-fold--open" : ""}`}>
      <FoldHead id="e:rest" open={fold.open.has("e:rest")} flip={fold.flip} level={3} title="Without an epic" aside={`${rest.length} ${rest.length === 1 ? "item" : "items"}`} />
      {fold.open.has("e:rest") && <div id="fold-e:rest" className="di-fold__body"><p className="muted small">Work that belongs to no epic counts towards no quarter objective.</p><Tree rows={rest} sprintColumn ed={ed} /></div>}
    </section>}
    {!epics.length && !rest.length && <p className="muted">Nothing matches.</p>}
  </>;
}

/** View (everybody) and Edit (who may change work), side by side; the open one shows below the row. `open` is "view:<id>" or "edit:<id>". */
function RowButtons({ id, open, setOpen, canEdit }: { id: string; open: string | null; setOpen: (v: string | null) => void; canEdit: boolean }) {
  const btn = (mode: "view" | "edit", label: string) => {
    const on = open === `${mode}:${id}`;
    return <button type="button" className={`di-editbtn di-rowbtn--${mode}${on ? " is-on" : ""}`} aria-expanded={on} onClick={() => setOpen(on ? null : `${mode}:${id}`)}>{on ? "Close" : label}</button>;
  };
  return <span className="di-rowbtns">{btn("view", "View")}{canEdit && btn("edit", "Edit")}</span>;
}

function OpenRow({ id, open, setOpen, ed, plan }: { id: string; open: string | null; setOpen: (v: string | null) => void; ed: Ed; plan?: PlanFigures }) {
  if (open === `view:${id}`) return <ItemView ws={ed.ws} id={id} plan={plan} />;
  if (open === `edit:${id}`) return <ItemEditor ws={ed.ws} id={id} onSaved={ed.reload} onClose={() => setOpen(null)} />;
  return null;
}

function Flags({ flags }: { flags: string[] }) {
  return <>{flags.map((x) => <span key={x} className={`pill ${x === "no_estimate" || x === "overrun" ? "pill--bad" : "pill--warn"}`} title={FLAG[x]?.[1]}>{FLAG[x]?.[0] ?? x}</span>)}</>;
}

function Tree({ rows, sprintColumn, ed }: { rows: PlanNode[]; sprintColumn?: boolean; ed: Ed }) {
  const [shut, setShut] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<string | null>(null);
  const cols = (sprintColumn ? 10 : 9) + 1;
  const toggle = (id: string) => setShut((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const line = (n: PlanNode, depth: number): JSX.Element => (
    <Fragment key={n.id}>
      <tr className={`di-tree di-tree--${n.kind}`}>
        <td style={{ paddingLeft: `${0.4 + depth * 1.4}rem` }}>
          {n.children.length ? <button type="button" className="link di-twist" aria-expanded={!shut.has(n.id)} onClick={() => toggle(n.id)}>{shut.has(n.id) ? "▸" : "▾"}</button> : <span className="di-twist" />}
          <code>{n.key}</code> <span className="muted small">{n.kind}</span> {n.title}{n.unplanned && <span className="pill pill--warn" title="Came in after the sprint started">unplanned</span>}
        </td>
        {sprintColumn && <td>{n.sprint ?? "–"}</td>}
        <td><span className={`di-status di-status--${n.status}`}>{STATUS_TITLE[n.status] ?? n.status}</span></td>
        <td>{n.assignee || "–"}</td>
        <td>{n.size ?? "–"}</td>
        <td className="num">{n.points ?? "–"}</td>
        <td className="num" title={n.basis ? BASIS[n.basis] : "no estimate"}>{h(n.estimate_h)}{n.basis === "parts" && <span className="muted small"> Σ</span>}{n.basis === "size" && <span className="muted small"> T</span>}</td>
        <td className="num" title={`development ${h(n.spent_dev_h)} h, QA ${h(n.spent_qa_h)} h`}>{h(n.spent_h)}</td>
        <td className="num">{h(n.remaining_h)}</td>
        <td><Flags flags={n.flags} /></td>
        <td><RowButtons id={n.id} open={open} setOpen={setOpen} canEdit={ed.can} /></td>
      </tr>
      {open?.endsWith(`:${n.id}`) && <tr className="row-open"><td colSpan={cols}><OpenRow id={n.id} open={open} setOpen={setOpen} ed={ed} plan={n} /></td></tr>}
      {!shut.has(n.id) && n.children.map((c) => line(c, depth + 1))}
    </Fragment>
  );
  return (
    <div className="table-wrap"><table className="di-plan">
      <thead><tr><th>Item</th>{sprintColumn && <th>Sprint</th>}<th>Status</th><th>Assignee</th><th>Size</th><th className="num">Points</th>
        <th className="num" title="Σ: sum of its parts · T: from its T-shirt size">Estimate h</th><th className="num">Spent h</th><th className="num">Remaining h</th><th>Flags</th><th /></tr></thead>
      <tbody>{rows.map((r) => line(r, 0))}</tbody>
    </table></div>
  );
}

function median(xs: number[]): number | null {
  if (!xs.length) return null;
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

type EstView = "edit" | "history" | "deviation" | "sizes";

function Estimation({ ws, data, nodes, can, reload }: { ws: string; data: PlanData; nodes: PlanNode[]; can: Set<string>; reload: () => Promise<void> }) {
  const [sub, setSub] = useState<EstView>(() => (sessionStorage.getItem("di.plan.open") === "deviation" ? "deviation" : "edit"));
  const [key, setKey] = useState(0);
  const canEdit = can.has("delivery_work");
  return (
    <div>
      <div className="tabs tabs--small" role="tablist" aria-label="Estimation views">
        {([["edit", canEdit ? "Edit estimates" : "Estimates"], ["history", "History by quarter"], ["deviation", "Deviation report"], ["sizes", "By T-shirt size and review"]] as [EstView, string][]).map(([k, t]) =>
          <button key={k} type="button" role="tab" aria-selected={sub === k} onClick={() => setSub(k)}>{t}</button>)}
      </div>
      {sub === "edit" ? <EstimateSheet ws={ws} canEdit={canEdit} onSaved={async () => { await reload(); setKey((x) => x + 1); }} />
        : sub === "history" ? <EstimateHistory key={key} ws={ws} />
        : sub === "deviation" ? <DeviationReport key={key} ws={ws} canEdit={canEdit} />
        : <SizeReview ws={ws} data={data} nodes={nodes} can={can} />}
    </div>
  );
}

function SizeReview({ ws, data, nodes, can }: { ws: string; data: PlanData; nodes: PlanNode[]; can: Set<string> }) {
  const [run, setRun] = useState<AgentRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const done = nodes.filter((n) => n.status === "done" && n.spent_h);
  const rows = Object.entries(data.sizes).map(([size, hours]) => {
    const got = done.filter((n) => n.size === size);
    const med = median(got.map((n) => n.spent_h ?? 0));
    const dev = got.reduce((a, n) => a + (n.spent_dev_h ?? 0), 0);
    const qa = got.reduce((a, n) => a + (n.spent_qa_h ?? 0), 0);
    return { size, hours, n: got.length, med, ratio: med !== null && hours ? med / hours : null, dev, qa };
  });
  const est = done.filter((n) => n.estimate_h);
  const within = est.filter((n) => Math.abs((n.spent_h ?? 0) - (n.estimate_h ?? 0)) <= data.tolerance * (n.estimate_h ?? 0));
  const sumE = est.reduce((a, n) => a + (n.estimate_h ?? 0), 0);
  const sumA = est.reduce((a, n) => a + (n.spent_h ?? 0), 0);
  async function review() {
    setBusy(true);
    setProblem(null);
    try { setRun(await di.runAgent(ws, "estimation_review", { propose: true })); } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <div>
      <div className="di-grid">
        <div className="card"><div className="muted small">Finished items with effort</div><div className="di-big">{done.length}</div></div>
        <div className="card"><div className="muted small">Estimates met (within {pct(data.tolerance)})</div><div className="di-big">{est.length ? pct(within.length / est.length) : "–"}</div></div>
        <div className="card"><div className="muted small">Effort against estimate</div><div className="di-big">{sumE ? `${sumA >= sumE ? "+" : ""}${pct(sumA / sumE - 1)}` : "–"}</div><div className="muted small">{h(sumA)} h spent on {h(sumE)} h estimated</div></div>
      </div>
      <h3 className="settings__h">By T-shirt size</h3>
      <div className="table-wrap"><table className="di-plan">
        <thead><tr><th>Size</th><th className="num">Table h</th><th className="num">Finished items</th><th className="num">Median effort h</th><th className="num">Effort / table</th><th className="num">Development h</th><th className="num">QA h</th><th className="num">QA share</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.size}>
          <td><strong>{r.size}</strong></td><td className="num">{r.hours}</td><td className="num">{r.n}</td><td className="num">{h(r.med)}</td>
          <td className="num">{r.ratio === null ? "–" : <span className={Math.abs(r.ratio - 1) > data.tolerance ? "warn-text" : ""}>{pct(r.ratio)}</span>}</td>
          <td className="num">{h(r.dev)}</td><td className="num">{h(r.qa)}</td><td className="num">{r.dev + r.qa ? pct(r.qa / (r.dev + r.qa)) : "–"}</td>
        </tr>)}</tbody>
      </table></div>
      <p className="muted small">An item's effort is its own plus that of its parts. A size is off when its median is more than {pct(data.tolerance)} away from the table; it is calibrated only with enough finished items (setting estimation.calibration_min_sample).</p>
      {can.has("delivery_work") && <p><button type="button" className="primary" disabled={busy} onClick={() => void review()}>{busy ? "Reviewing…" : "Run the estimation review"}</button>
        <span className="muted small"> It proposes a new sizing table in Decisions when sizes are off; a person who may approve estimation decides.</span></p>}
      {problem && <div className="notice notice--error" role="alert">{problem}</div>}
      {run?.output && <div className="card"><p><strong>{run.output.summary}</strong> <span className="pill">confidence {run.output.confidence}</span></p>
        <ul className="di-findings">{run.output.findings.map((x, i) => <li key={i} className={`di-finding di-finding--${x.severity}`}>{x.statement}</li>)}</ul>
        {run.output.decisions.length > 0 && <p className="small">{run.output.decisions.length} proposal(s) are in Decisions.</p>}</div>}
    </div>
  );
}
