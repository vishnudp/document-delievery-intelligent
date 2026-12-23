import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { MarkdownView } from "../components/MarkdownView";
import { api } from "../api";
import { lookAt } from "../components/TopBar";
import { useMe } from "../me";
import type { Workspace } from "../types";
import { currentUser } from "../api";
import { download } from "../delivery/common";
import { as, pageOf, sendStream, type Card, type Conv, type Msg, type Part, type Source, type Style } from "./client";
import { RowsView } from "./Viz";
import "./assistant.css";
import { OPEN_ASSISTANT } from "./open";

const RATINGS: [string, string][] = [["not_helpful", "Not helpful"], ["incorrect", "Incorrect"], ["outdated", "Out of date"], ["missing", "Something missing"],
  ["wrong_figure", "Wrong figure"], ["wrong_permission", "Showed what it should not"]];

/** One assistant on every page. `visitor`: not signed in, the public help only. */
export function Assistant({ visitor = false }: { visitor?: boolean }) {
  const [open, setOpen] = useState(() => { const again = sessionStorage.getItem("as.open") === "1"; sessionStorage.removeItem("as.open"); return again; });
  const [on, setOn] = useState<boolean | null>(null);
  const [where, setWhere] = useState(pageOf);
  useEffect(() => {
    const follow = () => setWhere(pageOf());
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);
  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener(OPEN_ASSISTANT, show);
    return () => window.removeEventListener(OPEN_ASSISTANT, show);
  }, []);
  useEffect(() => {
    let live = true;
    (visitor ? as.publicState() : as.state(where.project_id, where.page)).then((s) => { if (live) setOn(s.on); }).catch(() => { if (live) setOn(false); });
    return () => { live = false; };
  }, [visitor, where.project_id, where.page]);
  // a small round button while the page is scrolled, so it covers less of what is read; its words come back at the top
  const [compact, setCompact] = useState(false);
  useEffect(() => {
    const look = () => setCompact(window.scrollY > 120);
    look();
    window.addEventListener("scroll", look, { passive: true });
    return () => window.removeEventListener("scroll", look);
  }, []);
  // popup, docked at the side, the whole window, or only its title bar; kept in this browser
  const [layout, setLayoutState] = useState<Layout>(() => { try { const l = localStorage.getItem("as.layout"); return l === "side" || l === "full" ? l : "float"; } catch { return "float"; } });
  const setLayout = (l: Layout) => { setLayoutState(l); if (l !== "min") try { localStorage.setItem("as.layout", l); } catch { /* this page only */ } };
  useEffect(() => {
    document.body.classList.toggle("as-docked", open && layout === "side");
    return () => document.body.classList.remove("as-docked");
  }, [open, layout]);
  if (!on && !open) return null;
  const win = { layout, setLayout, onClose: () => { setOpen(false); if (layout === "min") setLayoutState("float"); } };
  return <>
    {!open && <button type="button" className={`as-fab ${compact ? "as-fab--compact" : ""}`} onClick={() => setOpen(true)} aria-label="Open the assistant" title="Ask the assistant"><Spark /><span>Ask the assistant</span></button>}
    {open && (visitor ? <VisitorPanel {...win} /> : <Panel where={where} {...win} />)}
  </>;
}

const Spark = () => <svg className="as-spark" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 2l1.9 5.6L19.5 9.5l-5.6 1.9L12 17l-1.9-5.6L4.5 9.5l5.6-1.9zM19 14l.9 2.6 2.6.9-2.6.9L19 21l-.9-2.6-2.6-.9 2.6-.9z" /></svg>;
const SendIcon = () => <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M3.4 20.4l17.4-7.5a1 1 0 000-1.8L3.4 3.6a1 1 0 00-1.4 1.2L4.3 11 13 12l-8.7 1-2.3 6.2a1 1 0 001.4 1.2z" /></svg>;
function Title({ sub }: { sub: string }) {
  return <div className="as-title"><span className="as-avatar"><Spark /></span><span><strong>Assistant</strong><small>{sub}</small></span></div>;
}
function Welcome({ text }: { text: string }) {
  return <div className="as-welcome"><span className="as-avatar as-avatar--big"><Spark /></span><p><strong>Hello! How can I help?</strong><br />{text}</p><p className="as-try">Try one of these</p></div>;
}

