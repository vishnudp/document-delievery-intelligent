import { DocsLink } from "./components/DocsLink";
import { useEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { STATUS_TEXT } from "./status";
import { MarkdownView } from "./components/MarkdownView";
import { matches, SearchBox, usePaged } from "./components/Listing";
import { useLoad } from "./components/useLoad";
import { useDocsSource } from "./docsSource";
import { SiteIcon, iconFor, type SiteIconName } from "./components/SiteIcon";
import logo from "./assets/karmayogi-logo.svg";
import { readStored, writeStored } from "./draft";
import { downloadHtml } from "./markdown";
import "./docs.css";
import { offers } from "./projectMenu";
import { has, need, terms } from "./publicSearch";
import type { ShownVersion, Site, SiteDoc, SiteFeature, SiteHit, Workspace } from "./types";
import { CtaLabel, FullViewButton } from "./components/FullScreen";
import { DiscussionLog, FROM_REQUIREMENTS } from "./components/DiscussionLog";

export type DocsProject = Pick<Workspace, "id" | "name" | "platform" | "description"> & { menu_off?: string[] };
/** Part of the address after #ws-…/docs: nothing (home), "all", or a feature with an optional document and heading. */
export interface DocsRoute { feature: string | null; key: string | null; anchor: string | null }

const day = (s: string) => new Date(s).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;
const anchorOf = (t: string) => t.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "");
const POLL_MS = 5000;
const IGOT = "https://igotkarmayogi.gov.in/";
const isIgot = (platform: string) => /igot|karmayogi/i.test(platform);
/** Short names for the tabs. */
const TAB: Record<string, string> = { overview: "Overview", key_links: "Key Links", api: "API Documentation", context: "Context Diagrams", user_manual: "User Manual" };
const tabOf = (d: SiteDoc) => TAB[d.key] ?? d.title;

