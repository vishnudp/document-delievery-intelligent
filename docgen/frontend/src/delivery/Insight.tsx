import { useEffect, useMemo, useState, type ReactNode } from "react";
import { request } from "../api";
import { matches, SearchBox, usePaged } from "../components/Listing";
import { useLoad } from "../components/useLoad";
import "./insight.css";

/*
 * The one screen of every reusable insight (backend/app/delivery/insights.py). An insight is defined once on the server; the same
 * report is what its agent, the assistant and the MCP tool give. Its parameters, figures, findings and tables are drawn from the
 * report itself, so a new insight needs no new screen. Record forms of a group (code changes, incidents…) are passed as `extras`.
 */

export interface InsightCol { key: string; label: string; format: string }
export interface InsightTile { key: string; label: string; value: number | string | null; format: string; hint: string; tone: string; formula: string }
export interface InsightSection { key: string; title: string; description: string; columns: InsightCol[]; rows: Record<string, unknown>[]; empty: string }
export interface InsightNote { statement: string; severity: "info" | "warning" | "problem"; ref: string; ref_text: string }
export interface InsightReport {
  key: string; title: string; summary: string; as_of: string | null; scope: Record<string, unknown>; tiles: InsightTile[]; sections: InsightSection[];
  findings: InsightNote[]; notes: string[]; records: number; confidence: string | null; options: Record<string, { value: string; label: string }[]>;
  proposals: { title: string; summary: string }[];
}
interface SchemaProp { type?: string; format?: string; enum?: string[]; title?: string; description?: string; default?: unknown; anyOf?: SchemaProp[] }
export interface InsightInfo {
  key: string; title: string; module: string; description: string; tab: string; order: number; group?: string; on: boolean; reason: string;
  params: { properties?: Record<string, SchemaProp> }; how: string[]; runs: string[]; proposes: string; examples: string[];
}

const base = (ws: string) => `/api/projects/${ws}/delivery/insights`;
const query = (p: Record<string, string>) => new URLSearchParams(Object.entries(p).filter(([, v]) => v !== "" && v != null)).toString();
export const insightApi = {
  list: (ws: string) => request<{ insights: InsightInfo[]; groups?: Record<string, string> }>(base(ws)),
  get: (ws: string, key: string, p: Record<string, string>) => request<InsightReport>(`${base(ws)}/${key}?${query(p)}`),
  reportUrl: (ws: string, key: string, p: Record<string, string>) => `${base(ws)}/${key}/report?${query(p)}`,
};

/** A value as the server's format says: pct 0.42 → 42%, hours, days, lists, dates. */
export function show(v: unknown, format: string): string {
  if (v == null || v === "") return "–";
  if (typeof v === "number") {
    if (format === "pct") return `${Math.round(v * 100)}%`;
    if (format === "hours") return `${+v.toFixed(1)} h`;
    if (format === "days") return `${+v.toFixed(1)} d`;
    if (format === "minutes") return `${+v.toFixed(1)} min`;
    return Number.isInteger(v) ? v.toLocaleString() : (+v.toFixed(2)).toLocaleString();
  }
  if (Array.isArray(v)) return v.length ? v.join(", ") : "–";
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (format === "datetime" && typeof v === "string") return v.slice(0, 16).replace("T", " ");
  return String(v);
}

const STATUS_TONE = (v: string) => /^(blocked|failed|fail|down|critical|high|overdue|at risk|not ready|red|breached|broken|stale|overloaded|missing|open sev1|sev1|conflicts|checks failing|unreviewed)/i.test(v) ? "pill--bad"
  : /^(behind|warning|degraded|medium|partly ready|amber|waiting|aging|drift|sev2|review|pending|risk|changes requested|not linked|draft)/i.test(v) ? "pill--warn"
  : /^(ok|passed|pass|ready|done|on track|available|green|merged|succeeded|healthy|met|fixed|resolved|low)/i.test(v) ? "pill--ok" : "";

