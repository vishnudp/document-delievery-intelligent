import { useEffect, useRef, useState } from "react";
import { setThemeMode, themeMode, type ThemeMode } from "../themeMode";
import "./themeFab.css";

const MODES: [ThemeMode, string][] = [["light", "Light"], ["dark", "Dark"], ["system", "As the computer"]];

/** Light, dark, or as the computer is set. `bar`: an icon in the top bar of the app; otherwise a floating button on the right edge of the public pages. */
export function ThemeFab({ bar = false }: { bar?: boolean }) {
  const [mode, setMode] = useState<ThemeMode>(themeMode);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  const dark = mode === "dark" || (mode === "system" && window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  const choose = (m: ThemeMode) => { setThemeMode(m); setMode(m); setOpen(false); };
  return (
    <div className={bar ? "theme-fab theme-fab--bar" : "theme-fab"} ref={box}>
      {open && <div className="theme-fab__menu" role="menu" aria-label="Theme">
        {MODES.map(([m, t]) => <button key={m} type="button" role="menuitemradio" aria-checked={mode === m} className={`theme-fab__item theme-fab__item--${m}`} onClick={() => choose(m)}>{t}</button>)}
      </div>}
      <button type="button" className={`theme-fab__btn ${dark ? "theme-fab__btn--dark" : ""}`} aria-label="Change the theme" aria-expanded={open} title="Theme" onClick={() => setOpen(!open)} />
    </div>
  );
}
