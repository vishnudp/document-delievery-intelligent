import { Fragment, useMemo, useState, useEffect } from "react";
import { currentUser } from "../api";
import { useLoad } from "../components/useLoad";
import { download } from "./common";
import { di, pct, STATUS_TITLE, type DevSummary, type EstRow, type Estimate } from "./client";

/** Estimation over time (backend/app/delivery/estimation_report.py): the estimates edited in place, their history quarter by
 *  quarter, and how far effort was from them. */

const h = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${Math.round(v * 10) / 10}`);
const signed = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${v > 0 ? "+" : ""}${pct(v)}`);
const words = (s: string) => s.replace(/_/g, " ");
const BASIS: Record<string, string> = { hours: "own hours", size: "from its T-shirt size", parts: "sum of its parts" };

interface Draft { tshirt_size: string; story_points: string; estimate_hours: string; reason: string; note: string }
const str = (v: number | null) => (v === null ? "" : String(v));
const num = (s: string) => (s.trim() === "" ? null : Number(s));

/** Every item with its own size, points and hours, changed in place. A change of an item in a running or closed sprint asks why. */
export function EstimateSheet({ ws, canEdit, onSaved }: { ws: string; canEdit: boolean; onSaved: () => void | Promise<void> }) {
  const { data, error, reload } = useLoad(() => di.estimationSheet(ws), [ws]);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [f, setF] = useState({ quarter: "", kind: "", q: "", only: "" });
  const rows = useMemo(() => (data?.items ?? []).filter((r) => (!f.quarter || r.quarter_id === f.quarter) && (!f.kind || r.kind === f.kind)
    && (!f.q || `${r.key} ${r.title}`.toLowerCase().includes(f.q.toLowerCase()))
    && (f.only !== "none" || r.estimate_h === null) && (f.only !== "revised" || r.revisions > 0) && (f.only !== "open" || !["done", "cancelled"].includes(r.status))), [data, f]);
  if (!data) return <p className="muted">{error ?? "Loading…"}</p>;
  const kinds = [...new Set(data.items.map((r) => r.kind))];
  const start = (r: EstRow): Draft => ({ tshirt_size: r.tshirt_size, story_points: str(r.story_points), estimate_hours: str(r.estimate_hours), reason: "", note: "" });
  const draft = (r: EstRow) => drafts[r.id] ?? start(r);
  const changed = (r: EstRow) => { const d = draft(r), s = start(r); return d.tshirt_size !== s.tshirt_size || d.story_points !== s.story_points || d.estimate_hours !== s.estimate_hours; };
  const edit = (r: EstRow, k: keyof Draft, v: string) => {
    setSaved(null);
    setProblem((p) => { const n = { ...p }; delete n[r.id]; return n; });
    setDrafts((x) => ({ ...x, [r.id]: { ...draft(r), [k]: v } }));
  };
  const undo = (r: EstRow) => setDrafts((x) => { const n = { ...x }; delete n[r.id]; return n; });
  const dirty = data.items.filter((r) => drafts[r.id] && changed(r));

  async function save(r: EstRow) {
    const d = draft(r), s = start(r);
    if (r.committed && !d.reason) { setProblem((p) => ({ ...p, [r.id]: `${r.key} is in ${r.sprint} (${r.sprint_status}): choose why its estimate changes.` })); return; }
    const body: Record<string, unknown> = { revision: r.revision };
    if (d.tshirt_size !== s.tshirt_size) body.tshirt_size = d.tshirt_size;
    if (d.story_points !== s.story_points) body.story_points = num(d.story_points);
    if (d.estimate_hours !== s.estimate_hours) body.estimate_hours = num(d.estimate_hours);
    if (d.reason) { body.estimate_reason = d.reason; body.estimate_note = d.note; }
    setBusy(r.id);
    setProblem((p) => { const n = { ...p }; delete n[r.id]; return n; });
    try {
      await di.changeItem(ws, r.id, body);
      undo(r);
      await reload();
      await onSaved();
      setSaved(`${r.key} saved: the change is kept as a re-estimate${d.reason ? ` (${words(d.reason)})` : ""}.`);
    } catch (e) { setProblem((p) => ({ ...p, [r.id]: (e as Error).message })); } finally { setBusy(null); }
  }

  const cols = canEdit ? 12 : 11;
  return (
    <div>
      <p className="muted small">Change size, story points or hours in the table and save the row. The first estimate of an item is kept as its original; every change is a
        re-estimate. In a running or closed sprint the item is committed, so a change needs a reason (setting estimation.revision_reasons).
        An item whose parts have hours takes its estimate from them (Σ).</p>
      <div className="di-filters" aria-label="Filters">
        <select aria-label="Quarter" value={f.quarter} onChange={(e) => setF({ ...f, quarter: e.target.value })}><option value="">All quarters</option>
          {data.quarters.map((q) => <option key={q.id} value={q.id}>{q.name} ({q.status})</option>)}<option value="none">Not in a quarter</option></select>
        <select aria-label="Kind" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="">Any kind</option>{kinds.map((k) => <option key={k} value={k}>{k}</option>)}</select>
        <select aria-label="Show" value={f.only} onChange={(e) => setF({ ...f, only: e.target.value })}><option value="">All items</option><option value="open">Not finished</option>
          <option value="none">Without an estimate</option><option value="revised">Re-estimated</option></select>
        <input aria-label="Search" placeholder="Key or title" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <span className="muted small">{rows.length} of {data.items.length} items{dirty.length ? ` · ${dirty.length} unsaved` : ""}</span>
      </div>
      {saved && <div className="notice" role="status">{saved}</div>}
      <div className="table-wrap"><table className="di-plan di-est">
        <thead><tr><th>Item</th><th>Quarter · sprint</th><th>Status</th><th>Size</th><th className="num">Points</th><th className="num">Hours</th>
          <th className="num" title="What the plan uses: own hours, the size's hours, or the sum of its parts">Estimate now h</th><th className="num">First estimate h</th>
          <th className="num">Re-estimates</th><th className="num">Effort h</th><th>History</th>{canEdit && <th />}</tr></thead>
        <tbody>{rows.map((r) => {
          const d = draft(r);
          const ch = changed(r);
          return (
            <Fragment key={r.id}>
              <tr className={ch ? "di-est--changed" : ""}>
                <td><code>{r.key}</code> <span className="muted small">{r.kind}</span> {r.title}</td>
                <td className="small">{r.quarter ?? "–"}{r.sprint && <> · {r.sprint} {r.committed && <span className="pill" title="The sprint is running or closed: a change needs a reason">{r.sprint_status}</span>}</>}</td>
                <td><span className={`di-status di-status--${r.status}`}>{STATUS_TITLE[r.status] ?? r.status}</span></td>
                <td>{canEdit ? <select aria-label={`Size of ${r.key}`} value={d.tshirt_size} onChange={(e) => edit(r, "tshirt_size", e.target.value)}>
                  <option value="">–</option>{Object.entries(data.sizes).map(([s, hh]) => <option key={s} value={s}>{s} ({hh} h)</option>)}</select> : r.tshirt_size || "–"}</td>
                <td className="num">{canEdit ? <input aria-label={`Points of ${r.key}`} className="di-est__num" type="number" min="0" step="any" value={d.story_points} onChange={(e) => edit(r, "story_points", e.target.value)} /> : r.story_points ?? "–"}</td>
                <td className="num">{canEdit ? <input aria-label={`Hours of ${r.key}`} className="di-est__num" type="number" min="0" step="any" value={d.estimate_hours}
                  placeholder={d.tshirt_size && data.sizes[d.tshirt_size] !== undefined ? String(data.sizes[d.tshirt_size]) : ""} onChange={(e) => edit(r, "estimate_hours", e.target.value)} /> : h(r.estimate_hours)}</td>
                <td className="num" title={r.basis ? BASIS[r.basis] : "no estimate"}>{h(r.estimate_h)}{r.basis === "parts" && <span className="muted small"> Σ</span>}{r.basis === "size" && <span className="muted small"> T</span>}</td>
                <td className="num">{h(r.original_h)}</td>
                <td className="num">{r.revisions || "–"}</td>
                <td className="num">{h(r.spent_h)}</td>
                <td><button type="button" className="link" aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)}>{open === r.id ? "Hide" : "Show"}</button></td>
                {canEdit && <td>{ch && <div className="di-est__act"><button type="button" className="primary" disabled={busy === r.id} onClick={() => void save(r)}>{busy === r.id ? "Saving…" : "Save"}</button>
                  <button type="button" className="link" onClick={() => undo(r)}>Undo</button></div>}</td>}
              </tr>
              {ch && <tr className="row-open"><td colSpan={cols}>
                <div className="di-fields">
                  <label className="field"><span>Why the estimate changes {r.committed ? <strong>(needed: {r.sprint} is {r.sprint_status})</strong> : <span className="muted small">(optional)</span>}</span>
                    <select value={d.reason} onChange={(e) => edit(r, "reason", e.target.value)}><option value="">{r.committed ? "Choose…" : "Refinement"}</option>
                      {data.revision_reasons.map((x) => <option key={x} value={x}>{words(x)}</option>)}</select></label>
                  <label className="field"><span>Note</span><input value={d.note} maxLength={2000} onChange={(e) => edit(r, "note", e.target.value)} placeholder="What changed" /></label>
                </div>
                {problem[r.id] && <div className="notice notice--error" role="alert">{problem[r.id]}</div>}
              </td></tr>}
              {!ch && problem[r.id] && <tr><td colSpan={cols}><div className="notice notice--error" role="alert">{problem[r.id]}</div></td></tr>}
              {open === r.id && <tr className="row-open"><td colSpan={cols}><ItemHistory ws={ws} id={r.id} /></td></tr>}
            </Fragment>
          );
        })}</tbody>
      </table></div>
    </div>
  );
}