function Cell({ v, format }: { v: unknown; format: string }) {
  if (format === "status" && typeof v === "string" && v) return <span className={`pill ${STATUS_TONE(v)}`}>{v}</span>;
  if (format === "link" && typeof v === "string" && /^https?:\/\//.test(v)) return <a href={v} target="_blank" rel="noreferrer">Open</a>;
  if (format === "link" && typeof v === "string" && v.startsWith("#")) return <a href={v}>Open</a>;
  return <>{show(v, format)}</>;
}

function Table({ s, id }: { s: InsightSection; id: string }) {
  const [q, setQ] = useState("");
  const shown = useMemo(() => s.rows.filter((r) => matches(q, ...s.columns.map((c) => show(r[c.key], c.format)))), [q, s]);
  const { rows, pager } = usePaged(shown, `ins.${id}.${s.key}`, 10);
  return (
    <section className="ins-section" aria-labelledby={`ins-${id}-${s.key}`}>
      <h3 id={`ins-${id}-${s.key}`} className="ins-h3">{s.title} <span className="muted small">({s.rows.length})</span></h3>
      {s.description && <p className="muted small ins-desc">{s.description}</p>}
      {!s.rows.length ? <p className="muted small">{s.empty}</p> : <>
        {s.rows.length > 10 && <SearchBox value={q} onChange={setQ} placeholder={`Search ${s.title.toLowerCase()}`} label={`Search ${s.title}`} found={shown.length} total={s.rows.length} />}
        <div className="table-wrap"><table className="table ins-table">
          <thead><tr>{s.columns.map((c) => <th key={c.key} className={["num", "pct", "hours", "days", "minutes"].includes(c.format) ? "num" : ""}>{c.label}</th>)}</tr></thead>
          <tbody>{rows.map((r, i) => <tr key={i}>{s.columns.map((c) => <td key={c.key} className={["num", "pct", "hours", "days", "minutes"].includes(c.format) ? "num" : ""}><Cell v={r[c.key]} format={c.format} /></td>)}</tr>)}</tbody>
        </table></div>
        {pager}
      </>}
    </section>
  );
}

function Param({ name, prop, value, options, onChange }: { name: string; prop: SchemaProp; value: string; options?: { value: string; label: string }[]; onChange: (v: string) => void }) {
  const p = prop.anyOf?.find((x) => x.type && x.type !== "null") ?? prop;
  const label = prop.title?.replace(/ Id$/, "") ?? name;
  if (options) return <label>{label}<select value={value} onChange={(e) => onChange(e.target.value)}><option value="">Default</option>{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></label>;
  if (p.enum) return <label>{label}<select value={value} onChange={(e) => onChange(e.target.value)}><option value="">Default</option>{p.enum.map((o) => <option key={o}>{o}</option>)}</select></label>;
  if (p.type === "boolean") return <label className="ins-check"><input type="checkbox" checked={value === "true"} onChange={(e) => onChange(e.target.checked ? "true" : "")} /> {label}</label>;
  if (p.format === "date") return <label>{label}<input type="date" value={value} max={new Date().toISOString().slice(0, 10)} onChange={(e) => onChange(e.target.value)} /></label>;
  if (p.type === "integer" || p.type === "number") return <label>{label}<input type="number" value={value} onChange={(e) => onChange(e.target.value)} /></label>;
  return <label>{label}<input type="text" value={value} placeholder={String(prop.default ?? "")} onChange={(e) => onChange(e.target.value)} /></label>;
}

/** One insight: its parameters, summary, figures, findings and tables, and the report to download. */
export function InsightView({ ws, info, extras, reloadKey = 0 }: { ws: string; info: InsightInfo; extras?: ReactNode; reloadKey?: number }) {
  const [params, setParams] = useState<Record<string, string>>({});
  const r = useLoad(() => insightApi.get(ws, info.key, params), [ws, info.key, JSON.stringify(params), reloadKey]);
  const props = Object.entries(info.params.properties ?? {}).filter(([k]) => k !== "propose");
  const d = r.data;
  return (
    <div className="ins" data-insight={info.key}>
      <div className="ins-head">
        <div><h2 className="ins-title">{info.title}</h2><p className="muted small">{info.description}</p></div>
        <div className="ins-controls">
          {props.map(([k, prop]) => <Param key={k} name={k} prop={prop} value={params[k] ?? ""} options={d?.options?.[k]} onChange={(v) => setParams((x) => ({ ...x, [k]: v }))} />)}
          <a className="btn btn--ghost" href={insightApi.reportUrl(ws, info.key, params)} download>Download report</a>
        </div>
      </div>
      {r.error && <div className="notice notice--error" role="alert">{r.error}</div>}
      {!d && !r.error && <p className="muted">Working it out…</p>}
      {d && <>
        <p className="ins-summary">{d.summary}</p>
        {!!d.tiles.length && <div className="ins-tiles">{d.tiles.map((t) =>
          <div key={t.key} className={`ins-tile ins-tile--${t.tone || "plain"}`} title={t.formula || undefined}>
            <span>{t.label}</span><strong>{show(t.value, t.format)}</strong>{t.tone && t.tone !== "plain" && <em className="sr-only">{t.tone === "bad" ? "needs attention" : t.tone === "warn" ? "watch" : "good"}</em>}
            {(t.hint || t.formula) && <small>{t.hint || t.formula}</small>}
          </div>)}</div>}
        {!!d.findings.length && <ul className="ins-findings">{d.findings.slice(0, 12).map((f, i) =>
          <li key={i} className={`ins-finding ins-finding--${f.severity}`}><span className={`pill ${f.severity === "problem" ? "pill--bad" : f.severity === "warning" ? "pill--warn" : ""}`}>{f.severity === "problem" ? "Problem" : f.severity === "warning" ? "Warning" : "Note"}</span> {f.statement}</li>)}
          {d.findings.length > 12 && <li className="muted small">and {d.findings.length - 12} more in the report.</li>}</ul>}
        {d.sections.map((s) => <Table key={s.key} s={s} id={info.key} />)}
        {!!d.notes.length && <details className="ins-notes"><summary>About the data ({d.notes.length})</summary><ul>{d.notes.map((n, i) => <li key={i}>{n}</li>)}</ul></details>}
        <p className="muted small ins-foot">Worked out {d.as_of ? `at ${d.as_of.slice(0, 16).replace("T", " ")}` : "now"} from {d.records} record(s) · confidence {d.confidence ?? (d.records ? "medium" : "insufficient")}.
          {" "}The same figures come from the agent <code>{info.key}</code>, the assistant and the MCP tool <code>delivery_{info.key}</code>.</p>
      </>}
      {extras}
    </div>
  );
}

/** Every insight of a delivery tab, one pill each. Insights whose module is off say why and where to switch it on. */
export function InsightTab({ ws, tab, extras, intro, first, reloadKey = 0 }: { ws: string; tab: string; extras?: Record<string, ReactNode>; intro?: ReactNode; first?: string; reloadKey?: number }) {
  const list = useLoad(() => insightApi.list(ws), [ws]);
  const all = (list.data?.insights ?? []).filter((i) => i.tab === tab);
  const on = all.filter((i) => i.on);
  const [pick, setPick] = useState<string>(first ?? "");
  useEffect(() => { if (on.length && !on.some((i) => i.key === pick)) setPick(on[0].key); }, [on.map((i) => i.key).join(","), pick]);
  const cur = on.find((i) => i.key === pick);
  if (list.error) return <div className="notice notice--error" role="alert">{list.error}</div>;
  if (!list.data) return <p className="muted">Reading…</p>;
  const off = all.filter((i) => !i.on);
  const groups = list.data.groups ?? {};
  const grouped = all.some((i) => i.group && groups[i.group]);
  return (
    <div className="ins-tab">
      {intro}
      {on.length > 0 && !grouped && <div className="tabs tabs--small" role="tablist" aria-label="Insights">{on.map((i) =>
        <button key={i.key} type="button" role="tab" aria-selected={i.key === pick} onClick={() => setPick(i.key)}>{i.title}</button>)}</div>}
      {on.length > 0 && grouped && <div className="ins-groups">{Object.entries(groups).map(([g, label]) => {
        const mine = on.filter((i) => (i.group || "") === g);
        return mine.length ? <div key={g} className="ins-group" role="group" aria-label={label}><span className="ins-group-label">{label}</span>
          <div className="tabs tabs--small" role="tablist" aria-label={label}>{mine.map((i) =>
            <button key={i.key} type="button" role="tab" aria-selected={i.key === pick} onClick={() => setPick(i.key)}>{i.title}</button>)}</div></div> : null;
      })}{on.some((i) => !i.group || !groups[i.group]) && <div className="ins-group"><span className="ins-group-label">Other</span>
        <div className="tabs tabs--small" role="tablist" aria-label="Other">{on.filter((i) => !i.group || !groups[i.group]).map((i) =>
          <button key={i.key} type="button" role="tab" aria-selected={i.key === pick} onClick={() => setPick(i.key)}>{i.title}</button>)}</div></div>}</div>}
      {cur && <InsightView key={cur.key} ws={ws} info={cur} extras={extras?.[cur.key]} reloadKey={reloadKey} />}
      {!on.length && <p className="muted">None of these is switched on for this project yet.</p>}
      {!!off.length && <details className="ins-off"><summary>Switched off here ({off.length})</summary>
        <ul>{off.map((i) => <li key={i.key}><strong>{i.title}</strong>: {i.description}. <span className="muted small">{i.reason} Switch it on in Settings → Modules.</span></li>)}</ul></details>}
    </div>
  );
}
