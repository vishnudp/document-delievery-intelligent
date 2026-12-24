import { useState, type ReactNode } from "react";
import { useLoad } from "../components/useLoad";
import { di, type Dashboard as Data } from "./client";

const STATUS_TITLE: Record<string, string> = { todo: "To do", in_progress: "In progress", in_review: "In review", qa: "QA", uat: "UAT", blocked: "Blocked", done: "Done" };
const METRIC: Record<string, [string, string]> = {
  coverage: ["Coverage", "%"], bugs: ["Bugs", ""], vulnerabilities: ["Vulnerabilities", ""], code_smells: ["Code smells", ""],
  duplicated_lines_density: ["Duplicated lines", "%"], security_hotspots: ["Security hotspots", ""], quality_gate: ["Quality gate", ""],
};
export const fmt = (v: number) => (Math.abs(v) >= 10000 ? `${(v / 1000).toFixed(1)}K` : Number.isInteger(v) ? v.toLocaleString() : v.toFixed(1));

/** Clean axis ticks: 0 to a round maximum in 4 steps. */
export function ticks(max: number): number[] {
  if (max <= 0) return [0, 1];
  const raw = max / 4;
  const p = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * p).find((s) => s >= raw) ?? raw;
  return Array.from({ length: Math.ceil(max / step) + 1 }, (_, i) => i * step);
}

export type Tip = { x: number; y: number; title: string; rows: [string, string, string?][] } | null;

export function Tooltip({ tip }: { tip: Tip }) {
  if (!tip) return null;
  return (
    <div className="di-viz__tip" style={{ left: tip.x, top: tip.y }} role="status">
      <div className="di-viz__tiptitle">{tip.title}</div>
      {tip.rows.map(([label, value, color]) => <div key={label} className="di-viz__tiprow">
        {color && <span className="di-viz__key" style={{ background: color }} />}<strong>{value}</strong> <span>{label}</span></div>)}
    </div>
  );
}

export function Card({ title, sub, table, children, wide, kicker }: { title: string; sub?: string; table: ReactNode; children: ReactNode; wide?: boolean;
  /** A short label above the title, such as the stage of the life cycle the chart belongs to. */
  kicker?: string }) {
  const [asTable, setAsTable] = useState(false);
  return (
    <section className={`panel di-viz${wide ? " di-wide" : ""}`}>
      {kicker && <p className="di-viz__kicker">{kicker}</p>}
      <div className="di-row"><h2>{title}</h2><button type="button" className="link small di-viz__toggle" title={asTable ? "Show the chart" : "Show the figures as a table"} aria-pressed={asTable} onClick={() => setAsTable(!asTable)}>{asTable ? "Chart" : "Table"}</button></div>
      {sub && <p className="muted small">{sub}</p>}
      {asTable ? <div className="table-wrap">{table}</div> : children}
    </section>
  );
}