/** The project's documents as a documentation site. It follows the documents: a new version appears by itself. */
export function DocsSite({ projectId, projects, route, manage, account, isPublic, back }: {
  projectId: string; projects: DocsProject[]; route: DocsRoute;
  /** The reader may see drafts and work on the documents. */ manage: boolean; account?: ReactNode; /** The site without the app. */ isPublic?: boolean;
  /** In the app: the way back to it. */ back?: { href: string; label: string };
}) {
  const source = useDocsSource();
  const root = source.root(projectId);
  const [own, setApproved] = useState(readStored<boolean>("docgen.docs.approved") ?? false);
  const approved = own || !manage;
  const [site, setSite] = useState<Site | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [menu, setMenu] = useState(false);
  const [arranging, setArranging] = useState(false);
  const [tick, setTick] = useState(0);
  const seen = useRef("");
  useEffect(() => {
    let on = true;
    const load = async () => {
      if (document.hidden && seen.current) return;
      try {
        const s = await source.site(projectId, approved);
        const text = JSON.stringify(s);
        if (!on) return;
        setError(null);
        if (text !== seen.current) { seen.current = text; setSite(s); }
      } catch (e) { if (on) setError((e as Error).message); }
    };
    seen.current = "";
    void load();
    const t = window.setInterval(load, isPublic ? 10 * 60_000 : POLL_MS);
    return () => { on = false; window.clearInterval(t); };
  }, [projectId, approved, tick]);
  useEffect(() => { setMenu(false); if (!route.anchor) window.scrollTo({ top: 0 }); }, [route.feature, route.key]); // eslint-disable-line react-hooks/exhaustive-deps

  const feature = site?.features.find((f) => f.id === route.feature) ?? null;
  const doc = feature ? feature.documents.find((d) => d.key === route.key) ?? feature.documents[0] : null;
  useEffect(() => {
    if (!site) return;
    const before = document.title;
    document.title = [feature?.name, `${site.project.platform} documentation`].filter(Boolean).join(" | ");
    return () => { document.title = before; };
  }, [site, feature]);

  const nodes = useMemo(() => (site ? menuOf(site) : []), [site]);
  const way = useMemo(() => new Set(route.feature ? findNode(nodes, route.feature).map((n) => n.id) : []), [nodes, route.feature]);
  const [folded, setFolded] = useState<Record<string, boolean>>({});
  const open = (id: string) => (id in folded ? !folded[id] : id === "features" || way.has(id));
  const fold = (id: string) => setFolded((f) => ({ ...f, [id]: open(id) }));
  const chevron = (id: string, name: string) => (
    <button type="button" className="site__fold" aria-expanded={open(id)} aria-label={`Show what is under ${name}`} onClick={() => fold(id)}><SiteIcon name={open(id) ? "down" : "right"} size={16} /></button>
  );
  const item = (n: MenuNode, top = false): JSX.Element => (
    <li key={n.id} className={top ? "is-top" : ""}>
      <span className="site__row">
        <a href={`${root}/${n.id}`} aria-current={n.id === route.feature ? "page" : undefined}><SiteIcon name={top ? iconFor(n.name) : "page"} /><span>{n.name}</span></a>
        {n.children.length > 0 && chevron(n.id, n.name)}
      </span>
      {n.children.length > 0 && open(n.id) && <ul>{n.children.map((c) => item(c))}</ul>}
    </li>
  );
  const topics = nodes.filter((n) => n.category === "other"), features = nodes.filter((n) => n.category !== "other");
  const igot = isIgot(site?.project.platform ?? "");
  const picture = site?.organisation?.logo ?? (igot ? logo : null);
  const here = projects.find((p) => p.id === projectId);
  const has = (k: "settings" | "library") => !here || offers({ menu_off: here.menu_off ?? [] }, k);

  return (
    <div className={`site ${menu ? "site--menu" : ""} ${manage ? "site--team" : ""}`}>
      <header className="site__top">
        <button type="button" className="site__menu" aria-expanded={menu} aria-label="Menu" onClick={() => setMenu(!menu)}><SiteIcon name="menu" size={20} /></button>
        {back && <a className="site__back" href={back.href} title={back.label}><span aria-hidden="true">←</span> {back.label}</a>}
        <a className="site__brand" href={root} aria-label={`${site?.project.platform ?? "Platform"} documentation, home`}>
          {picture ? <img src={picture} alt="" /> : <strong>{site?.project.platform ?? ""}</strong>}<span>Platform<br />documentation</span></a>
        {projects.length > 0 && (
          <div className="site__project">
            {site?.organisation && <><div><span className="where__level" aria-hidden="true">Organisation</span><a className="site__org" href="#projects" aria-label={`Organisation ${site.organisation.name}: all its projects`} title={`All projects of ${site.organisation.name}`}>{site.organisation.name}</a></div><span aria-hidden="true">›</span></>}
            <div><label className="where__level" htmlFor="site-project">Project</label>
            <select id="site-project" value={projectId} onChange={(e) => { window.location.hash = (e.target.value ? source.root(e.target.value) : source.list).slice(1); }}>
              {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              <option value="">All projects…</option>
            </select></div>
          </div>
        )}
        {site && <Search site={site} approved={approved} root={root} />}
        <div className="site__tools">
          {manage && <><label className="sr-only" htmlFor="site-show">Documents to show</label>
          <select id="site-show" value={approved ? "approved" : "all"} onChange={(e) => { const v = e.target.value === "approved"; writeStored("docgen.docs.approved", v); setSite(null); setApproved(v); }}>
            <option value="all">As the team sees it</option>
            <option value="approved">As readers see it: approved only</option>
          </select>
          {has("settings") && <a href={`#ws-${projectId}/settings/public`}>Choose versions{site?.waiting ? ` (${site.waiting} newer)` : ""}</a>}
          {has("library") && <a href={`#ws-${projectId}/features${feature ? `/${feature.id}` : ""}`}>Manage documents</a>}</>}
        </div>
        {igot && <a className="site__go" href={IGOT} target="_blank" rel="noopener noreferrer">Go to iGOT <SiteIcon name="out" size={15} /></a>}
        {account && <div className="site__account">{account}</div>}
      </header>
      <nav className="site__nav" aria-label="Documentation">
        <ul>
          <li className="is-top"><span className="site__row"><a href={root} aria-current={!route.feature ? "page" : undefined}><SiteIcon name="home" /><span>Home</span></a></span></li>
          {topics.map((n) => item(n, true))}
        </ul>
        {features.length > 0 && <>
          <h2><button type="button" aria-expanded={open("features")} onClick={() => fold("features")}><SiteIcon name="grid" /><span>Features</span><SiteIcon name={open("features") ? "down" : "right"} size={16} /></button></h2>
          {open("features") && <ul>{features.map((n) => item(n))}</ul>}
        </>}
        {site && <a className="site__every" href={`${root}/all`} aria-current={route.feature === "all" ? "page" : undefined}>All features A–Z <SiteIcon name="right" size={15} /></a>}
        {site && manage && source.Arrange && <button type="button" className="link site__arrange" onClick={() => setArranging(true)}>Arrange the menu</button>}
      </nav>
      {arranging && source.Arrange && <source.Arrange projectId={projectId} onClose={() => setArranging(false)} onSaved={async () => setSite(await source.site(projectId, approved))} />}
      <main className="site__main">
        {error && <div className="notice notice--error" role="alert">{error}</div>}
        {!site ? !error && <p className="muted site__pad">Loading…</p>
          : feature && doc ? <FeaturePage key={feature.id} site={site} f={feature} doc={doc} root={root} anchor={route.anchor} onShown={() => setTick((t) => t + 1)} />
            : route.feature === "all" ? <AllFeatures site={site} root={root} />
              : route.feature ? <Missing site={site} id={route.feature} root={root} approved={approved} manage={manage} />
                : <Home site={site} root={root} approved={approved} manage={manage} />}
      </main>
    </div>
  );
}

interface MenuNode { id: string; name: string; category: "product" | "other"; place: number; documents: number; children: MenuNode[] }

/** Features with documents and the ones above them, in the order people gave them. A parent without documents is a heading with a page of its own. */
function menuOf(site: Site): MenuNode[] {
  const all = new Map([...site.features.map((f) => ({ ...f, documents: f.documents.length })), ...site.empty.map((f) => ({ ...f, documents: 0 }))].map((f) => [f.id, f]));
  const build = (parent: string | null): MenuNode[] => [...all.values()].filter((f) => (f.parent_id && all.has(f.parent_id) ? f.parent_id : null) === parent)
    .sort((a, b) => a.place - b.place || a.name.localeCompare(b.name)).map((f) => ({ ...f, children: build(f.id) })).filter((n) => n.documents || n.children.length);
  return build(null);
}
const findNode = (nodes: MenuNode[], id: string): MenuNode[] => {       // the way from the top to it
  for (const n of nodes) {
    if (n.id === id) return [n];
    const down = findNode(n.children, id);
    if (down.length) return [n, ...down];
  }
  return [];
};

/** The features under one, on its page. */
function Under({ nodes, root }: { nodes: MenuNode[]; root: string }) {
  return nodes.length ? <p className="site__under"><span className="muted">Also in this part: </span>{nodes.map((n, i) => <span key={n.id}>{i > 0 && ", "}<a href={`${root}/${n.id}`}>{n.name}</a></span>)}</p> : null;
}

/** The documentation sites of all projects, to choose one. */
export function DocsSites({ projects }: { projects: DocsProject[] }) {
  const source = useDocsSource();
  const overview = useLoad(source.overview, [projects]);
  const [q, setQ] = useState("");
  const found = projects.filter((p) => matches(q, p.name));
  const page = usePaged(found, "docs-sites", 12);
  return (
    <main className="main">
      <header className="panel__head">
        <h1>Docs sites</h1>
        {projects.length > 0 && <SearchBox value={q} onChange={setQ} label="Search docs sites" placeholder="Search by project" found={found.length} total={projects.length} />}
      </header>
      {overview.error && <div className="notice notice--error" role="alert">{overview.error}</div>}
      {projects.length === 0 && <p className="muted">No project has published documents yet. Documents appear here after a documentation run publishes them.</p>}
      <ul className="site__cards">
        {page.rows.map((p) => {
          const o = overview.data?.[p.id];
          return (
            <li key={p.id}>
              <h3><DocsLink to={source.root(p.id)}>{p.name}</DocsLink></h3>
              {(p.description || p.platform) && <p>{p.description || p.platform}</p>}
              {o && <p className="small muted">{o.documents ? `${plural(o.documents, "document")}${o.latest_at ? `, updated ${day(o.latest_at)}` : ""}` : "No documents yet"}</p>}
            </li>
          );
        })}
      </ul>
      {page.pager}
    </main>
  );
}

/* ---------------------------------------------------------------- pages */

function Home({ site, root, approved, manage }: { site: Site; root: string; approved: boolean; manage: boolean }) {
  const { totals: t, project: p } = site;
  const recent = useMemo(() => [...site.features].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, 6), [site]);
  return (
    <div className="site__pad">
      <section className="site__hero">
        <div>
        <span className="site__badge">Platform Documentation</span>
        <h1>{p.platform}</h1>
        <p>{p.description || (manage ? `${p.name}: features, architecture and APIs.` : `${p.name}: product documentation.`)}</p>
        <dl className="site__totals">
          {([[t.topics, "Platform topic", "layers"], [t.features, "Feature", "page"], [t.documents, "Document", "book"], [t.diagrams, "Diagram", "tree"]] as [number, string, SiteIconName][]).filter(([n]) => n > 0)
            .map(([n, name, icon]) => <div key={name}><SiteIcon name={icon} size={20} /><span><dd>{n}</dd><dt>{name}{n === 1 ? "" : "s"}</dt></span></div>)}
        </dl>
        </div>
        <Picture />
      </section>
      {site.features.length === 0 ? (
        <p>{!manage ? "No documents yet." : approved ? "No approved document is shown here yet." : site.waiting ? `${plural(site.waiting, "document")} can be shown here. Choose the version of each one.` : "No documents yet."}{" "}
          {manage && <a href={site.waiting ? `#ws-${p.id}/settings/public` : `#ws-${p.id}/features`}>{site.waiting ? "Choose versions" : "Create documents"}</a>}</p>
      ) : (
        <>
          <Start site={site} root={root} />
          <h2>Recently updated</h2>
          <p className="site__sub">The features whose documents changed last.</p>
          <FeatureCards features={recent} root={root} />
          {site.features.length > recent.length && <p><a href={`${root}/all`}>All features A–Z</a></p>}
        </>
      )}
    </div>
  );
}