function ItemHistory({ ws, id }: { ws: string; id: string }) {
  const { data, error } = useLoad(() => di.item(ws, id), [ws, id]);
  if (!data) return <p className="muted small">{error ?? "Loading…"}</p>;
  const es: Estimate[] = data.estimates;
  return (
    <div>
      {!es.length ? <p className="muted small">No estimate yet.</p> : <table className="di-plan">
        <thead><tr><th>When</th><th>Kind</th><th>Size</th><th className="num">Points</th><th className="num">Hours</th><th>Reason</th><th>Sprint then</th><th>By</th><th>Note</th></tr></thead>
        <tbody>{es.map((e) => <tr key={e.id}><td className="small">{e.at.slice(0, 16).replace("T", " ")}</td><td>{e.kind === "original" ? "first estimate" : "re-estimate"}</td>
          <td>{e.tshirt_size ?? "–"}</td><td className="num">{e.story_points ?? "–"}</td><td className="num">{e.estimate_hours ?? (e.size_hours !== null ? <span className="muted">{e.size_hours} (size)</span> : "–")}</td>
          <td>{e.kind === "original" ? "–" : words(e.reason)}</td><td>{e.period_status || "not committed"}</td><td>{e.by}</td><td className="small">{e.note}</td></tr>)}</tbody>
      </table>}
      {data.variance_reasons.length > 0 && <p className="small"><strong>Why effort differed:</strong> {data.variance_reasons.map((v) => `${words(v.category)}${v.hours !== null ? ` (${v.hours} h)` : ""}${v.note ? `: ${v.note}` : ""}`).join(" · ")}</p>}
    </div>
  );
}

