import React, { useEffect, useState } from "react";
import ReactDOM from "react-dom/client";
import { DocsSite, type DocsRoute } from "./DocsSite";
import { Guide } from "./Guide";
import { DocsSourceContext, type DocsSource } from "./docsSource";
import { searchSections, type Section } from "./publicSearch";
import type { Site } from "./types";
import "./styles.css";
import { ThemeFab } from "./components/ThemeFab";

/** The public documentation site of one project. It reads files that the app wrote (backend/app/domain/public_site.py); there is no server behind it.
 * Other projects have their own addresses, and nothing here names them. */
async function file<T>(path: string): Promise<T> {
  const r = await fetch(`data/${path}`, { cache: "no-cache" });
  if (!r.ok) throw new Error(r.status === 404 ? "This page is no longer published." : `The page could not be loaded (${r.status}).`);
  return r.json() as Promise<T>;
}
let sections: Promise<Section[]> | null = null;

const source: DocsSource = {
  list: "#/",
  root: () => "#",
  site: () => file("site.json"),
  search: async (_, q) => searchSections(await (sections ??= file<Section[]>("search.json")), q),
  markdown: async (_, d) => (await file<{ markdown: string }>(`docs/${d.id}.json`)).markdown,
  diagramBase: () => "data/diagrams/",
  overview: async () => ({}),
};

function read(): DocsRoute {
  const [feature, key, anchor] = window.location.hash.replace(/^#\/?/, "").split("/");
  return { feature: feature || null, key: key || null, anchor: anchor ? decodeURIComponent(anchor) : null };
}

// beside the app, under /public/, people can also go there to log in
const inApp = window.location.pathname.startsWith("/public/");
const links = inApp ? <a href="/#login">Log in</a> : null;

/** The top of How to use. */
function Bar() {
  const [org, setOrg] = useState<Site["organisation"]>();
  useEffect(() => { source.site("", true).then((s) => setOrg(s.organisation)).catch(() => undefined); }, []);
  return (
    <header className="topbar">
      <div className="brand">{org?.logo ? <img className="brand__logo" src={org.logo} alt={org.name} /> : <span className="brand__mark" aria-hidden="true" />}<span>Documentation</span></div>
      <nav className="topnav" aria-label="Main">
        <a href="#/">Docs site</a>
        {links}
      </nav>
    </header>
  );
}

function Public() {
  const [at, setAt] = useState(read);
  useEffect(() => {
    const follow = () => setAt(read());
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);
  if (at.feature === "guide") return <><Bar /><Guide /><ThemeFab /></>;
  return <><DocsSite projectId="" projects={[]} route={at} manage={false} isPublic account={links} /><ThemeFab /></>;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode><DocsSourceContext.Provider value={source}><Public /></DocsSourceContext.Provider></React.StrictMode>,
);