/** A laptop with a chart: decoration only. */
function Picture() {
  return (
    <svg className="site__picture" width="200" height="150" viewBox="0 0 200 150" aria-hidden="true">
      <circle cx="134" cy="66" r="62" fill="#dfe8f8" />
      <rect x="18" y="26" width="146" height="94" rx="9" fill="#1b4ca1" /><rect x="26" y="34" width="130" height="78" rx="3" fill="#fff" />
      <rect x="35" y="44" width="38" height="5" rx="2.5" fill="#c3d2ec" /><rect x="35" y="54" width="26" height="5" rx="2.5" fill="#c3d2ec" /><rect x="35" y="68" width="40" height="34" rx="3" fill="#e8eef9" />
      <rect x="90" y="82" width="10" height="20" fill="#3f6fc4" /><rect x="105" y="70" width="10" height="32" fill="#3f6fc4" /><rect x="120" y="76" width="10" height="26" fill="#3f6fc4" /><rect x="130" y="40" width="19" height="25" rx="3" fill="#ef951e" />
      <path d="M4 120h174l-10 12H14z" fill="#c3d2ec" />
      <rect x="148" y="90" width="42" height="42" rx="9" fill="#fff" stroke="#e2e8f3" /><circle cx="169" cy="111" r="10" fill="none" stroke="#1b4ca1" strokeWidth="4" /><circle cx="169" cy="111" r="3" fill="#1b4ca1" />
    </svg>
  );
}

