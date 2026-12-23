/** The line icons of the docs site. */
const PATHS = {
  home: "M3 11l9-7 9 7M5 10v10h14V10M10 20v-6h4v6",
  layers: "M12 3l9 5-9 5-9-5zM3 13l9 5 9-5",
  tree: "M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4M6 16v-4h12v4",
  page: "M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h4",
  book: "M5 4h14v16H5zM8 8h8M8 12h8M8 16h5",
  grid: "M3.5 3.5h7v7h-7zM13.5 3.5h7v7h-7zM3.5 13.5h7v7h-7zM13.5 13.5h7v7h-7z",
  calendar: "M3.5 5h17v15.5h-17zM3.5 10h17M8 3v4M16 3v4",
  down: "M6 9l6 6 6-6",
  right: "M9 6l6 6-6 6",
  arrow: "M5 12h14M13 6l6 6-6 6",
  out: "M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5",
  search: "M11 4.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13M16 16l4.5 4.5",
  menu: "M4 6h16M4 12h16M4 18h16",
  user: "M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8M4.5 20c0-4 3.4-6 7.5-6s7.5 2 7.5 6",
  flow: "M5 7h9a4 4 0 0 1 0 8H8M11 12l-3 3 3 3",
  check: "M5 4h14v16H5zM8.5 12l2.5 2.5 4.5-5",
  chat: "M21 12a8 8 0 0 1-11.5 7.2L4 20l1-4.4A8 8 0 1 1 21 12z",
  chart: "M4 20V4M4 20h16M8.5 16v-5M13 16V8M17.5 16v-3",
} as const;
export type SiteIconName = keyof typeof PATHS;

export function SiteIcon({ name, size = 18 }: { name: SiteIconName; size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d={PATHS[name]} /></svg>;
}

const WORDS: [RegExp, SiteIconName][] = [
  [/architect|hierarch|organi[sz]ation/i, "tree"], [/overview|platform|pipeline|hub/i, "layers"], [/monitor|analytic|report|dashboard|telemetry/i, "chart"], [/glossary|api/i, "book"],
  [/assess|test|quiz|survey/i, "check"], [/chat|discuss|tutor|bot/i, "chat"], [/event|plan|calendar/i, "calendar"], [/regist|profile|user|login|role/i, "user"], [/workflow|path/i, "flow"],
];
/** An icon that fits the name of a feature; a page when none does. */
export const iconFor = (name: string): SiteIconName => WORDS.find(([w]) => w.test(name))?.[1] ?? "page";
