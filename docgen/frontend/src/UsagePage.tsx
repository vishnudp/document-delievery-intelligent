import { Fragment, useEffect, useState } from "react";
import { api } from "./api";
import { LangfusePanel } from "./components/LangfusePanel";
import { useLoad } from "./components/useLoad";
import { useMe } from "./me";
import { count, duration, money, number } from "./format";
import type { Usage, UsageBy, UsageCost, UsageDocument, UsagePart, UsagePartKey, UsageSum, Workspace } from "./types";

const BY: [UsageBy, string][] = [["version", "Document version"], ["document", "Document type"], ["feature", "Feature"], ["section", "Section"], ["step", "Step or purpose"]];
const PARTS = [["repeated", "Sent again"], ["fresh", "Sent for the first time"], ["output", "Written by the model"]] as const;
const THINKING: [number, string][] = [[0, "None"], [1, "As much as the answer"], [3, "Three times the answer"]];
const STATE: Record<string, string> = { writing: "being written", unfinished: "not finished", deleted: "deleted", changes_requested: "changes requested" };

/** How many tokens the documents took, why, and what the same work would have cost elsewhere. For administrators. */
export function UsagePage({ projects, project, onProject }: { projects: Workspace[]; project: string; onProject: (id: string) => void }) {
  const { me } = useMe();
  const [feature, setFeature] = useState("");
  const [doc, setDoc] = useState("");
  const [days, setDays] = useState("");
  // each part of the platform on its own: which one uses the most tokens, and why
  const [part, setPart] = useState<"" | UsagePartKey>("");
  const docs = part === "" || part === "docs";
  const { data, error, reload } = useLoad(() => api.usage({ project, feature: docs ? feature : "", document: docs ? doc : "", days, part }), [project, feature, doc, days, part]);
  useEffect(() => { setFeature(""); setDoc(""); }, [project]);
  useEffect(() => {
    if (!data?.running) return;
    const t = setInterval(() => void reload(), 30_000);
    return () => clearInterval(t);
  }, [data?.running, reload]);

  return (
    <main className="main usage">
      <header className="hero hero--usage panel__head">
        <h1>Usage and cost</h1>
        <p className="lede">How many tokens each part of the platform uses (Delivery Intelligence, the Documentation Pipeline and the Assistant), what for and why, and what the same work would cost with other models. A token is a piece of a word. Models are priced by them.</p>
      </header>
      <nav className="tabs usage__parts-tabs" aria-label="Part of the platform">
        {([["", "All parts"], ["delivery", "Delivery Intelligence"], ["docs", "Documentation Pipeline"], ["assistant", "Assistant"]] as const).map(([k, t]) =>
          <button key={k} type="button" className="tab" aria-current={part === k ? "page" : undefined} onClick={() => setPart(k)}>{t}</button>)}
      </nav>
      <div className="usage__filters" role="group" aria-label="What to show">
        <Choice label="Project" value={project} all="All projects" options={projects.map((p) => [p.id, p.name])} onChange={onProject} />
        {docs && <Choice label="Feature" value={feature} all="All features" options={data?.features ?? []} onChange={setFeature} />}
        {docs && <Choice label="Document type" value={doc} all="All document types" options={data?.documents_types ?? []} onChange={setDoc} />}
        <Choice label="Time" value={days} all="All time" options={[["1", "Last 24 hours"], ["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"]]} onChange={setDays} />
      </div>
      {error && <div className="notice notice--error" role="alert">{error === "Not Found" ? "The backend that is running does not know this page yet. It appears after the backend was started again." : error}</div>}
      {data?.parts && <Parts parts={data.parts} chosen={part} onChoose={setPart} />}
      {data && (data.total.requests === 0
        ? <div className="notice"><p>{data.total.from_cache ? `No model was asked for this choice. ${data.total.from_cache} answers came from the cache, which uses no tokens.`
          : part === "delivery" ? "Delivery Intelligence has not asked a model yet. It does when actions are read from meeting notes or a report is summarised."
          : part === "assistant" ? "The Assistant has not asked a model yet. It does to read a question, choose a tool or put an answer in plain words."
          : "No model was asked for this choice yet. The figures appear when step 13 writes a document."}</p></div>
        : <Figures data={data} docs={docs} />)}
      {data && me.is_platform_admin && <LangfusePanel days={days} />}
    </main>
  );
}

