import { createContext, useContext, type ComponentType } from "react";
import type { Site, SiteDoc, SiteHit, SiteVersions } from "./types";

/**
 * Where the docs site reads from: the app (docsSourceApp.ts) or the files of the public site (docs-main.tsx).
 * The public build must not contain the app, so nothing here and in DocsSite.tsx imports the API.
 */
export interface DocsSource {
  /** Address of the page that lists all sites, and of one site. */
  list: string;
  root: (projectId: string) => string;
  site: (projectId: string, approved: boolean) => Promise<Site>;
  search: (projectId: string, q: string, approved: boolean) => Promise<SiteHit[]>;
  markdown: (projectId: string, doc: SiteDoc) => Promise<string>;
  diagramBase: (projectId: string, doc: SiteDoc) => string;
  overview: () => Promise<Record<string, { documents: number; latest_at: string | null }>>;
  /** Only in the app. */
  markdownUrl?: (doc: SiteDoc) => string;
  /** Only in the app: every version of the documents of a feature, and showing one on the site. */
  versions?: (projectId: string, featureId: string) => Promise<SiteVersions>;
  show?: (projectId: string, versionIds: string[]) => Promise<unknown>;
  Arrange?: ComponentType<{ projectId: string; onClose: () => void; onSaved: () => Promise<void> }>;
}

export const DocsSourceContext = createContext<DocsSource | null>(null);
export const useDocsSource = () => useContext(DocsSourceContext)!;