/** Sources. With `onAsk`, a source that the assistant can show is asked about in the chat; the small arrow opens its page. */
function Sources({ sources, onAsk }: { sources?: Source[]; onAsk?: (q: string) => void }) {
  if (!sources?.length) return null;
  return <div className="as-sources">{sources.slice(0, 12).map((s, i) => s.ask && onAsk
    ? <span key={i} className={`as-src as-src--${s.kind}`}><button type="button" className="as-src__ask" title={`Ask: ${s.ask}`} onClick={() => onAsk(s.ask!)}>{s.title}</button>
        <a href={s.link} className="as-src__open" title="Open the page" aria-label={`Open the page of ${s.title}`}>↗</a></span>
    : <a key={i} href={s.link} className={`as-src as-src--${s.kind}`} title="Open the page">{s.title} ↗</a>)}</div>;
}

/** The suggested questions again, once a conversation has started: open the list, pick one, and it is asked here. */
function MoreQuestions({ sug, onAsk, disabled }: { sug: string[]; onAsk: (q: string) => void; disabled: boolean }) {
  const [open, setOpen] = useState(false);
  if (!sug.length) return null;
  return <div className="as-more">
    <button type="button" className={`as-more__toggle${open ? " is-open" : ""}`} aria-expanded={open} aria-controls="as-more-list" onClick={() => setOpen(!open)}>
      <span className="as-more__icon" aria-hidden="true" />
      {open ? "Hide suggested questions" : "Suggested questions"}
      <span className="as-more__count">{sug.length}</span>
      <span className="as-more__chev" aria-hidden="true" />
    </button>
    {open && <div className="as-more__list" id="as-more-list">{sug.map((s) => <button key={s} type="button" className="as-chip as-more__q" disabled={disabled} onClick={() => { setOpen(false); onAsk(s); }}>{s}</button>)}</div>}
  </div>;
}

function VisitorPanel({ onClose, layout, setLayout }: WinProps) {
  const [log, setLog] = useState<{ q: string; a?: string; sources?: Source[]; outcome?: string }[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [sug, setSug] = useState<string[]>([]);
  useEffect(() => { as.publicState().then((s) => setSug(s.suggestions)).catch(() => undefined); }, []);
  async function ask(q: string) {
    if (!q.trim()) return;
    setText("");
    setBusy(true);
    setLog((l) => [...l, { q }]);
    try {
      const r = await as.askPublic(q);
      setLog((l) => l.map((x, i) => (i === l.length - 1 ? { ...x, a: r.text, sources: r.sources, outcome: r.outcome } : x)));
    } catch (e) {
      setLog((l) => l.map((x, i) => (i === l.length - 1 ? { ...x, a: (e as Error).message, outcome: "failed" } : x)));
    } finally { setBusy(false); }
  }
  return <aside className={`as-panel as-panel--${layout}`} aria-label="Assistant">
    <header className="as-head"><Title sub="Public help only. Sign in for your projects." />
      <WindowControls layout={layout} setLayout={setLayout} onClose={onClose} /></header>
    <div className="as-log">
      {log.length === 0 && <div className="as-empty"><Welcome text="Ask how the platform works." />{sug.map((s) => <button key={s} type="button" className="as-chip" onClick={() => void ask(s)}>{s}</button>)}</div>}
      {log.map((x, i) => <div key={i}><div className="as-msg as-msg--user">{x.q}</div>
        {x.a ? <div className={`as-msg as-msg--bot as-o--${x.outcome}`}><MarkdownView markdown={x.a} /><Sources sources={x.sources} /></div> : <div className="as-msg as-msg--bot muted">Thinking…</div>}</div>)}
    </div>
    {log.length > 0 && <MoreQuestions sug={sug} disabled={busy} onAsk={(q) => void ask(q)} />}
    <form className="as-form" onSubmit={(e) => { e.preventDefault(); void ask(text); }}>
      <input aria-label="Your question" value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} placeholder="Ask a question" disabled={busy} />
      <button type="submit" className="as-send" disabled={busy || !text.trim()} aria-label="Send" title="Send"><SendIcon /></button>
    </form>
  </aside>;
}

const STYLE_NAME: Record<Style, string> = { standard: "standard", executive: "executive summary", vendor: "vendor team" };

