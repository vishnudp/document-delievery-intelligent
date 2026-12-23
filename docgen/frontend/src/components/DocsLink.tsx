import type { ReactNode } from "react";

/** The docs site has a menu of its own, so it opens beside the app: the page somebody works on stays open. */
export const openDocs = (project: string) => { window.open(`#ws-${project}/docs`, "_blank", "noopener"); };

export function DocsLink({ to, className, children }: { to: string; className?: string; children: ReactNode }) {
  return <a className={className} href={to} target="_blank" rel="noreferrer" title="Opens in a new window">{children}<span aria-hidden="true"> ↗</span><span className="sr-only"> (opens in a new window)</span></a>;
}