const READERS: { who: string; asks: string; icon: SiteIconName; keys: string[] }[] = [
  { who: "New to the platform", asks: "What does a feature do, and how did it come about?", icon: "book", keys: ["overview"] },
  { who: "Architect / engineer", asks: "Which services, stores and flows are involved?", icon: "tree", keys: ["hld", "lld", "context", "api", "sdd"] },
  { who: "Product / feature owner", asks: "What are the requirements, and how is it designed?", icon: "page", keys: ["brd", "prd", "frs", "srs", "overview"] },
  { who: "User / administrator", asks: "How do I use it, step by step?", icon: "user", keys: ["user_manual"] },
];
/** For each kind of reader, the pages that answer the usual questions. Only pages that exist. */
function Start({ site, root }: { site: Site; root: string }) {
  const cards = READERS.map((r) => ({ ...r, links: r.keys.flatMap((k) => site.features.flatMap((f) => f.documents.filter((d) => d.key === k).map((d) => ({ f, d })))).slice(0, 4) })).filter((r) => r.links.length);
  if (!cards.length) return null;
  return (
    <>
      <h2>Where to start</h2>
      <p className="site__sub">Pick the description closest to you. Each card lists the pages that answer the questions that reader usually brings.</p>
      <ul className="site__cards site__cards--start">
        {cards.map((c) => (
          <li key={c.who}>
            <h3><SiteIcon name={c.icon} /> {c.who}</h3>
            <p className="site__sub">{c.asks}</p>
            {c.links.map(({ f, d }) => <a key={d.id} href={`${root}/${f.id}/${d.key}`}>{f.name}: {tabOf(d)} <SiteIcon name="arrow" size={14} /></a>)}
          </li>
        ))}
      </ul>
    </>
  );
}