/** Estimates quarter by quarter: first estimate, estimate now, and every re-estimate with its reason. */
export function EstimateHistory({ ws }: { ws: string }) {
  const { data, error } = useLoad(() => di.estimationHistory(ws), [ws]);
  if (!data) return <p className="muted">{error ?? "Loading…"}</p>;
  const qs = data.quarters;
  const top = Math.max(1, ...qs.map((q) => Math.max(q.original_h, q.current_h)));
  return (
    <div>
      <div className="table-wrap"><table className="di-plan">
        <thead><tr><th>Quarter</th><th>Status</th><th className="num">Items estimated</th><th className="num">First estimate h</th><th className="num">Estimate now h</th>
          <th className="num">Change</th><th className="num">Re-estimates</th><th className="num">While committed</th><th className="num">Up · down</th><th>Reasons</th></tr></thead>
        <tbody>{qs.map((q) => <tr key={q.quarter_id}>
          <td><strong>{q.quarter}</strong></td><td>{q.status || "–"}</td><td className="num">{q.estimated}</td><td className="num">{h(q.original_h)}</td><td className="num">{h(q.current_h)}</td>
          <td className="num"><span className={q.change !== null && Math.abs(q.change) > 0.1 ? "warn-text" : ""}>{signed(q.change)}</span> <span className="muted small">({q.change_h >= 0 ? "+" : ""}{h(q.change_h)} h)</span></td>
          <td className="num">{q.revisions}</td><td className="num">{q.committed_revisions}</td><td className="num">{q.increased} · {q.decreased}</td>
          <td className="small">{q.reasons.map((r) => `${words(r.reason)} ${r.count}`).join(", ") || "–"}</td>
        </tr>)}</tbody>
      </table></div>
      <div className="di-qbars" aria-label="First estimate against estimate now, by quarter">
        {qs.map((q) => <div key={q.quarter_id} className="di-qbars__row">
          <span className="di-qbars__label">{q.quarter}</span>
          <span className="di-qbars__track">
            <span className="di-qbars__bar di-qbars__bar--first" style={{ width: `${(q.original_h / top) * 100}%` }} title={`first estimate ${h(q.original_h)} h`} />
            <span className="di-qbars__bar di-qbars__bar--now" style={{ width: `${(q.current_h / top) * 100}%` }} title={`estimate now ${h(q.current_h)} h`} />
          </span>
          <span className="small">{h(q.original_h)} → {h(q.current_h)} h</span>
        </div>)}
        <p className="muted small"><span className="di-key di-key--first" /> first estimate <span className="di-key di-key--now" /> estimate now</p>
      </div>
      <h3 className="settings__h">Re-estimates by quarter</h3>
      {qs.filter((q) => q.changes.length).length === 0 && <p className="muted">No estimate was changed yet.</p>}
      {qs.filter((q) => q.changes.length).map((q) => <details key={q.quarter_id} className="di-hist" open={q.status !== "closed"}>
        <summary><strong>{q.quarter}</strong> <span className="muted small">{q.changes.length} re-estimate(s), {q.committed_revisions} while committed</span></summary>
        <div className="table-wrap"><table className="di-plan">
          <thead><tr><th>When</th><th>Item</th><th>From</th><th>To</th><th className="num">Change h</th><th>Reason</th><th>Sprint then</th><th>By</th><th>Note</th></tr></thead>
          <tbody>{q.changes.map((c, i) => <tr key={i}><td className="small">{c.at.slice(0, 10)}</td><td><code>{c.key}</code> {c.title}</td>
            <td className="small">{[c.from.size, c.from.points !== null && `${c.from.points} pt`, c.from.hours !== null && `${c.from.hours} h`].filter(Boolean).join(" · ") || "–"}</td>
            <td className="small">{[c.to.size, c.to.points !== null && `${c.to.points} pt`, c.to.hours !== null && `${c.to.hours} h`].filter(Boolean).join(" · ") || "–"}</td>
            <td className="num">{c.change_h === null ? "–" : `${c.change_h > 0 ? "+" : ""}${c.change_h}`}</td><td>{words(c.reason)}</td><td>{c.sprint_status}</td><td>{c.by}</td><td className="small">{c.note}</td></tr>)}</tbody>
        </table></div>
      </details>)}
      <p className="muted small">{Object.entries(data.formulas).map(([k, v]) => `${words(k)}: ${v}`).join(" · ")}</p>
    </div>
  );
}