/** Committed and finished estimate per sprint: grouped columns, one y-axis, legend, tooltip per sprint. */
function SprintChart({ rows }: { rows: Data["sprints"] }) {
  const [tip, setTip] = useState<Tip>(null);
  const W = 640, H = 220, L = 44, B = 28, T = 10;
  const max = Math.max(1, ...rows.flatMap((r) => [r.committed_h, r.done_h]));
  const tk = ticks(max), top = tk[tk.length - 1];
  const band = (W - L - 8) / Math.max(rows.length, 1);
  const bw = Math.min(24, (band - 14) / 2);
  const y = (v: number) => T + (H - T - B) * (1 - v / top);
  const bar = (x: number, v: number, cls: string) => {
    const h = Math.max(0, y(0) - y(v)), r = Math.min(4, h / 2);
    return <path className={cls} d={`M${x},${y(0)} v${-(h - r)} q0,${-r} ${r},${-r} h${bw - 2 * r} q${r},0 ${r},${r} v${h - r} z`} />;
  };
  return (
    <div className="di-viz__plot" onMouseLeave={() => setTip(null)}>
      <div className="di-viz__legend small"><span><i className="di-viz__sw di-viz__s1" />Committed estimate</span><span><i className="di-viz__sw di-viz__s2" />Finished estimate</span></div>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Committed and finished estimate per sprint, in hours">
        {tk.map((t) => <g key={t}><line className="di-viz__grid" x1={L} x2={W - 4} y1={y(t)} y2={y(t)} /><text className="di-viz__tick" x={L - 6} y={y(t) + 4} textAnchor="end">{fmt(t)}</text></g>)}
        <line className="di-viz__base" x1={L} x2={W - 4} y1={y(0)} y2={y(0)} />
        {rows.map((r, i) => {
          const x0 = L + i * band + (band - 2 * bw - 2) / 2;
          const show = (e: React.MouseEvent | React.FocusEvent) => {
            const box = (e.currentTarget as SVGGElement).ownerSVGElement!.getBoundingClientRect();
            setTip({ x: ((x0 + bw) / W) * box.width, y: 4, title: `${r.name}${r.status ? ` · ${r.status}` : ""}`,
                     rows: [["committed", `${fmt(r.committed_h)} h`, "var(--viz-s1)"], ["finished", `${fmt(r.done_h)} h`, "var(--viz-s2)"], ["effort", `${fmt(r.spent_h)} h`], ["items", String(r.items)]] });
          };
          return (
            <g key={r.id} tabIndex={0} onMouseMove={show} onFocus={show} onBlur={() => setTip(null)} className="di-viz__hit">
              <rect x={L + i * band} y={T} width={band} height={H - T - B} fill="transparent" />
              {bar(x0, r.committed_h, "di-viz__s1")}{bar(x0 + bw + 2, r.done_h, "di-viz__s2")}
              <text className="di-viz__tick" x={x0 + bw + 1} y={H - 10} textAnchor="middle">{r.name.length > 12 ? `${r.name.slice(0, 11)}…` : r.name}</text>
            </g>
          );
        })}
      </svg>
      <Tooltip tip={tip} />
    </div>
  );
}

/** One series as horizontal bars, value at the tip. */
function HBars({ rows, label }: { rows: { name: string; value: number }[]; label: string }) {
  const [tip, setTip] = useState<Tip>(null);
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <div className="di-viz__plot" onMouseLeave={() => setTip(null)}>
      <div className="di-viz__hbars" role="list" aria-label={label}>
        {rows.map((r) => {
          const show = (e: React.MouseEvent | React.FocusEvent) => {
            const el = e.currentTarget as HTMLElement, box = el.parentElement!.getBoundingClientRect(), me = el.getBoundingClientRect();
            setTip({ x: me.left - box.left + 120, y: me.top - box.top - 6, title: r.name, rows: [[label, fmt(r.value)]] });
          };
          return <div key={r.name} role="listitem" tabIndex={0} className="di-viz__hrow" onMouseMove={show} onFocus={show} onBlur={() => setTip(null)}>
            <span className="di-viz__hname small">{r.name}</span>
            <span className="di-viz__htrack"><span className="di-viz__hbar" style={{ width: `${(100 * r.value) / max}%` }} /></span><span className="di-viz__hval small">{fmt(r.value)}</span>
          </div>;
        })}
      </div>
      <Tooltip tip={tip} />
    </div>
  );
}

/** Deployments per environment: succeeded and failed stacked, status colours with icon and label. */
function Deploys({ rows }: { rows: Data["deployments"] }) {
  const max = Math.max(1, ...rows.map((r) => r.succeeded + r.failed));
  return (
    <div>
      <div className="di-viz__legend small"><span><i className="di-viz__sw di-viz__good" />✓ Succeeded</span><span><i className="di-viz__sw di-viz__bad" />✕ Failed</span></div>
      <div className="di-viz__hbars">
        {rows.map((r) => <div key={r.environment} className="di-viz__hrow" tabIndex={0} title={`${r.environment}: ${r.succeeded} succeeded, ${r.failed} failed`}>
          <span className="di-viz__hname small">{r.environment}</span>
          <span className="di-viz__htrack">
            {r.succeeded > 0 && <span className="di-viz__hbar di-viz__good" style={{ width: `${(100 * r.succeeded) / max}%` }} />}
            {r.failed > 0 && <span className="di-viz__hbar di-viz__bad" style={{ width: `${(100 * r.failed) / max}%` }} />}</span>
          <span className="di-viz__hval small">{r.succeeded + r.failed}{r.failed ? ` (✕ ${r.failed})` : ""}</span>
        </div>)}
      </div>
    </div>
  );
}