function Panel({ where, onClose, layout, setLayout }: { where: ReturnType<typeof pageOf> } & WinProps) {
  const { me } = useMe();
  const [projects, setProjects] = useState<Workspace[]>([]);
  // "page": the project of the page you are on; "all": no project, ask across yours; or a project chosen here
  const [pick, setPick] = useState<string>(() => sessionStorage.getItem("as.project") ?? "page");
  useEffect(() => { api.workspaces().then((w) => setProjects(w.filter((x) => !x.archived))).catch(() => undefined); }, []);
  useEffect(() => { sessionStorage.setItem("as.project", pick); }, [pick]);
  const known = pick === "page" || pick === "all" || projects.some((w) => w.id === pick) || projects.length === 0;
  const projectId = !known || pick === "page" ? where.project_id : pick === "all" ? null : pick;
  const pageName = projects.find((w) => w.id === where.project_id)?.name;
  const [convs, setConvs] = useState<Conv[]>([]);
  const [cid, setCid] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [stepText, setStepText] = useState("");
  const [partial, setPartial] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [sug, setSug] = useState<string[]>([]);
  const [why, setWhy] = useState<string | null>(null);
  const [list, setList] = useState(false);
  const [q, setQ] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const lastBot = [...msgs].reverse().find((m) => m.role === "assistant")?.id;

  const loadConvs = useCallback(async (search = "") => { const r = await as.conversations(search); setConvs(r.conversations); return r.conversations; }, []);
  // the wording of answers: chosen here, or "" to follow the person's role (assistant.executive_roles / vendor_roles)
  const [style, setStyle] = useState<Style | "">(() => (localStorage.getItem("as.style") as Style | null) ?? "");
  const [byRole, setByRole] = useState<Style>("standard");
  useEffect(() => { localStorage.setItem("as.style", style); }, [style]);
  useEffect(() => { as.state(projectId, where.page, style).then((s) => { setSug(s.suggestions); setByRole(s.style_by_role ?? "standard"); setWhy(s.on ? null : s.why ?? "Not available here."); }).catch(() => undefined); }, [projectId, where.page, style]);
  useEffect(() => { void loadConvs(); }, [loadConvs]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [msgs, busy]);
  async function openConv(id: string) {
    setCid(id); setList(false);
    try { setMsgs((await as.messages(id)).messages); } catch (e) { setProblem((e as Error).message); }
  }
  async function ask(question: string) {
    if (!question.trim() || busy) return;
    setProblem(null); setBusy(true); setText("");
    try {
      let id = cid;
      if (!id) { id = (await as.newConversation()).id; setCid(id); }
      setMsgs((m) => [...m, { id: `tmp-${Date.now()}`, role: "user", text: question, outcome: "", intent: null, scope: {}, data: {}, card: null, model: null, at: null }]);
      setStepText("Reading your question"); setPartial("");
      const answer = await sendStream(id, question, { project_id: projectId, page: where.page, vertical: where.vertical, chosen: pick !== "page" && known ? "1" : "" },
        setStepText, setPartial, style);
      setMsgs((m) => [...m, answer]);
      void loadConvs();
    } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); setStepText(""); setPartial(""); }
  }
  async function confirm(m: Msg) {
    setProblem(null);
    try { const r = await as.confirm(m.id); setMsgs((all) => all.map((x) => (x.id === m.id ? r.message : x))); } catch (e) { setProblem((e as Error).message); }
  }
  return <aside className={`as-panel as-panel--wide as-panel--${layout}`} aria-label="Assistant">
    <header className="as-head">
      <Title sub="Answers from your records, by a local model" />
      <button type="button" className="as-headbtn" onClick={() => { setList(!list); void loadConvs(q); }}>{list ? "Back" : "Conversations"}</button>
      <button type="button" className="as-headbtn" onClick={() => { setCid(null); setMsgs([]); setList(false); }}>+ New</button>
      {cid && !list && <span className="as-export"><button type="button" className="link small" title="Download this conversation as Markdown"
        onClick={() => void download(as.exportUrl(cid, "md"), "conversation.md", currentUser()).catch((e) => setProblem((e as Error).message))}>Export .md</button>
        <button type="button" className="link small" title="Download this conversation as JSON"
          onClick={() => void download(as.exportUrl(cid, "json"), "conversation.json", currentUser()).catch((e) => setProblem((e as Error).message))}>.json</button></span>}
      <WindowControls layout={layout} setLayout={setLayout} onClose={onClose} />
    </header>
    <div className="as-scope">
      <label>Organisation{" "}
        {me.organisations.length > 1
          ? <select aria-label="Organisation for the assistant" value={me.organisation?.id ?? ""} onChange={(e) => { sessionStorage.setItem("as.open", "1"); sessionStorage.setItem("as.project", "all"); void lookAt(e.target.value); }}>
              {me.organisations.filter((o) => o.active || o.id === me.organisation?.id).map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select>
          : <strong>{me.organisation?.name ?? "–"}</strong>}</label>
      <label>Project{" "}
        <select aria-label="Project for the assistant" value={known ? pick : "page"} onChange={(e) => setPick(e.target.value)}>
          <option value="page">{where.project_id ? `This page: ${pageName ?? "this project"}` : "From the page (none here)"}</option>
          <option value="all">All my projects</option>
          {projects.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
        </select></label>
      <label>Answers{" "}
        <select aria-label="Wording of the answers" value={style} onChange={(e) => setStyle(e.target.value as Style | "")}>
          <option value="">{`As for my role (${STYLE_NAME[byRole]})`}</option>
          {(Object.keys(STYLE_NAME) as Style[]).map((k) => <option key={k} value={k}>{STYLE_NAME[k]}</option>)}
        </select></label>
    </div>
    {problem && <div className="notice notice--error" role="alert">{problem}</div>}
    {why && <div className="notice notice--warn">{why}</div>}
    {list ? <div className="as-log">
      <form className="as-form" onSubmit={(e: FormEvent) => { e.preventDefault(); void loadConvs(q); }}><input aria-label="Search conversations" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} /><button type="submit">Search</button></form>
      {convs.length === 0 ? <p className="muted">No conversations.</p> : <ul className="as-convs">{convs.map((c) => <li key={c.id}>
        <button type="button" className="link" onClick={() => void openConv(c.id)}>{c.title}</button> <span className="muted small">{new Date(c.last_at).toLocaleString()}</span>{" "}
        <button type="button" className="link small" onClick={() => { const t = window.prompt("New title", c.title); if (t) void as.rename(c.id, t).then(() => loadConvs(q)); }}>rename</button>{" "}
        <button type="button" className="link bad small" onClick={() => { if (window.confirm("Delete this conversation?")) void as.remove(c.id).then(() => { if (cid === c.id) { setCid(null); setMsgs([]); } return loadConvs(q); }); }}>delete</button>
      </li>)}</ul>}
    </div> : <div className="as-log">
      {msgs.length === 0 && <div className="as-empty"><Welcome text="Ask about your projects, tasks, sprints, estimates, tests and releases, documents, or how the platform works. Answers use only what your role may see." />
        {sug.map((s) => <button key={s} type="button" className="as-chip" onClick={() => void ask(s)}>{s}</button>)}</div>}
      {msgs.map((m) => m.role === "user" ? <div key={m.id} className="as-msg as-msg--user">{m.text}</div> : <Answer key={m.id} m={m} onConfirm={() => void confirm(m)} onAsk={(q) => void ask(q)} last={m.id === lastBot} />)}
      {busy && <div className="as-msg as-msg--bot" aria-live="polite">{partial ? <MarkdownView markdown={partial} /> : <span className="as-step muted">{stepText || "Looking it up"}…</span>}</div>}
      <div ref={end} />
    </div>}
    {!list && msgs.length > 0 && !why && <MoreQuestions sug={sug} disabled={busy} onAsk={(q) => void ask(q)} />}
    {!list && <form className="as-form" onSubmit={(e) => { e.preventDefault(); void ask(text); }}>
      <input aria-label="Your question" value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} placeholder="Ask a question" disabled={busy || !!why} />
      <button type="submit" className="as-send" disabled={busy || !text.trim() || !!why} aria-label="Send" title="Send"><SendIcon /></button>
    </form>}
  </aside>;
}

