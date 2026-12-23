import { useState } from "react";

/** A number in a cell: 12, 12.5, "40 h", "85%". Anything else is not plotted. */
export function num(v: unknown): number | null {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  if (typeof v === "string") { const m = /^\s*(-?\d+(?:[.,]\d+)?)\s*(%|h|d|days?|hours?)?\s*$/.exec(v); if (m) return Number(m[1].replace(",", ".")); }
  return null;
}
const fmt = (v: number) => (Math.abs(v) >= 10000 ? `${(v / 1000).toFixed(1)}K` : Number.isInteger(v) ? v.toLocaleString() : v.toFixed(1));

type Rows = Record<string, unknown>[];

/** What an answer's rows can be shown as:
 * - cards: one row of figures, or a list of named measures ("metric", "value") — measures of different units never share a bar scale;
 * - bars: a label and one comparable figure per row (the figure that varies most; never an all-zero one);
 * - otherwise only the table. */
export type Shape = { kind: "cards"; cols: string[] } | { kind: "kv"; label: string; value: string } | { kind: "bars"; label: string; value: string };
const MEASURE_LIST = /^(metric|measure|kpi|indicator|key|name)$/i;
export function shapeOf(rows: Rows | undefined, cols: string[]): Shape | null {
  if (!rows?.length) return null;
  const numeric = cols.filter((c) => rows.every((r) => r[c] === null || r[c] === undefined || r[c] === "" || r[c] === "–" || num(r[c]) !== null) && rows.some((r) => num(r[c]) !== null));
  if (rows.length === 1 && numeric.length >= 2) return { kind: "cards", cols: numeric.slice(0, 6) };
  const label = cols.find((c) => !numeric.includes(c));
  if (!label || !numeric.length || rows.length < 2) return null;
  if (MEASURE_LIST.test(label) && rows.length <= 12) return { kind: "kv", label, value: numeric[0] };
  if (rows.length > 15) return null;
  const spread = (c: string) => { const v = rows.map((r) => num(r[c]) ?? 0); return Math.max(...v) - Math.min(...v) + (Math.max(...v.map(Math.abs)) > 0 ? 1e-6 : 0); };
  const value = [...numeric].sort((a, b) => spread(b) - spread(a))[0];
  if (spread(value) <= 0) return null;                 // nothing to compare: the table says it better
  return { kind: "bars", label, value };
}

/** Shares (0 to 1) shown as percentages: a list of measures whose numbers all lie between 0 and 1, and not all whole (0.969 → 97%). */
function shares(rows: Rows, col: string): boolean {
  const v = rows.map((r) => r[col]);
  return v.every((x) => typeof x === "number" && x >= 0 && x <= 1) && v.some((x) => !Number.isInteger(x));
}
const pct = (v: unknown) => (typeof v === "number" ? `${Math.round(v * 100)}%` : String(v ?? "–"));
const nice = (c: string) => c.replace(/_/g, " ");

function Card({ label, value }: { label: string; value: string }) {
  return <div className="as-metric"><div className="as-metric__label">{label}</div><div className="as-metric__value">{value}</div></div>;
}

export function MetricCards({ row, cols }: { row: Record<string, unknown>; cols: string[] }) {
  return <div className="as-metrics">{cols.map((c) => <Card key={c} label={nice(c)} value={typeof row[c] === "string" ? String(row[c]) : fmt(num(row[c]) ?? 0)} />)}</div>;
}

/** One series as horizontal bars: label, bar, value at the tip. What is measured is said above it (no legend for one series). */
export function Bars({ rows, label, value }: { rows: Rows; label: string; value: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const vals = rows.map((r) => num(r[value]) ?? 0);
  const max = Math.max(1e-9, ...vals.map(Math.abs));
  return <figure className="as-bars" aria-label={`${nice(value)} by ${nice(label)}`}>
    {rows.map((r, i) => <div key={i} className={`as-bars__row${hover === i ? " is-hover" : ""}`} tabIndex={0} title={`${String(r[label] ?? "–")}: ${String(r[value] ?? "–")}`}
      onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}>
      <span className="as-bars__name">{String(r[label] ?? "–")}</span>
      <span className="as-bars__track"><span className="as-bars__bar" style={{ width: `${(100 * Math.abs(vals[i])) / max}%` }} /><span className="as-bars__val">{String(r[value] ?? "–")}</span></span>
    </div>)}
  </figure>;
}

/** The rows of an answer: a chart or figure cards when the figures allow it, with the table one click away (and the table alone otherwise).
 * The switch is one small two-part control above the figures, so the table below always has the whole width. */
export function RowsView({ rows, cols, table }: { rows: Rows; cols: string[]; table: React.ReactNode }) {
  const shape = shapeOf(rows, cols);
  const [asTable, setAsTable] = useState(false);
  if (!shape) return <>{table}</>;
  const visual = shape.kind === "bars" ? "Chart" : "Cards";
  const what = shape.kind === "bars" ? `${nice(shape.value)} by ${nice(shape.label)}` : shape.kind === "kv" ? `${rows.length} measures` : `${shape.cols.length} figures`;
  return <div className="as-viz">
    <div className="as-viz__bar">
      <span className="as-viz__what">{what}</span>
      <div className="as-seg" role="group" aria-label="Show the figures as">
        <button type="button" className="as-seg__btn" aria-pressed={!asTable} onClick={() => setAsTable(false)}>
          <span className={`as-seg__ic as-seg__ic--${shape.kind === "bars" ? "chart" : "cards"}`} aria-hidden="true" />{visual}</button>
        <button type="button" className="as-seg__btn" aria-pressed={asTable} onClick={() => setAsTable(true)}>
          <span className="as-seg__ic as-seg__ic--table" aria-hidden="true" />Table</button>
      </div>
    </div>
    {asTable ? table : shape.kind === "cards" ? <MetricCards row={rows[0]} cols={shape.cols} />
      : shape.kind === "kv" ? <div className="as-metrics">{rows.map((r, i) => <Card key={i} label={nice(String(r[shape.label] ?? "–"))}
          value={shares(rows, shape.value) ? pct(r[shape.value]) : String(r[shape.value] ?? "–")} />)}</div>
      : <Bars rows={rows} label={shape.label} value={shape.value} />}
  </div>;
}
