import { useEffect, useState, type MouseEvent } from "react";
import "./mobileNav.css";

/** One entry of the page's menu. The same list is drawn at the top on a wide screen and at the bottom of a phone. */
export interface NavItem {
  key: string;
  label: string;
  icon: string;
  href: string;
  here: boolean;
  onClick?: (e: MouseEvent<HTMLAnchorElement>) => void;
  badge?: number;
  external?: boolean;
}

// 24×24 outline paths, drawn with currentColor
const P: Record<string, string> = {
  home: "M3 11l9-7 9 7v9a1 1 0 01-1 1h-5v-6H9v6H4a1 1 0 01-1-1z",
  projects: "M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z",
  organisation: "M4 21V5a1 1 0 011-1h9a1 1 0 011 1v16M15 9h4a1 1 0 011 1v11M8 8h3M8 12h3M8 16h3M3 21h18",
  organisations: "M4 21V5a1 1 0 011-1h9a1 1 0 011 1v16M15 9h4a1 1 0 011 1v11M8 8h3M8 12h3M8 16h3M3 21h18",
  overview: "M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z",
  plan: "M4 5h16v15H4zM4 9h16M9 3v4M15 3v4",
  work: "M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01",
  team: "M9 11a3 3 0 100-6 3 3 0 000 6zM3 20a6 6 0 0112 0M16 11a3 3 0 100-6M21 20a6 6 0 00-4-5.6",
  import: "M12 3v12M7 10l5 5 5-5M4 19h16",
  quality: "M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6zM9 12l2 2 4-4",
  meetings: "M4 5h16v11H8l-4 4z",
  reports: "M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h5",
  finance: "M12 3v18M16 7H10a3 3 0 000 6h4a3 3 0 010 6H7",
  decisions: "M5 12l4 4L19 6",
  workflows: "M6 3v6M6 15v6M3 6h6M15 3h6v6h-6zM15 15h6v6h-6zM9 18h6M6 9v6",
  settings: "M12 15a3 3 0 100-6 3 3 0 000 6zM19.4 13a7.5 7.5 0 000-2l2-1.5-2-3.5-2.4 1a7.6 7.6 0 00-1.7-1L15 3h-4l-.4 3a7.6 7.6 0 00-1.7 1l-2.4-1-2 3.5 2 1.5a7.5 7.5 0 000 2l-2 1.5 2 3.5 2.4-1a7.6 7.6 0 001.7 1l.4 3h4l.4-3a7.6 7.6 0 001.7-1l2.4 1 2-3.5z",
  help: "M12 21a9 9 0 100-18 9 9 0 000 18zM9.5 9a2.5 2.5 0 114 2c-.9.6-1.5 1.1-1.5 2.5M12 17h.01",
  pipeline: "M5 6a2 2 0 100-.01M5 8v8M5 18a2 2 0 100-.01M19 12a2 2 0 100-.01M7 6h6a4 4 0 014 4v0M7 18h6a4 4 0 004-4",
  library: "M4 4h5v16H4zM10 4h5v16h-5zM16 5l4 1-3 14-4-1z",
  docs: "M6 3h9l4 4v14H6zM14 3v5h5",
  admins: "M12 11a4 4 0 100-8 4 4 0 000 8zM4 21a8 8 0 0116 0",
  models: "M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3M6 6h12v12H6zM10 10h4v4h-4z",
  delivery: "M4 19V9M10 19V5M16 19v-7M22 19H2",
  requirements: "M9 6h11M9 12h11M9 18h11M3.5 6l1.2 1.2L7 5M3.5 12l1.2 1.2L7 11M3.5 18l1.2 1.2L7 17",
  more: "M5 12h.01M12 12h.01M19 12h.01",
  close: "M6 6l12 12M18 6L6 18",
};

export function Icon({ name }: { name: string }) {
  return <svg className="mnav__icon" viewBox="0 0 24 24" aria-hidden="true"><path d={P[name] ?? P.docs} /></svg>;
}

const SHOWN = 4;

/**
 * The menu at the bottom of a phone, as in a mobile app: the first four entries (the current one always among them) and More,
 * which opens a sheet with every entry and the switch between the parts of the platform. Hidden on wider screens (mobileNav.css).
 */
export function MobileNav({ items, parts, label }: { items: NavItem[]; parts: NavItem[]; label: string }) {
  const [open, setOpen] = useState(false);
  const all = items.length <= SHOWN + 1 && !parts.length;
  let first = all ? items : items.slice(0, SHOWN);
  const current = items.find((i) => i.here);
  if (!all && current && !first.includes(current)) first = [...first.slice(0, SHOWN - 1), current];
  const extra = all ? [] : items.filter((i) => !first.includes(i));
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [open]);
  useEffect(() => { document.body.classList.add("has-mnav"); return () => document.body.classList.remove("has-mnav"); }, []);
  const link = (i: NavItem, cls: string) => (
    <a key={i.key} className={cls} href={i.href} aria-current={i.here ? "page" : undefined} target={i.external ? "_blank" : undefined} rel={i.external ? "noreferrer" : undefined}
      onClick={(e) => { setOpen(false); i.onClick?.(e); }}>
      <span className="mnav__glyph"><Icon name={i.icon} />{!!i.badge && <span className="mnav__badge">{i.badge}</span>}</span>
      <span className="mnav__label">{i.label}{i.external && <span aria-hidden="true"> ↗</span>}</span>
    </a>
  );
  const moreHere = extra.some((i) => i.here);
  return (
    <>
      <nav className="mnav" aria-label={`${label} menu`}>
        {first.map((i) => link(i, "mnav__item"))}
        {!all && <button type="button" className="mnav__item" aria-expanded={open} aria-haspopup="dialog" aria-current={moreHere ? "page" : undefined} onClick={() => setOpen(!open)}>
          <span className="mnav__glyph"><Icon name={open ? "close" : "more"} />{extra.some((i) => i.badge) && <span className="mnav__dot" />}</span><span className="mnav__label">More</span>
        </button>}
      </nav>
      {open && <>
        <div className="mnav__scrim" onClick={() => setOpen(false)} />
        <div className="mnav__sheet" role="dialog" aria-modal="true" aria-label="More">
          <div className="mnav__grip" aria-hidden="true" />
          {extra.length > 0 && <><h2 className="mnav__h">{label}</h2><div className="mnav__grid">{extra.map((i) => link(i, "mnav__tile"))}</div></>}
          {parts.length > 0 && <><h2 className="mnav__h">Parts of the platform</h2><div className="mnav__grid">{parts.map((i) => link(i, "mnav__tile"))}</div></>}
        </div>
      </>}
    </>
  );
}