/** The project dashboard on Overview. Every figure comes from the records by fixed rules; each chart can be shown as a table. */
export function Dashboard({ ws }: { ws: string }) {
  const { data, error } = useLoad(() => di.dashboard(ws), [ws]);
  if (error) return <section className="panel di-wide"><div className="notice notice--error">{error}</div></section>;
  if (!data) return null;
  const status = data.status.map((s) => ({ name: STATUS_TITLE[s.status] ?? s.status, value: s.count }));
  return (
    <>
      <section className="panel di-wide">
        <div className="di-tiles">
          {data.tiles.map((t) => <div key={t.key} className="di-tile"><div className="di-tile__label small">{t.label}</div>
            <div className="di-tile__value">{t.value === null ? "–" : `${fmt(t.value)}${t.unit}`}</div>{t.note && <div className="muted small">{t.note}</div>}</div>)}
        </div>
      </section>
      <Card wide title="Sprints: committed and finished" sub="Hours of estimate in each of the last sprints. Finished: estimate of the items done in the sprint."
        table={<table className="small"><thead><tr><th>Sprint</th><th>Status</th><th>Committed (h)</th><th>Finished (h)</th><th>Effort (h)</th><th>Items</th></tr></thead>
          <tbody>{data.sprints.map((r) => <tr key={r.id}><td>{r.name}</td><td>{r.status}</td><td>{fmt(r.committed_h)}</td><td>{fmt(r.done_h)}</td><td>{fmt(r.spent_h)}</td><td>{r.items}</td></tr>)}</tbody></table>}>
        {data.sprints.length ? <SprintChart rows={data.sprints} /> : <p className="muted">No sprint has started yet. Add sprints with their dates on the <a href={`#ws-${ws}/delivery/plan`}>Plan</a> page; this chart fills as they run.</p>}
      </Card>
      <Card title="Work by status" table={<table className="small"><tbody>{status.map((s) => <tr key={s.name}><td>{s.name}</td><td>{s.value}</td></tr>)}</tbody></table>}>
        {status.length ? <HBars rows={status} label="items" /> : <p className="muted">No work items yet. Add them on the <a href={`#ws-${ws}/delivery/work`}>Work</a> page, or bring them from Jira or a spreadsheet under <a href={`#ws-${ws}/delivery/import`}>Import</a>.</p>}
      </Card>
      <Card title="Open work by kind" table={<table className="small"><tbody>{data.kinds.map((s) => <tr key={s.kind}><td>{s.kind}</td><td>{s.count}</td></tr>)}</tbody></table>}>
        {data.kinds.length ? <HBars rows={data.kinds.map((k) => ({ name: k.kind, value: k.count }))} label="open items" /> : <p className="muted">Nothing open.</p>}
      </Card>
      <Card title="Deployments, last 30 days" table={<table className="small"><thead><tr><th>Environment</th><th>Succeeded</th><th>Failed</th></tr></thead>
        <tbody>{data.deployments.map((r) => <tr key={r.environment}><td>{r.environment}</td><td>{r.succeeded}</td><td>{r.failed}</td></tr>)}</tbody></table>}>
        {data.deployments.length ? <Deploys rows={data.deployments} /> : <p className="muted">No deployment in the last 30 days. Deployments come from a CI/CD connector (<a href={`#ws-${ws}/delivery/import`}>Import</a> → Connectors) or are recorded under DevOps and release.</p>}
      </Card>
      <section className="panel">
        <h2>Code quality</h2>
        {data.quality.length ? <table className="small"><tbody>{data.quality.map((q) => <tr key={q.metric}><td>{METRIC[q.metric]?.[0] ?? q.metric}</td>
          <td><strong>{q.metric === "quality_gate" ? (q.value >= 1 ? "✓ passed" : "✕ failed") : `${fmt(q.value)}${METRIC[q.metric]?.[1] ?? ""}`}</strong></td>
          <td className="muted">{q.source}</td></tr>)}</tbody></table> : <p className="muted">No measures yet. Add a SonarQube connector under Import.</p>}
      </section>
    </>
  );
}