function Choice({ label, value, all, options, onChange }: { label: string; value: string; all: string; options: [string, string][]; onChange: (v: string) => void }) {
  return <label><span>{label}</span>
    <select value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{all}</option>
      {options.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
    </select></label>;
}

/** Delivery Intelligence, the Documentation Pipeline and the Assistant side by side: tokens, share, what for and why. */
function Parts({ parts, chosen, onChoose }: { parts: UsagePart[]; chosen: string; onChoose: (k: UsagePartKey) => void }) {
  const top = Math.max(1, ...parts.map((p) => p.tokens));
  return <section className="usage__part" aria-labelledby="usage-parts">
    <h2 id="usage-parts">Which part uses the most tokens, and why</h2>
    <ol className="usage__ranks usage__byparts">
      {parts.map((p) => <li key={p.part} className={`usage__bypart usage__bypart--${p.part} ${chosen === p.part ? "is-chosen" : ""}`}>
        <div className="usage__name"><strong>{p.title}</strong>
          <span className="small muted">{number(p.requests)} requests · {duration(p.seconds)} of the model · {p.paid.requests ? money(p.paid.usd) : "local models, no cost a token"}</span></div>
        <div className="usage__track"><div className="usage__stack" style={{ width: `${p.tokens ? Math.max(1, (100 * p.tokens) / top) : 0}%` }}><i className={`usage__partbar usage__partbar--${p.part}`} style={{ flexGrow: 1 }} /></div></div>
        <div className="usage__value"><strong title={number(p.tokens)}>{count(p.tokens)}</strong><span className="small muted">{(100 * p.share).toFixed(p.share < 0.1 ? 1 : 0)}%</span></div>
        {p.tokens > 0 ? <div className="usage__bypart-detail">
          <ul className="usage__why">{p.why.map((w) => <li key={w.text}>{w.text}{w.less && <span className="muted"> {w.less}</span>}</li>)}</ul>
          {p.purposes.length > 0 && <table className="usage__purposes"><caption className="small muted">What for</caption><tbody>
            {p.purposes.map((r) => <tr key={r.label}><td>{r.label}</td><td className="num">{count(r.tokens)}</td><td className="num muted">{(100 * r.share).toFixed(0)}%</td></tr>)}
          </tbody></table>}
          {p.projects.length > 1 && <p className="small muted">Most in: {p.projects.slice(0, 3).map((x) => `${x.label} (${(100 * x.share).toFixed(0)}%)`).join(", ")}</p>}
          {chosen !== p.part && <button type="button" className="secondary" onClick={() => onChoose(p.part)}>Show only {p.title}</button>}
        </div> : <p className="small muted usage__bypart-detail">No model requests in this choice.</p>}
      </li>)}
    </ol>
  </section>;
}

function Figures({ data, docs }: { data: Usage; docs: boolean }) {
  const t = data.total;
  return <>
    {data.running && <p className="small muted usage__note" role="status">A step is running, so these figures still grow. They are read again every 30 seconds.</p>}
    <dl className="usage__tiles">
      <Tile label="Tokens" value={count(t.tokens)} note={`${count(t.input)} sent, ${count(t.output)} written`} title={number(t.tokens)} />
      <Tile label="Model requests" value={number(t.requests)} note={t.from_cache ? `${number(t.from_cache)} more came from the cache` : "None came from the cache"} />
      <Tile label="Time of the model" value={duration(t.seconds)} note={t.tokens_per_second ? `${t.tokens_per_second.toFixed(1)} written tokens a second, reading included` : ""} />
      <Tile label="One request, typically" value={t.median_seconds === null ? "–" : duration(t.median_seconds)} note={t.slow_seconds === null ? "" : `The slowest take ${duration(t.slow_seconds)}`} />
      <Tile label="Rejected answers" value={number(t.rejected)} note={`${((100 * t.rejected) / t.requests).toFixed(0)}% of the requests`} />
      <Tile label="Paid so far" value={money(t.paid.usd)} note={!t.paid.requests ? "Only models on your own computer" : t.paid.unpriced ? `${t.paid.unpriced} online requests have no known price` : `${number(t.paid.requests)} online requests`} />
    </dl>
    {(t.unknown > 0 || t.estimated > 0) && <p className="small muted usage__note">
      {t.unknown > 0 && `${number(t.unknown)} requests have no token count and are missing from the sums. `}
      {t.estimated > 0 && `${number(t.estimated)} requests are estimated from the length of their text, because the model does not say how much it used.`}
    </p>}
    <Ranking data={data} docs={docs} />
    <Costs data={data} />
    {docs && <Documents rows={data.documents} />}
  </>;
}

const Tile = ({ label, value, note, title }: { label: string; value: string; note: string; title?: string }) =>
  <div><dt>{label}</dt><dd title={title}>{value}</dd>{note && <dd className="small muted">{note}</dd>}</div>;

const partsOf = (s: UsageSum) => ({ repeated: s.repeated, fresh: s.input - s.repeated, output: s.output });

function Ranking({ data, docs }: { data: Usage; docs: boolean }) {
  const [chosen, setBy] = useState<UsageBy>("version");
  // delivery and the assistant write no documents: their calls compare by what they were for
  const by: UsageBy = docs ? chosen : "step";
  const { rows, more } = data.ranking[by];
  const top = rows[0]?.tokens ?? 1;
  return <section className="usage__part" aria-labelledby="usage-top">
    <h2 id="usage-top">What uses the most tokens, and why</h2>
    <div className="usage__bar">
      <div className="seg seg--small" role="group" aria-label="Compare by">
        {(docs ? BY : BY.filter(([k]) => k === "step")).map(([k, text]) => <button key={k} type="button" className={by === k ? "is-on" : ""} aria-pressed={by === k} onClick={() => setBy(k)}>{text}</button>)}
      </div>
      <ul className="usage__legend">{PARTS.map(([k, text]) => <li key={k}><i className={`usage__${k}`} />{text}</li>)}</ul>
    </div>
    {rows.length === 0 && <p className="muted">Nothing of this kind has a token count yet.</p>}
    <ol className="usage__ranks">
      {rows.map((r, i) => {
        const p = partsOf(r);
        return <li key={`${r.label}|${r.under}|${i}`}>
          <div className="usage__name"><strong>{r.label}</strong>{r.under && <span className="small muted">{r.under}</span>}</div>
          <div className="usage__track" tabIndex={0} aria-label={PARTS.map(([k, text]) => `${text}: ${number(p[k])}`).join(". ")}>
            <div className="usage__stack" style={{ width: `${Math.max(1, (100 * r.tokens) / top)}%` }}>
              {PARTS.filter(([k]) => p[k] > 0).map(([k]) => <i key={k} className={`usage__${k}`} style={{ flexGrow: p[k] }} />)}
            </div>
            <div className="usage__tip" role="tooltip">{PARTS.map(([k, text]) => <div key={k}><i className={`usage__${k}`} />{text}<b>{number(p[k])}</b></div>)}</div>
          </div>
          <div className="usage__value"><strong title={number(r.tokens)}>{count(r.tokens)}</strong><span className="small muted">{(100 * r.share).toFixed(r.share < 0.1 ? 1 : 0)}%</span></div>
          <ul className="usage__why">{r.why.map((w) => <li key={w.text}>{w.text}{w.less && i === 0 && <span className="muted"> {w.less}</span>}</li>)}</ul>
        </li>;
      })}
    </ol>
    {more > 0 && <p className="small muted">{more} more use less than these.</p>}
  </section>;
}

function Costs({ data }: { data: Usage }) {
  const [thinking, setThinking] = useState(0);
  const [cache, setCache] = useState(false);
  const total = (c: UsageCost) => (cache ? c.input_cached : c.input) + c.output * (1 + thinking);
  const rows = [...data.costs].sort((a, b) => total(b) - total(a));
  const top = Math.max(...rows.map(total), 1e-9);
  const each = rows.some((c) => c.per_document !== null);
  return <section className="usage__part" aria-labelledby="usage-cost">
    <h2 id="usage-cost">What the same work would cost with other models</h2>
    <p className="muted usage__text">The {count(data.total.tokens)} tokens above at the list price of each provider, the most expensive first.</p>
    <div className="usage__bar">
      <label className="usage__inline">Hidden thinking of the model
        <select value={thinking} onChange={(e) => setThinking(Number(e.target.value))}>{THINKING.map(([n, text]) => <option key={n} value={n}>{text}</option>)}</select></label>
      <label className="usage__inline"><input type="checkbox" checked={cache} onChange={(e) => setCache(e.target.checked)} /> Repeated text at the lower cache price</label>
    </div>
    <div className="table-wrap"><table className="usage__costs">
      <thead><tr><th scope="col">Model</th><th scope="col" className="usage__num">Price per million, sent</th><th scope="col" className="usage__num">Price per million, written</th><th scope="col">Cost of this work</th>{each && <th scope="col" className="usage__num">One finished document</th>}</tr></thead>
      <tbody>{rows.map((c) => <tr key={c.id}>
        <th scope="row">{c.name}<span className="small muted">{c.provider}{c.later && `. From ${new Date(c.later.from).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" })}: ${money(c.later.input)} and ${money(c.later.output)}`}</span></th>
        <td className="usage__num">{money(c.input_price)}</td><td className="usage__num">{money(c.output_price)}</td>
        <td><div className="usage__cost"><span><i style={{ width: `${Math.max(1, (100 * total(c)) / top)}%` }} /></span><b>{money(total(c))}</b></div></td>
        {each && <td className="usage__num">{c.per_document === null ? "–" : money(c.per_document)}</td>}
      </tr>)}</tbody>
    </table></div>
    <ul className="small muted usage__notes">
      <li>This is an estimate. Each model cuts text into tokens in its own way, so its count can differ from the one measured here, for example by 30%.</li>
      <li>Most online models think before they answer, and that is charged as written text. The models on your computer did not do this, so it is not in the measured figures. Use "Hidden thinking" to add it.</li>
      <li>The cache price holds when requests follow each other within minutes. With Claude, the app would also have to ask for it, which it does not do today.</li>
      {each && <li>"One finished document" is the average of the versions that were completed, without the two options above.</li>}
      <li>Prices checked on {new Date(data.prices.checked).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" })}: {Object.entries(data.prices.sources).map(([name, url], i) => <Fragment key={name}>{i > 0 && ", "}<a href={url} target="_blank" rel="noreferrer">{name}</a></Fragment>)}. They are kept in <code>backend/app/llm/prices.yaml</code>.</li>
    </ul>
  </section>;
}

function Documents({ rows }: { rows: UsageDocument[] }) {
  const [open, setOpen] = useState<number | null>(null);
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, 25);
  const cells = (s: UsageSum) => <>
    <td className="usage__num">{number(s.input)}</td><td className="usage__num">{number(s.repeated)}</td><td className="usage__num">{number(s.output)}</td><td className="usage__num">{number(s.tokens)}</td>
    <td className="usage__num">{number(s.requests)}</td><td className="usage__num">{duration(s.seconds)}</td></>;
  if (!rows.length) return null;
  return <section className="usage__part" aria-labelledby="usage-docs">
    <h2 id="usage-docs">Every document and version</h2>
    <div className="table-wrap"><table>
      <thead><tr><th scope="col">Document</th><th scope="col">Version</th><th scope="col" className="usage__num">Sent</th><th scope="col" className="usage__num">Of that, again</th><th scope="col" className="usage__num">Written</th><th scope="col" className="usage__num">Tokens</th><th scope="col" className="usage__num">Requests</th><th scope="col" className="usage__num">Model time</th><th scope="col">Model</th></tr></thead>
      <tbody>{shown.map((r, i) => <Fragment key={i}>
        <tr>
          <td>{r.sections.length ? <button type="button" className="link" aria-expanded={open === i} onClick={() => setOpen(open === i ? null : i)}>{r.document}</button> : r.document}<div className="small muted">{r.feature}, {r.project}</div></td>
          <td>{r.version ?? "–"}{r.state && <div className="small muted">{STATE[r.state] ?? r.state}</div>}</td>{cells(r)}<td className="small">{r.models.join(", ")}{r.estimated > 0 && <span className="pill">estimated</span>}{r.unknown > 0 && <span className="pill">{r.unknown} not counted</span>}</td>
        </tr>
        {open === i && r.sections.map((s) => <tr key={s.section} className="usage__section"><td colSpan={2}>{s.section}{s.rejected > 0 && <span className="pill pill--warn">{s.rejected} rejected</span>}</td>{cells(s)}<td /></tr>)}
      </Fragment>)}</tbody>
    </table></div>
    {rows.length > shown.length && <button type="button" className="link" onClick={() => setAll(true)}>Show all {rows.length}</button>}
  </section>;
}