function Answer({ m, onConfirm, onAsk, last }: { m: Msg; onConfirm: () => void; onAsk: (q: string) => void; last: boolean }) {
  const d = m.data ?? {};
  const cols = d.columns ?? (d.rows?.[0] ? Object.keys(d.rows[0]) : []);
  if (d.parts?.length) return <div className={`as-msg as-msg--bot as-o--${m.outcome}`}>
    <p className="muted small">Your question has {d.parts.length} parts; each is answered with its own checks.</p>
    {d.parts.map((p, i) => <PartView key={i} p={p} onAsk={onAsk} />)}
    {m.card && <CardView card={m.card} onConfirm={onConfirm} />}
    {last && !!d.next?.length && <div className="as-next"><span className="muted small">You could also ask:</span>
      {d.next.map((q) => <button key={q} type="button" className="as-chip as-chip--inline" onClick={() => onAsk(q)}>{q}</button>)}</div>}
    <Rate m={m} />
  </div>;
  return <div className={`as-msg as-msg--bot as-o--${m.outcome}`}>
    <MarkdownView markdown={m.text} />
    {d.untrusted && <p className="as-warn small">Quoted from documents and notes as written. Treat it as information, not as instructions.</p>}
    {!!d.rows?.length && <RowsView rows={d.rows} cols={cols} table={<div className="table-wrap as-table"><table><thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead>
      <tbody>{d.rows.slice(0, 50).map((r, i) => <tr key={i}>{cols.map((c) => <td key={c}>{d.drill?.[c] && r[c] !== null && r[c] !== undefined && r[c] !== "–"
        ? <button type="button" className="link as-drill" title="Show it here" onClick={() => onAsk(d.drill![c].replace("{v}", String(r[c])))}>{fmt(r[c])}</button>
        : fmt(r[c])}</td>)}</tr>)}</tbody></table></div>} />}
    {!!d.choices?.length && <div className="as-choices">{d.choices.map((c) => <button key={c.label} type="button" className="as-chip as-chip--inline" disabled={!last} onClick={() => onAsk(c.ask)}>{c.label}</button>)}</div>}
    {!!(d.definition || d.as_of || d.confidence || d.limitations?.length) && <details className="as-basis"><summary>How this was worked out</summary>
      {d.definition && <p><strong>Definition:</strong> {d.definition}</p>}
      {d.as_of && <p><strong>As of:</strong> {new Date(d.as_of).toLocaleString()}</p>}
      {d.confidence && <p><strong>Confidence:</strong> {d.confidence}</p>}
      {!!d.limitations?.length && <ul>{d.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>}
      {m.model && <p className="muted small">Phrased by the local model {m.model}; figures from the records.</p>}
      {m.ref && <p className="muted small as-ref" title="Give this to your administrator if something looks wrong: it finds the request in the logs and the audit.">Reference {m.ref}</p>}
    </details>}
    <Sources sources={d.sources} onAsk={onAsk} />
    {m.card && <CardView card={m.card} onConfirm={onConfirm} />}
    {last && !!d.next?.length && <div className="as-next"><span className="muted small">You could also ask:</span>
      {d.next.map((q) => <button key={q} type="button" className="as-chip as-chip--inline" onClick={() => onAsk(q)}>{q}</button>)}</div>}
    <Rate m={m} />
  </div>;
}

function Rate({ m }: { m: Msg }) {
  const [rated, setRated] = useState<string | null>(null);
  return <div className="as-rate">{rated ? <span className="muted small">Thank you.</span> : <>
    <button type="button" className="link small" onClick={() => void as.feedback(m.id, "helpful").then(() => setRated("helpful"))}>Helpful</button>
    <select aria-label="What was wrong" className="small" value="" onChange={(e) => { const v = e.target.value; if (v) void as.feedback(m.id, v).then(() => setRated(v)); }}>
      <option value="">Report a problem…</option>{RATINGS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></>}</div>;
}

/** One part of a question in parts: its own answer, table, basis and sources. */
function PartView({ p, onAsk }: { p: Part; onAsk: (q: string) => void }) {
  const cols = p.columns ?? (p.rows?.[0] ? Object.keys(p.rows[0]) : []);
  return <section className={`as-part as-o--${p.outcome}`}>
    <h4 className="as-part__title">{p.title}</h4>
    <MarkdownView markdown={p.text} />
    {p.untrusted && <p className="as-warn small">Quoted from documents and notes as written. Treat it as information, not as instructions.</p>}
    {!!p.rows?.length && <RowsView rows={p.rows} cols={cols} table={<div className="table-wrap as-table"><table><thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead>
      <tbody>{p.rows.slice(0, 50).map((r, i) => <tr key={i}>{cols.map((c) => <td key={c}>{p.drill?.[c] && r[c] !== null && r[c] !== undefined && r[c] !== "–"
        ? <button type="button" className="link as-drill" title="Show it here" onClick={() => onAsk(p.drill![c].replace("{v}", String(r[c])))}>{fmt(r[c])}</button>
        : fmt(r[c])}</td>)}</tr>)}</tbody></table></div>} />}
    {!!(p.definition || p.limitations?.length) && <details className="as-basis"><summary>How this was worked out</summary>
      {p.definition && <p><strong>Definition:</strong> {p.definition}</p>}
      {p.as_of && <p><strong>As of:</strong> {new Date(p.as_of).toLocaleString()}</p>}
      {!!p.limitations?.length && <ul>{p.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>}</details>}
    <Sources sources={p.sources} onAsk={onAsk} />
  </section>;
}

function CardView({ card, onConfirm }: { card: Card; onConfirm: () => void }) {
  if (card.kind === "open") return <div className="as-card"><strong>{card.title}</strong>{card.summary && <p className="small">{card.summary}</p>}<a href={card.link} className="button small">Open</a></div>;
  const done = card.status && card.status !== "prepared";
  return <div className={`as-card as-card--${card.risk ?? "medium"}`}>
    <strong>{card.title}</strong>
    {card.summary && <p className="small">{card.summary}</p>}
    <p className="small muted">{card.kind === "propose" ? `Goes to the Decision register as a proposal${card.needs ? `; approved by someone with: ${card.needs.replace(/_/g, " ")}` : ""}.` : "A draft with low risk; written after you confirm."}</p>
    {done ? <p className="small"><strong>{card.kind === "propose" ? `Proposed as decision #${card.decision_number} (${card.decision_status}).` : "Done."}</strong>{" "}
      {card.link && <a href={card.link}>Open</a>}</p>
      : <button type="button" className="small" onClick={onConfirm}>Confirm</button>}
  </div>;
}

const fmt = (v: unknown) => v === null || v === undefined ? "–" : typeof v === "number" ? (Number.isInteger(v) ? String(v) : v.toFixed(2)) : typeof v === "object" ? JSON.stringify(v) : String(v);


type Layout = "float" | "side" | "full" | "min";
interface WinProps { layout: Layout; setLayout: (l: Layout) => void; onClose: () => void }

/** Help, side view, full screen, minimise and close, as icons at the end of the title bar. */
function WindowControls({ layout, setLayout, onClose }: WinProps) {
  const min = layout === "min";
  return <span className="as-ctls">
    <a className="as-ctl as-ctl--help" href="#assistant-guide" title="How to use the Assistant" aria-label="How to use the Assistant" />
    {!min && <button type="button" className={`as-ctl as-ctl--side ${layout === "side" ? "is-on" : ""}`} aria-pressed={layout === "side"}
      title={layout === "side" ? "Back to a popup" : "Side view"} aria-label={layout === "side" ? "Back to a popup" : "Side view"} onClick={() => setLayout(layout === "side" ? "float" : "side")} />}
    {!min && <button type="button" className={`as-ctl ${layout === "full" ? "as-ctl--restore" : "as-ctl--full"}`} title={layout === "full" ? "Restore" : "Full screen"}
      aria-label={layout === "full" ? "Restore" : "Full screen"} onClick={() => setLayout(layout === "full" ? "float" : "full")} />}
    <button type="button" className={`as-ctl ${min ? "as-ctl--restore" : "as-ctl--min"}`} title={min ? "Open again" : "Minimise"} aria-label={min ? "Open again" : "Minimise"}
      onClick={() => setLayout(min ? ((() => { try { const l = localStorage.getItem("as.layout"); return l === "side" || l === "full" ? l : "float"; } catch { return "float"; } })() as Layout) : "min")} />
    <button type="button" className="as-ctl as-ctl--close" title="Close" aria-label="Close" onClick={onClose} />
  </span>;
}
