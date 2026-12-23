import { api } from "./api";
import { ArrangeMenu } from "./components/ArrangeMenu";
import type { DocsSource } from "./docsSource";

export const appSource: DocsSource = {
  list: "#docs",
  root: (id) => `#ws-${id}/docs`,
  site: api.site,
  search: async (id, q, approved) => (await api.searchSite(id, q, approved)).hits,
  markdown: async (_, d) => (await api.document(d.run_id, d.id)).markdown,
  diagramBase: (_, d) => `/api/runs/${d.run_id}/diagrams/`,
  overview: async () => (await api.projectOverview()).projects,
  markdownUrl: (d) => api.documentUrl(d.run_id, d.id),
  versions: (id, featureId) => api.siteVersions(id, featureId),
  show: (id, ids) => api.showVersions(id, ids),
  Arrange: ArrangeMenu,
};