function FeatureCards({ features, root }: { features: SiteFeature[]; root: string }) {
  return (
    <ul className="site__cards">
      {features.map((f) => (
        <li key={f.id}>
          <h3><span className="site__tile"><SiteIcon name={iconFor(f.name)} /></span><a href={`${root}/${f.id}`}>{f.name}</a></h3>
          {f.summary && <p>{f.summary}</p>}
          <p className="small muted">{plural(f.documents.length, "document")}, updated {day(f.updated_at)}</p>
        </li>
      ))}
    </ul>
  );
}

function AllFeatures({ site, root }: { site: Site; root: string }) {
  const [q, setQ] = useState("");
  const match = (n: string) => n.toLowerCase().includes(q.trim().toLowerCase());
  const shown = site.features.filter((f) => match(f.name));
  const empty = site.empty.filter((f) => match(f.name));
  return (
    <div className="site__pad">
      <h1>All features A–Z</h1>
      <input className="site__filter" type="search" aria-label="Filter features" placeholder="Filter by name" value={q} onChange={(e) => setQ(e.target.value)} />
      {shown.length > 0 ? (
        <div className="table-wrap"><table>
          <thead><tr><th>Feature</th><th>Documents</th><th>Quarter</th><th>Updated</th></tr></thead>
          <tbody>{shown.map((f) => (
            <tr key={f.id}><td><a href={`${root}/${f.id}`}>{f.name}</a></td>
              <td><span className="file-links">{f.documents.map((d) => <a key={d.key} href={`${root}/${f.id}/${d.key}`}>{d.title}</a>)}</span></td>
              <td className="nowrap">{f.releases.join(", ")}</td><td className="nowrap">{day(f.updated_at)}</td></tr>
          ))}</tbody></table></div>
      ) : <p className="muted">No feature with documents matches.</p>}
      {empty.length > 0 && <><h2>Not documented yet</h2><ul className="site__empty">{empty.map((f) => <li key={f.id}>{f.name}</li>)}</ul></>}
    </div>
  );
}

function Missing({ site, id, root, approved, manage }: { site: Site; id: string; root: string; approved: boolean; manage: boolean }) {
  const f = site.empty.find((x) => x.id === id);
  const part = findNode(menuOf(site), id).pop();
  if (f && part) {
    const ids = part.children.map((n) => n.id);
    return (
      <div className="site__pad">
        <h1>{f.name}</h1>
        <FeatureCards features={site.features.filter((x) => ids.includes(x.id))} root={root} />
        <Under nodes={part.children.filter((n) => !n.documents)} root={root} />
      </div>
    );
  }
  return (
    <div className="site__pad">
      <h1>{f?.name ?? "Page not found"}</h1>
      <p>{!f ? "This feature is not in this project, or it was removed." : approved ? "No approved document of this feature is shown here." : "No document of this feature is shown here."}{" "}
        {f && manage && <a href={`#ws-${site.project.id}/features/${id}`}>Create documents</a>}</p>
    </div>
  );
}

