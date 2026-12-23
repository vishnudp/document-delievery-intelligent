import { useState } from "react";
import { useLoad } from "../components/useLoad";
import { Notes } from "./DeliveryPage";
import { day, di, pct, type AgentRun } from "./client";
import { fmt, ticks, Tooltip, type Tip } from "./Dashboard";

const COLOUR: Record<string, string> = { green: "pill--ok", amber: "pill--warn", red: "pill--bad", grey: "" };

/** The delivery forecast of a quarter, a release or the whole project: when the open work is likely done, from the velocity of closed sprints. */
export function Forecast({ ws, can, on, onDecisions }: { ws: string; can: Set<string>; on: boolean; onDecisions: () => void }) {
  const periods = useLoad(() => di.periods(ws), [ws]);
  const [pid, setPid] = useState("");
  const [run, setRun] = useState<AgentRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  if (!on) return (
    <section className="panel di-wide">
      <h2>Delivery forecast</h2>
      <p className="muted">Off. Switch on the module <strong>Delivery forecasting</strong> in Settings (module.forecasting.enabled) to see when the open work is likely done.</p>
    </section>
  );
  const targets = (periods.data?.periods ?? []).filter((p) => (p.kind === "quarter" || p.kind === "release") && p.status !== "closed");
  async function go() {
    setBusy(true); setProblem(null);
    try { setRun(await di.runAgent(ws, "delivery_forecast", { period_id: pid || null, propose: true })); } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }
  const out = run?.output;
  const m = Object.fromEntries((out?.metrics ?? []).map((x) => [x.key, x]));
  const h = m["forecast.health"]?.inputs as Record<string, string | null> | undefined;
  return (
    <section className="panel di-wide">
      <div className="di-row"><h2>Delivery forecast</h2>
        {can.has("delivery_work") && <div className="di-inline">
          <select aria-label="Forecast for" value={pid} onChange={(e) => setPid(e.target.value)}><option value="">The whole project</option>
            {targets.map((p) => <option key={p.id} value={p.id}>{p.kind}: {p.name}{p.ends_on ? ` (ends ${day(p.ends_on)})` : ""}</option>)}</select>
          <button type="button" disabled={busy} onClick={() => void go()}>{busy ? "Forecasting…" : "Forecast"}</button></div>}</div>
      {problem && <div className="notice notice--error" role="alert">{problem}</div>}
      {!out ? <p className="muted">Velocity comes from the work finished in closed sprints; the forecast says Grey when there is not enough of it. No model is used.</p> : <>
        <p className="di-big di-big--health"><span className={`pill ${COLOUR[h?.health ?? "grey"]}`}>{(h?.health ?? "grey").toUpperCase()}</span>{" "}
          {h?.likely ? <>likely done {day(h.likely)} <span className="muted small">(between {day(h.early)} and {day(h.late)})</span></> : <span className="muted">no date yet</span>}
          {h?.deadline && <span className="muted small"> · end date {day(h.deadline)}</span>}</p>
        <p>{out.summary}</p>
        {m["forecast.monte_carlo"] && <Range mc={m["forecast.monte_carlo"].inputs as MC} deadline={h?.deadline ?? null} />}
        <div className="table-wrap"><table className="small"><tbody>{out.metrics.filter((x) => !["forecast.health", "forecast.monte_carlo"].includes(x.key)).map((x) =>
          <tr key={x.key}><td>{x.title}</td><td className="nowrap">{x.unit === "share" ? pct(x.value) : <>{x.value ?? "–"} {x.value !== null ? x.unit : ""}</>}</td><td className="muted">{x.formula}{Object.keys(x.inputs).length ? ` · ${Object.entries(x.inputs).map(([k, v]) => `${k}: ${v}`).join(", ")}` : ""}</td></tr>)}</tbody></table></div>
        <ul className="di-findings">{out.findings.map((f, i) => <li key={i} className={`di-finding di-finding--${f.severity}`}>{f.statement}</li>)}</ul>
        <p className="muted small">Confidence {out.confidence}: {out.confidence_reason}</p>
        {out.decisions.length > 0 && <p className="small">Advice was put in the register. <button type="button" className="link" onClick={onDecisions}>Open Decisions</button></p>}
        <Notes title="Assumptions" items={out.assumptions} />
        <Notes title="Limitations" items={out.limitations} />
      </>}
      {can.has("delivery_work") && <WhatIf ws={ws} pid={pid} />}
    </section>
  );
}

