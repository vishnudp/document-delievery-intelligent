import { useEffect, useState } from "react";
import { useLoad } from "../components/useLoad";
import { day, di, type BurnDay, type Burndown as Data } from "./client";
import { Card, fmt, ticks, Tooltip, type Tip } from "./Dashboard";

type Line = { key: keyof BurnDay; label: string; cls: string; dash?: boolean };
const DOWN: Line[] = [{ key: "remaining", label: "Remaining", cls: "di-viz__l1" }, { key: "ideal", label: "Ideal", cls: "di-viz__lref", dash: true }];
const UP: Line[] = [{ key: "scope", label: "Scope", cls: "di-viz__l2" }, { key: "done", label: "Done", cls: "di-viz__l1" }];

/** Lines over the working days of a sprint, one y-axis in hours, a crosshair and a tooltip per day. Days still to come are left empty. */
function Lines({ days, lines, label }: { days: BurnDay[]; lines: Line[]; label: string }) {
  const [tip, setTip] = useState<Tip>(null);
  const [at, setAt] = useState<number | null>(null);
  const W = 640, H = 230, L = 44, B = 28, T = 10, R = 12;
  const max = Math.max(1, ...days.flatMap((d) => lines.map((l) => Number(d[l.key] ?? 0))));
  const tk = ticks(max), top = tk[tk.length - 1];
  const step = (W - L - R) / Math.max(days.length - 1, 1);
  const x = (i: number) => L + i * step;
  const y = (v: number) => T + (H - T - B) * (1 - v / top);
  const path = (k: keyof BurnDay) => {
    let d = "", pen = false;
    days.forEach((p, i) => { const v = p[k] as number | null; if (v === null || v === undefined) { pen = false; return; } d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)} `; pen = true; });
    return d.trim();
  };
  const every = Math.max(1, Math.ceil(days.length / 8));
  const show = (i: number, box: DOMRect) => {
    setAt(i);
    const p = days[i];
    setTip({ x: (x(i) / W) * box.width, y: 4, title: day(p.date), rows: [...lines.map((l) => [l.label, p[l.key] === null ? "not yet" : `${fmt(Number(p[l.key]))} h`, l.dash ? undefined : `var(--viz-${l.cls.endsWith("2") ? "s2" : "s1"})`] as [string, string, string?]),
      ...(p.spent !== null ? [["effort recorded", `${fmt(p.spent)} h`] as [string, string]] : [])] });
  };
  return (
    <div className="di-viz__plot" onMouseLeave={() => { setTip(null); setAt(null); }}>
      <div className="di-viz__legend small">{lines.map((l) => <span key={l.label}><i className={`di-viz__ln ${l.cls}${l.dash ? " di-viz__ln--dash" : ""}`} />{l.label}</span>)}</div>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label}
        onMouseMove={(e) => { const box = e.currentTarget.getBoundingClientRect(); const px = ((e.clientX - box.left) / box.width) * W; show(Math.max(0, Math.min(days.length - 1, Math.round((px - L) / step))), box); }}>
        {tk.map((t) => <g key={t}><line className="di-viz__grid" x1={L} x2={W - R} y1={y(t)} y2={y(t)} /><text className="di-viz__tick" x={L - 6} y={y(t) + 4} textAnchor="end">{fmt(t)}</text></g>)}
        <line className="di-viz__base" x1={L} x2={W - R} y1={y(0)} y2={y(0)} />
        {days.map((p, i) => i % every === 0 || i === days.length - 1 ? <text key={p.date} className="di-viz__tick" x={x(i)} y={H - 10} textAnchor="middle">{p.date.slice(5)}</text> : null)}
        {at !== null && <line className="di-viz__cross" x1={x(at)} x2={x(at)} y1={T} y2={y(0)} />}
        {lines.map((l) => <path key={l.label} className={`di-viz__line ${l.cls}${l.dash ? " di-viz__line--dash" : ""}`} d={path(l.key)} />)}
        {at !== null && lines.filter((l) => days[at][l.key] !== null && !l.dash).map((l) => <circle key={l.label} className={`di-viz__dot ${l.cls}`} cx={x(at)} cy={y(Number(days[at][l.key]))} r={4} />)}
      </svg>
      <Tooltip tip={tip} />
    </div>
  );
}

/** Burndown and burn-up of one sprint (the active one first), from the records. */
export function Burndown({ ws }: { ws: string }) {
  const periods = useLoad(() => di.periods(ws), [ws]);
  const sprints = (periods.data?.periods ?? []).filter((p) => p.kind === "sprint" && p.starts_on && p.ends_on);
  const [pid, setPid] = useState("");
  const [up, setUp] = useState(false);
  useEffect(() => {
    if (!pid && sprints.length) setPid((sprints.find((p) => p.status === "active") ?? [...sprints].sort((a, b) => (b.starts_on ?? "").localeCompare(a.starts_on ?? ""))[0]).id);
  }, [pid, sprints]);
  const b = useLoad(() => (pid ? di.burndown(ws, pid) : Promise.resolve(null)), [ws, pid]);
  if (!sprints.length) return null;
  const data: Data | null = b.data;
  const table = data && <table className="small"><thead><tr><th>Day</th><th>Ideal</th><th>Scope</th><th>Done</th><th>Remaining</th><th>Effort</th></tr></thead>
    <tbody>{data.days.map((p) => <tr key={p.date}><td>{day(p.date)}</td><td>{p.ideal} h</td>{(["scope", "done", "remaining", "spent"] as const).map((k) => <td key={k}>{p[k] === null ? "–" : `${p[k]} h`}</td>)}</tr>)}</tbody></table>;
  return (
    <Card wide title={up ? "Sprint burn-up" : "Sprint burndown"} table={table}
      sub={data ? `${data.period}: ${data.committed_h} h committed${data.added_h ? `, ${data.added_h > 0 ? "+" : ""}${data.added_h} h added later` : ""}; ${data.done_h} h done, ${data.remaining_h} h left on ${day(data.data_as_of)}.` : undefined}>
      <div className="di-inline small">
        <select aria-label="Sprint" value={pid} onChange={(e) => setPid(e.target.value)}>{sprints.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.status})</option>)}</select>
        <span role="group" aria-label="Chart" className="seg seg--small">
          <button type="button" aria-pressed={!up} className={!up ? "is-on" : ""} onClick={() => setUp(false)}>Burndown</button>
          <button type="button" aria-pressed={up} className={up ? "is-on" : ""} onClick={() => setUp(true)}>Burn-up</button></span>
      </div>
      {b.error && <div className="notice notice--error" role="alert">{b.error}</div>}
      {data && <>
        <Lines days={data.days} lines={up ? UP : DOWN} label={`${up ? "Scope and done" : "Remaining and ideal"} estimate per working day of ${data.period}, in hours`} />
        <p className="muted small">{up ? `${data.formulas.scope}. ${data.formulas.done}.` : `${data.formulas.remaining}; ideal: ${data.formulas.ideal}.`}</p>
        {data.limitations.map((x) => <p key={x} className="muted small">{x}</p>)}
      </>}
    </Card>
  );
}