/* ---------------------------------------------------------------- one feature */

function FeaturePage({ site, f, doc: onSite, root, anchor, onShown }: { site: Site; f: SiteFeature; doc: SiteDoc; root: string; anchor: string | null; onShown: () => void }) {
  const source = useDocsSource();
  // every version of this document, to read an older or newer one and, with the right, to show it on the site
  const [versions, setVersions] = useState<{ all: ShownVersion[]; may: boolean } | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [showing, setShowing] = useState(false);
  useEffect(() => {
    if (!source.versions) return;
    let on = true;
    source.versions(site.project.id, f.id).then((v) => {
      const d = v.features.find((x) => x.id === f.id)?.documents.find((x) => x.key === onSite.key);
      if (on) setVersions(d ? { all: d.versions, may: v.may_change } : null);
    }).catch(() => undefined);
    return () => { on = false; };
  }, [site.project.id, f.id, onSite.key, onSite.id]);
  useEffect(() => setPicked(null), [onSite.key, onSite.id]);
  const other = versions?.all.find((v) => v.id === picked && v.id !== onSite.id && v.run_id);
  const doc: SiteDoc = other ? { ...onSite, id: other.id, run_id: other.run_id!, version: other.version, status: other.status, updated_at: other.created_at ?? onSite.updated_at } : onSite;
  async function showOnSite() {
    if (!other || !source.show) return;
    setShowing(true);
    try { await source.show(site.project.id, [other.id]); setPicked(null); onShown(); }
    catch (e) { setError((e as Error).message); } finally { setShowing(false); }
  }
  const [full, setFull] = useState<{ id: string; markdown: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [outline, setOutline] = useState<{ id: string; text: string; level: number }[]>([]);
  const body = useRef<HTMLDivElement>(null);
  const way = useMemo(() => findNode(menuOf(site), f.id), [site, f.id]);
  useEffect(() => {
    let on = true;
    setError(null);
    source.markdown(site.project.id, doc).then((markdown) => { if (on) setFull({ id: doc.id, markdown }); }).catch((e) => { if (on) setError((e as Error).message); });
    return () => { on = false; };
  }, [doc.run_id, doc.id, doc.diagrams]);
  // the page header shows the title already
  const markdown = useMemo(() => full?.markdown.replace(/^\s*# .*\n/, "") ?? "", [full]);
  const heading = full?.id === doc.id ? full.markdown.match(/^\s*# (.*)\n/)?.[1] : undefined;
  const shown = full?.id === doc.id;
  const base = `${root}/${f.id}/${doc.key}`;

  // headings get an address, and the outline is made from them
  useEffect(() => {
    if (!body.current || !shown) return setOutline([]);
    const used = new Map<string, number>();
    setOutline([...body.current.querySelectorAll<HTMLElement>("h2, h3")].map((h) => {
      const slug = anchorOf(h.textContent ?? "") || "section";
      const n = used.get(slug) ?? 0;
      used.set(slug, n + 1);
      h.id = n ? `${slug}-${n}` : slug;
      return { id: h.id, text: h.textContent ?? "", level: Number(h.tagName[1]) };
    }));
  }, [markdown, shown]);
  useEffect(() => {
    if (anchor && outline.length) document.getElementById(anchor)?.scrollIntoView({ block: "start" });
  }, [anchor, outline]);

  /** Links inside a document: sources stay on the page, other documents open here. */
  function follow(e: MouseEvent) {
    const a = (e.target as HTMLElement).closest("a");
    const href = a?.getAttribute("href");
    if (!a || !href) return;
    if (href.startsWith("#")) {
      e.preventDefault();
      document.getElementById(decodeURIComponent(href.slice(1)))?.scrollIntoView({ block: "center" });
    } else if (!/^[a-z]+:|^\//i.test(href)) {
      const path = new URL(href.split("#")[0], `http://x/${doc.path ?? ""}`).pathname.slice(1);
      const to = site.features.flatMap((x) => x.documents.map((d) => ({ x, d }))).filter(({ d }) => d.path === path)
        .sort((m) => (m.x.id === f.id ? -1 : 1))[0];
      e.preventDefault();
      if (to) window.location.hash = `${root.slice(1)}/${to.x.id}/${to.d.key}`;
    } else { a.target = "_blank"; a.rel = "noreferrer"; }
  }
  const diagrams = source.diagramBase(site.project.id, doc);
  const save = () => downloadHtml(`${anchorOf(`${f.name} ${doc.title} v${doc.version}`)}.html`, `${f.name}: ${doc.title}`, full!.markdown, diagrams).catch((e) => setError((e as Error).message));

  return (
    <>
      <header className="site__head">
        <nav aria-label="You are here" className="site__crumbs"><a href={root}>Home</a><i>›</i><a className="is-parent" href={`${root}/all`}>{f.category === "other" ? "Platform" : "Features"}</a><i>›</i>{way.slice(0, -1).map((n) => <span key={n.id}><a href={`${root}/${n.id}`}>{n.name}</a><i>›</i></span>)}<b>{f.name}</b></nav>
        <div className="site__title">
          <span className="site__round"><SiteIcon name={iconFor(f.name)} size={30} /></span>
          <div>
            <h1>{f.name}</h1>
            {f.summary && <p className="site__summary">{f.summary}</p>}
            <Under nodes={way[way.length - 1]?.children ?? []} root={root} />
            <ul className="site__chips">
              <li><SiteIcon name="layers" size={14} />{f.category === "other" ? "Platform" : "Features"}</li>
              <li><SiteIcon name="page" size={14} />{plural(f.documents.length, "Document")}</li>
              <li><SiteIcon name="calendar" size={14} />Last Updated: {day(f.updated_at)}</li>
              {f.releases.length > 0 && <li><SiteIcon name="flow" size={14} />{f.releases.join(", ")}</li>}
            </ul>
          </div>
        </div>
        <nav className="site__tabs" aria-label="Documents of this feature">
          {f.documents.map((d) => <a key={d.key} href={`${root}/${f.id}/${d.key}`} aria-current={d.key === doc.key ? "page" : undefined}>{tabOf(d)}</a>)}
        </nav>
      </header>
      <div className="site__body">
        <article>
          <h2 className="site__doctitle">{heading ?? `${f.name} – ${doc.title}`}</h2>
          <p className="site__platform">{site.project.platform} Platform</p>
          <p className="site__meta small muted">
            {versions && versions.all.length > 0 ? <label className="site__version">
              <span>Version</span>
              <select value={doc.id} onChange={(e) => setPicked(e.target.value)}>
                {versions.all.map((v) => <option key={v.id} value={v.id}>v{v.version} · {STATUS_TEXT[v.status].toLowerCase()}{v.created_at ? ` · ${day(v.created_at)}` : ""}{v.id === onSite.id ? " (on the site)" : ""}</option>)}
              </select>
            </label>
              : <span>Version {doc.version}, {source.markdownUrl && <><span className={`status--doc-${doc.status}`}>{STATUS_TEXT[doc.status].toLowerCase()}</span>, </>}{day(doc.updated_at)}</span>}
            <span className="cta-row">
            <button type="button" className="cta-pill" disabled={!shown} onClick={save} aria-label="Download HTML"><CtaLabel icon="download" text="HTML" /></button>
            {shown && <FullViewButton label="Open in side panel" title={heading ?? `${f.name} – ${doc.title}`}>{() => <MarkdownView markdown={markdown} diagramBase={diagrams} />}</FullViewButton>}
            {source.markdownUrl && <a className="cta-pill" href={source.markdownUrl(doc)} download aria-label="Download Markdown"><CtaLabel icon="download" text="Markdown" /></a>}
            </span>
          </p>
          {outline.length > 3 && (
            <details className="site__outline">
              <summary>On this page</summary>
              <ul>{outline.filter((h) => h.level === 2).map((h) => <li key={h.id}><a href={`${base}/${encodeURIComponent(h.id)}`}>{h.text}</a></li>)}</ul>
            </details>
          )}
          {other && <div className="notice notice--info site__other" role="status">You are reading version {other.version}. The site shows version {onSite.version}.{" "}
            {versions?.may && <button type="button" className="primary" disabled={showing} onClick={() => void showOnSite()}>{showing ? "Showing…" : `Show version ${other.version} on the site`}</button>}{" "}
            <button type="button" className="link" onClick={() => setPicked(null)}>Back to version {onSite.version}</button></div>}
          {error && <div className="notice notice--error" role="alert">{error}</div>}
          {shown && FROM_REQUIREMENTS.includes(doc.code) && <DiscussionLog runId={doc.run_id} />}
          {shown ? <div ref={body} onClick={follow}><MarkdownView markdown={markdown} diagramBase={diagrams} /></div> : !error && <p className="muted">Loading…</p>}
        </article>
      </div>
    </>
  );
}

/* ---------------------------------------------------------------- search */

function Search({ site, approved, root }: { site: Site; approved: boolean; root: string }) {
  const source = useDocsSource();
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [found, setFound] = useState<{ q: string; hits: SiteHit[] }>({ q: "", hits: [] });
  const input = useRef<HTMLInputElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const term = q.trim();
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); input.current?.focus(); input.current?.select(); }
    };
    const out = (e: globalThis.MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("keydown", key);
    document.addEventListener("mousedown", out);
    return () => { document.removeEventListener("keydown", key); document.removeEventListener("mousedown", out); };
  }, []);
  useEffect(() => {
    if (term.length < 2) return;
    let on = true;
    const t = window.setTimeout(() => source.search(site.project.id, term, approved).then((hits) => { if (on) setFound({ q: term, hits }); }).catch(() => undefined), 200);
    return () => { on = false; window.clearTimeout(t); };
  }, [term, approved, site]);
  const words = terms(term);
  const names = site.features.filter((f) => { const n = f.name.toLowerCase(); return words.length > 0 && words.filter((w) => has(w, n)).length >= Math.max(1, need(words) - 1); }).slice(0, 5);
  const hits = found.hits.flatMap((h) => {
    const f = site.features.find((x) => x.id === h.feature_id);
    const d = f?.documents.find((x) => x.key === h.key);
    return f && d ? [{ ...h, f, d }] : [];
  });
  const pick = () => { setOpen(false); input.current?.blur(); };
  return (
    <div className="site__search" ref={box} role="search" onKeyDown={(e) => { if (e.key === "Escape") pick(); }}
      onBlur={(e) => { if (e.relatedTarget && !box.current?.contains(e.relatedTarget as Node)) setOpen(false); }}>
      <SiteIcon name="search" size={16} />
      <kbd>Ctrl K</kbd>
      <input ref={input} type="search" aria-label="Search the documentation" placeholder="Search features, sections, terms…" value={q} onFocus={() => setOpen(true)}
        onChange={(e) => { setQ(e.target.value); setOpen(true); }}
        onKeyDown={(e) => { if (e.key === "Enter") { const a = box.current?.querySelector<HTMLAnchorElement>("a"); if (a) { a.click(); } } }} />
      {open && term.length > 1 && (
        <div className="site__hits">
          <ul onClick={(e) => { if ((e.target as HTMLElement).closest("a")) pick(); }}>
            {names.map((f) => <li key={f.id}><a href={`${root}/${f.id}`}><strong>{f.name}</strong><span className="small muted">{plural(f.documents.length, "document")}</span></a></li>)}
            {hits.map((h, i) => (
              <li key={i}><a href={`${root}/${h.f.id}/${h.d.key}${h.heading ? `/${encodeURIComponent(anchorOf(h.heading))}` : ""}`}>
                <strong>{h.heading ?? h.d.title}</strong><span className="small muted">{h.f.name}, {h.d.title}</span>{h.text && <span className="small">{h.text}</span>}</a></li>
            ))}
          </ul>
          <p className="small muted" role="status">{found.q !== term ? "Searching…" : !names.length && !hits.length ? `Nothing found for "${term}".` : ""}</p>
        </div>
      )}
    </div>
  );
}