function Summary({ s, tol }: { s: DevSummary; tol: number }) {
  return (
    <div className="di-grid">
      <div className="card"><div className="muted small">Finished items with an estimate</div><div className="di-big">{s.finished}</div>{s.open_over > 0 && <div className="muted small">and {s.open_over} open item(s) already over</div>}</div>
      <div className="card"><div className="muted small">Within ±{pct(tol)}</div><div className="di-big">{s.within_share === null ? "–" : pct(s.within_share)}</div><div className="muted small">{s.within} of {s.finished}; {s.over} over, {s.under} under</div></div>
      <div className="card"><div className="muted small">Effort against estimate</div><div className="di-big">{signed(s.deviation)}</div><div className="muted small">{h(s.spent_h)} h spent on {h(s.estimate_h)} h estimated</div></div>
      <div className="card"><div className="muted small">Outside tolerance, not explained</div><div className={`di-big ${s.unexplained ? "warn-text" : ""}`}>{s.unexplained}</div><div className="muted small">{s.reasons.map((r) => `${words(r.reason)} ${r.count}`).join(", ") || "no variance reasons yet"}</div></div>
    </div>
  );
}

/** Effort against estimate by quarter, by size and by item, with the reasons people gave. */
export function DeviationReport({ ws, canEdit }: { ws: string; canEdit: boolean }) {
  const { data, error, reload } = useLoad(() => di.deviation(ws), [ws]);
  const reasons = useLoad(() => di.estimationSheet(ws), [ws]);
  // opened from the home page: show the items over their estimate, once
  const [f, setF] = useState(() => {
    return { quarter: "", show: sessionStorage.getItem("di.plan.open") === "deviation" ? "over" : "" };
  });
  useEffect(() => { const t = setTimeout(() => sessionStorage.removeItem("di.plan.open"), 1500); return () => clearTimeout(t); }, []);
  const [explain, setExplain] = useState<{ id: string; category: string; hours: string; note: string } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  if (!data) return <p className="muted">{error ?? "Loading…"}</p>;
  const rows = data.items.filter((r) => (!f.quarter || r.quarter_id === f.quarter) && (!f.show || (f.show === "outside" ? !r.within : f.show === "unexplained" ? !r.within && !r.explained : r.direction === f.show)));
  const tol = data.tolerance;
  const cls = (v: number | null) => (v !== null && Math.abs(v) > tol ? "warn-text" : "");
  async function addReason() {
    if (!explain) return;
    setProblem(null);
    try {
      await di.addVariance(ws, explain.id, { category: explain.category, hours: explain.hours ? Number(explain.hours) : null, note: explain.note });
      setExplain(null);
      await reload();
    } catch (e) { setProblem((e as Error).message); }
  }
  return (
    <div>
      <Summary s={data.overall} tol={tol} />
      <p><button type="button" onClick={() => void download(di.deviationCsvUrl(ws), "estimate-deviation.csv", currentUser()).catch((e: Error) => setProblem(e.message))}>Download the deviation report (CSV)</button></p>
      <h3 className="settings__h">By quarter</h3>
      <div className="table-wrap"><table className="di-plan">
        <thead><tr><th>Quarter</th><th>Status</th><th className="num">Finished</th><th className="num">Estimate h</th><th className="num">Effort h</th><th className="num">Deviation h</th>
          <th className="num">Deviation</th><th className="num">Within tolerance</th><th className="num">Over · under</th><th className="num">Not explained</th><th>Reasons given</th></tr></thead>
        <tbody>{data.quarters.map((q) => <tr key={q.quarter_id}>
          <td><button type="button" className="link" onClick={() => setF({ ...f, quarter: q.quarter_id })}><strong>{q.quarter}</strong></button></td><td>{q.status || "–"}</td>
          <td className="num">{q.finished}</td><td className="num">{h(q.estimate_h)}</td><td className="num">{h(q.spent_h)}</td><td className="num">{q.finished ? `${q.deviation_h > 0 ? "+" : ""}${h(q.deviation_h)}` : "–"}</td>
          <td className="num"><span className={cls(q.deviation)}>{signed(q.deviation)}</span></td><td className="num">{q.within_share === null ? "–" : pct(q.within_share)}</td>
          <td className="num">{q.over} · {q.under}</td><td className="num">{q.unexplained || "–"}</td><td className="small">{q.reasons.map((r) => `${words(r.reason)} ${r.count}`).join(", ") || "–"}</td>
        </tr>)}</tbody>
      </table></div>
      <h3 className="settings__h">By T-shirt size</h3>
      <div className="table-wrap"><table className="di-plan">
        <thead><tr><th>Size</th><th className="num">Table h</th><th className="num">Finished</th><th className="num">Estimate h</th><th className="num">Effort h</th><th className="num">Deviation</th><th className="num">Within tolerance</th></tr></thead>
        <tbody>{data.sizes.map((s) => <tr key={s.size || "none"}><td><strong>{s.size || "No size"}</strong></td><td className="num">{s.table_h ?? "–"}</td><td className="num">{s.finished}</td>
          <td className="num">{h(s.estimate_h)}</td><td className="num">{h(s.spent_h)}</td><td className="num"><span className={cls(s.deviation)}>{signed(s.deviation)}</span></td>
          <td className="num">{s.within_share === null ? "–" : pct(s.within_share)}</td></tr>)}</tbody>
      </table></div>
      <h3 className="settings__h">By item</h3>
      <div className="di-filters" aria-label="Filters">
        <select aria-label="Quarter" value={f.quarter} onChange={(e) => setF({ ...f, quarter: e.target.value })}><option value="">All quarters</option>{data.quarters.map((q) => <option key={q.quarter_id} value={q.quarter_id}>{q.quarter}</option>)}</select>
        <select aria-label="Show" value={f.show} onChange={(e) => setF({ ...f, show: e.target.value })}><option value="">All counted items</option><option value="outside">Outside the tolerance</option>
          <option value="unexplained">Outside, not explained</option><option value="over">Over the estimate</option><option value="under">Under the estimate</option></select>
        <span className="muted small">{rows.length} item(s)</span>
      </div>
      {problem && <div className="notice notice--error" role="alert">{problem}</div>}
      <div className="table-wrap"><table className="di-plan">
        <thead><tr><th>Item</th><th>Quarter · sprint</th><th>Size</th><th className="num">First estimate h</th><th className="num">Estimate h</th><th className="num">Effort h</th>
          <th className="num">Deviation h</th><th className="num">Deviation</th><th className="num">Re-estimates</th><th>Why effort differed</th></tr></thead>
        <tbody>{rows.map((r) => <Fragment key={r.id}>
          <tr><td><code>{r.key}</code> {r.title}{!r.finished && <span className="pill pill--warn">open, already over</span>}</td><td className="small">{r.quarter}{r.sprint ? ` · ${r.sprint}` : ""}</td><td>{r.size ?? "–"}</td>
            <td className="num">{h(r.original_h)}</td><td className="num">{h(r.estimate_h)}</td><td className="num">{h(r.spent_h)}</td><td className="num">{r.deviation_h > 0 ? "+" : ""}{h(r.deviation_h)}</td>
            <td className="num"><span className={r.within ? "" : "warn-text"}>{signed(r.deviation)}</span></td><td className="num">{r.revisions || "–"}</td>
            <td className="small">{r.variance_reasons.map((v) => `${words(v.category)}${v.hours !== null ? ` (${v.hours} h)` : ""}`).join(", ")}
              {!r.within && !r.explained && <span className="warn-text">not explained </span>}
              {canEdit && !r.within && <> <button type="button" className="link" onClick={() => setExplain({ id: r.id, category: "", hours: "", note: "" })}>Add a reason</button></>}</td></tr>
          {explain?.id === r.id && <tr className="row-open"><td colSpan={10}><div className="di-fields">
            <label className="field"><span>Reason</span><select value={explain.category} onChange={(e) => setExplain({ ...explain, category: e.target.value })}><option value="">Choose…</option>
              {(reasons.data?.variance_reasons ?? []).map((x) => <option key={x} value={x}>{words(x)}</option>)}</select></label>
            <label className="field"><span>Hours it explains</span><input type="number" min="0" step="any" value={explain.hours} onChange={(e) => setExplain({ ...explain, hours: e.target.value })} /></label>
            <label className="field"><span>Note</span><input value={explain.note} maxLength={4000} onChange={(e) => setExplain({ ...explain, note: e.target.value })} /></label>
          </div><p><button type="button" className="primary" disabled={!explain.category} onClick={() => void addReason()}>Save the reason</button> <button type="button" className="link" onClick={() => setExplain(null)}>Cancel</button></p></td></tr>}
        </Fragment>)}</tbody>
      </table></div>
      <p className="muted small">{Object.entries(data.formulas).map(([k, v]) => `${words(k)}: ${v}`).join(" · ")}</p>
    </div>
  );
}
