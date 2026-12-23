/** Light, dark, or as the computer is set. Kept in this browser; index.html applies it before the page is drawn. */
export type ThemeMode = "system" | "light" | "dark";
const KEY = "docgen.theme";

export function themeMode(): ThemeMode {
  try { const t = localStorage.getItem(KEY); return t === "light" || t === "dark" ? t : "system"; } catch { return "system"; }
}

export function setThemeMode(mode: ThemeMode) {
  try { if (mode === "system") localStorage.removeItem(KEY); else localStorage.setItem(KEY, mode); } catch { /* storage blocked: this page only */ }
  if (mode === "system") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = mode;
}
