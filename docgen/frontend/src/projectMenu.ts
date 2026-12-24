import type { Workspace } from "./types";

/** An item of the menu of a project (backend/app/domain/project_menu.py). An administrator of the organisation can switch each one off. */
export type MenuKey = "pipeline" | "library" | "docs" | "gap" | "manual" | "continuous" | "requirements" | "delivery" | "settings";
export const MENU_TITLE: Record<MenuKey, string> = { pipeline: "Pipeline", library: "Features and documents", docs: "Docs site", gap: "GAP analysis", manual: "User Manual and Gap Analysis with Playwright", continuous: "Continuous documentation", requirements: "Requirement Intelligence", delivery: "Delivery", settings: "Settings" };
export const offers = (p: Pick<Workspace, "menu_off"> | null | undefined, key: MenuKey) => !p?.menu_off?.includes(key);
/** Is this tab of Delivery Intelligence shown in the project? Organisation → Menu → Delivery tabs hides tabs one by one; Overview and Settings always stay. */
export const showsTab = (p: Pick<Workspace, "menu_off"> | null | undefined, tab: string) => tab === "overview" || tab === "settings" || !p?.menu_off?.includes(`delivery.${tab}`);
/** Where a project opens. */
/** Where a project opens in the Documentation Pipeline. Delivery Intelligence is a part of its own. */
export const firstPage = (p: Workspace | undefined, works: boolean): "pipeline" | "library" | "settings" | "docs" =>
  (works ? (["pipeline", "library", "settings", "docs"] as const).find((k) => offers(p, k)) : undefined) ?? "docs";
/** A plain click follows the link inside the app; Ctrl, Cmd or the middle button open its address in a new tab. */
export const inApp = (go: () => void) => (e: { button: number; metaKey: boolean; ctrlKey: boolean; shiftKey: boolean; altKey: boolean; preventDefault: () => void }) => {
  if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  go();
};