type MC = { runs: number; p50: string; p85: string; p95: string; on_time: number | null; weeks: [string, number][] };

/** The finish dates of the simulated futures, by week: columns of one series, the 50%, 85% and 95% dates as marked lines. */
function Range({ mc, deadline }: { mc: MC; deadline: string | null }) {
  const [tip, setTip] = useState<Tip>(null);
  const [asTable, setAsTable] = useState(false);
  const W = 640, H = 190, L = 44, B = 28, T = 22, R = 8;
  const weeks: [string, number][] = [];          // every week from the first to the last, empty ones too, so the columns keep the time scale
  if (mc.weeks.length) {
    const have = new Map(mc.weeks);
    for (let t = Date.parse(mc.weeks[0][0]), end = Date.parse(mc.weeks[mc.weeks.length - 1][0]); t <= end; t += 7 * 86_400_000) {
      const k = new Date(t).toISOString().slice(0, 10); weeks.push([k, have.get(k) ?? 0]);
    }
  }
  const max = Math.max(1, ...weeks.map(([, n]) => n));
  const tk = ticks(max), top = tk[tk.length - 1];
  const band = (W - L - R) / Math.max(weeks.length, 1);
  const bw = Math.max(2, Math.min(28, band - 2));
  const y = (v: number) => T + (H - T - B) * (1 - v / top);
  const t0 = weeks.length ? Date.parse(weeks[0][0]) : 0, span = weeks.length * 7 * 86_400_000;
  const xd = (d: string) => L + ((Date.parse(d) - t0) / span) * (W - L - R);
  let cum = 0;
  const rows = weeks.map(([w, n]) => { cum += n; return { w, n, cum: cum / mc.runs }; });
  const every = Math.max(1, Math.ceil(weeks.length / 8));
  const marks: [string, string][] = [["50%", mc.p50], ["85%", mc.p85], ["95%", mc.p95]];
  return (
    <div className="di-mc di-viz">
      <div className="di-row"><h3>Range of {mc.runs.toLocaleString()} simulated futures</h3>
        <button type="button" className="link small di-viz__toggle" aria-pressed={asTable} onClick={() => setAsTable(!asTable)}>{asTable ? "Chart" : "Table"}</button></div>
      <div className="di-mc__figs small">
        <span>Half of them done by <strong>{day(mc.p50)}</strong></span><span>85% by <strong>{day(mc.p85)}</strong></span><span>95% by <strong>{day(mc.p95)}</strong></span>
        {mc.on_time !== null && deadline && <span>Chance to be done by {day(deadline)}: <strong>{pct(mc.on_time)}</strong></span>}</div>
      {asTable ? <div className="table-wrap"><table className="small"><thead><tr><th>Week of</th><th>Futures done that week</th><th>Done by then</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.w}><td>{day(r.w)}</td><td>{r.n}</td><td>{pct(r.cum)}</td></tr>)}</tbody></table></div> :
      <div className="di-viz__plot" onMouseLeave={() => setTip(null)}>
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Finish dates of ${mc.runs} simulated futures, per week`}>
          {tk.map((t) => <g key={t}><line className="di-viz__grid" x1={L} x2={W - R} y1={y(t)} y2={y(t)} /><text className="di-viz__tick" x={L - 6} y={y(t) + 4} textAnchor="end">{fmt(t)}</text></g>)}
          <line className="di-viz__base" x1={L} x2={W - R} y1={y(0)} y2={y(0)} />
          {rows.map((r, i) => {
            const x0 = L + i * band + (band - bw) / 2, hgt = Math.max(0, y(0) - y(r.n)), rad = Math.min(4, hgt / 2, bw / 2);
            const show = (e: React.MouseEvent | React.FocusEvent) => { const box = (e.currentTarget as SVGGElement).ownerSVGElement!.getBoundingClientRect();
              setTip({ x: ((x0 + bw / 2) / W) * box.width, y: 4, title: `Week of ${day(r.w)}`, rows: [["futures done that week", String(r.n), "var(--viz-s1)"], ["done by the end of it", pct(r.cum)]] }); };
            return <g key={r.w} className="di-viz__hit" tabIndex={0} onMouseMove={show} onFocus={show} onBlur={() => setTip(null)}>
              <rect x={L + i * band} y={T} width={band} height={H - T - B} fill="transparent" />
              <path className="di-viz__s1" d={`M${x0},${y(0)} v${-(hgt - rad)} q0,${-rad} ${rad},${-rad} h${bw - 2 * rad} q${rad},0 ${rad},${rad} v${hgt - rad} z`} />
              {(i % every === 0) && <text className="di-viz__tick" x={x0 + bw / 2} y={H - 10} textAnchor="middle">{r.w.slice(5)}</text>}</g>;
          })}
          {marks.map(([k, d], i) => <g key={k}><line className="di-viz__mark" x1={xd(d)} x2={xd(d)} y1={T - 2} y2={y(0)} />
            <text className="di-viz__marktext" x={xd(d)} y={i === 1 ? 9 : 19} dx={i === 0 ? -3 : i === 2 ? 3 : 0} textAnchor={i === 2 ? "start" : i === 0 ? "end" : "middle"}>{k}</text></g>)}
        </svg>
        <Tooltip tip={tip} />
      </div>}
      <p className="muted small">Each future draws, sprint after sprint, the velocity of one of the closed sprints at random. The same data always gives the same range.</p>
    </div>
  );
}

type Scenario = { name: string; add_hours: number; capacity_pct: number; run: AgentRun; key: string };
type Change = { person: string; change_pct: number };

function figures(run: AgentRun) {
  const m = Object.fromEntries(run.output!.metrics.map((x) => [x.key, x]));
  const h = (m["forecast.health"]?.inputs ?? {}) as Record<string, string | null>;
  return { remaining: m["forecast.remaining_h"]?.value as number | null, velocity: m["forecast.velocity_h"]?.value as number | null,
           sprints: m["forecast.sprints_left"]?.value as number | null, late: m["forecast.days_late"]?.value as number | null,
           health: h.health ?? "grey", likely: h.likely, early: h.early, lateDate: h.late,
           p85: (m["forecast.monte_carlo"]?.inputs as MC | undefined)?.p85 ?? null, onTime: m["forecast.on_time_probability"]?.value as number | null ?? null };
}
const days = (a?: string | null, b?: string | null) => (a && b ? Math.round((Date.parse(b) - Date.parse(a)) / 86_400_000) : null);

/** What-if: the same forecast with work added or taken out, items taken out, people leaving, joining or giving more or less time, and more or
 * less capacity, side by side with the plan as it is. Nothing changes. */
function WhatIf({ ws, pid }: { ws: string; pid: string }) {
  const people = useLoad(() => di.people(ws), [ws]);
  const [hours, setHours] = useState(0);
  const [capacity, setCapacity] = useState(0);
  const [name, setName] = useState("");
  const [without, setWithout] = useState("");
  const [changes, setChanges] = useState<Change[]>([]);
  const [who, setWho] = useState("");
  const [newWho, setNewWho] = useState("");
  const [by, setBy] = useState(-100);
  const [list, setList] = useState<Scenario[]>([]);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const keys = without.split(/[\s,;]+/).map((k) => k.trim()).filter(Boolean);
  async function go() {
    setBusy(true); setProblem(null);
    try {
      const params = { period_id: pid || null, propose: false };
      const base = list.find((s) => s.key === "base") ?? { name: "As planned", add_hours: 0, capacity_pct: 0, key: "base", run: await di.runAgent(ws, "delivery_forecast", params) };
      const run = await di.runAgent(ws, "delivery_forecast", { ...params, add_hours: hours, velocity_factor: Math.max(0.05, 1 + capacity / 100), without: keys, people: changes });
      const parts = [hours ? `${hours > 0 ? "+" : ""}${hours} h` : "", capacity ? `capacity ${capacity > 0 ? "+" : ""}${capacity}%` : "", keys.length ? `without ${keys.join(", ")}` : "",
        ...changes.map((c) => `${c.person} ${c.change_pct > 0 ? "+" : ""}${c.change_pct}%`)].filter(Boolean);
      const label = name.trim() || parts.join(", ") || "Same as planned";
      setList([base, ...[...list.filter((s) => s !== base), { name: label, add_hours: hours, capacity_pct: capacity, key: `${Date.now()}`, run }].slice(-5)]);
      setName("");
    } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }
  const addChange = () => { const p = (who === "__new" ? newWho : who).trim(); if (!p) return; setChanges([...changes.filter((c) => c.person !== p), { person: p, change_pct: by }]); setWho(""); setNewWho(""); };
  const base = list[0] ? figures(list[0].run) : null;
  const team = people.data?.people.filter((p) => p.active) ?? [];
  return (
    <div className="di-whatif">
      <h3>What if…</h3>
      <p className="muted small">Try a change before deciding: work added (or taken out, with a minus), items taken out, people who leave, join or give more or less time, and more or less capacity. The forecast is worked out again for {pid ? "the chosen period" : "the whole project"}; nothing in the project changes and nothing goes to the register.</p>
      <form className="di-inline" onSubmit={(e) => { e.preventDefault(); void go(); }}>
        <label className="field"><span>Work added (h)</span><input type="number" step={8} value={hours} onChange={(e) => setHours(Number(e.target.value))} /></label>
        <label className="field"><span>Capacity change (%)</span><input type="number" step={5} min={-90} max={300} value={capacity} onChange={(e) => setCapacity(Number(e.target.value))} /></label>
        <label className="field"><span>Items taken out</span><input value={without} placeholder="work item keys, separated by commas" onChange={(e) => setWithout(e.target.value)} /></label>
        <label className="field"><span>Name (optional)</span><input value={name} maxLength={60} placeholder="e.g. one more developer" onChange={(e) => setName(e.target.value)} /></label>
        <button type="submit" disabled={busy}>{busy ? "Working out…" : "Compare"}</button>
        {list.length > 0 && <button type="button" className="link" onClick={() => setList([])}>Clear</button>}
      </form>
      <div className="di-inline small">
        <span>People:</span>
        <select aria-label="Person" value={who} onChange={(e) => setWho(e.target.value)}><option value="">Choose…</option>{team.map((p) => <option key={p.id} value={p.person}>{p.display_name || p.person}</option>)}<option value="__new">Someone new…</option></select>
        {who === "__new" && <input aria-label="New person" placeholder="name" value={newWho} onChange={(e) => setNewWho(e.target.value)} />}
        <select aria-label="Change" value={by} onChange={(e) => setBy(Number(e.target.value))}>
          {(who === "__new" ? [100, 50] : [-100, -50, -20, 20, 50]).map((v) => <option key={v} value={v}>{v === -100 ? "leaves (−100%)" : v === 100 && who === "__new" ? "joins full time" : v === 50 && who === "__new" ? "joins half time" : `${v > 0 ? "+" : ""}${v}% time`}</option>)}</select>
        <button type="button" onClick={addChange} disabled={!who || (who === "__new" && !newWho.trim())}>Add</button>
        <span className="di-chips">{changes.map((c) => <span key={c.person} className="di-chip">{c.person} {c.change_pct > 0 ? "+" : ""}{c.change_pct}%<button type="button" aria-label={`Remove ${c.person}`} onClick={() => setChanges(changes.filter((x) => x !== c))}>×</button></span>)}</span>
      </div>
      <p className="muted small">A person's share of the velocity is their hours per day × time on the project against the whole team's. Someone new counts as 8 hours a day.</p>
      {problem && <div className="notice notice--error" role="alert">{problem}</div>}
      {list.length > 0 && base && <div className="table-wrap"><table className="small">
        <thead><tr><th>Scenario</th><th>Remaining</th><th>Velocity</th><th>Sprints left</th><th>Likely done</th><th>85% sure</th><th>Chance by end date</th><th>vs as planned</th><th>Health</th></tr></thead>
        <tbody>{list.map((s, i) => { const f = figures(s.run); const shift = i === 0 ? null : days(base.likely, f.likely);
          return <tr key={s.key}><td>{s.name}</td><td>{f.remaining ?? "–"} h</td><td>{f.velocity ?? "–"} h</td><td>{f.sprints ?? "–"}</td><td>{f.likely ? day(f.likely) : "–"}</td>
            <td>{f.p85 ? day(f.p85) : "–"}</td><td>{f.onTime === null ? "–" : pct(f.onTime)}</td>
            <td>{shift === null ? "" : shift === 0 ? "same day" : shift > 0 ? `${shift} day(s) later` : `${-shift} day(s) earlier`}</td>
            <td><span className={`pill ${COLOUR[f.health]}`}>{f.health}</span>{f.late !== null && f.late > 0 ? <span className="muted"> {f.late} d late</span> : null}</td></tr>; })}</tbody>
      </table></div>}
      {list.length > 1 && <ul className="muted small">{list.slice(1).flatMap((s) => (s.run.output?.findings ?? []).filter((f) => f.severity !== "info").map((f, i) => <li key={`${s.key}${i}`}>{s.name}: {f.statement}</li>))}</ul>}
    </div>
  );
}
