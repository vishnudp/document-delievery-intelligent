/**
 * The parts of the platform, in one place: their names, their first page (a listing with a create button) and their own help.
 * A new part is one entry here; the switch at the top, the title of the page, the Help link and the help centre follow from it.
 */
export type SectionKey = "requirements" | "delivery" | "docs" | "assistant" | "platform";
/** A help page of the app (its address is #<page>). */
export type HelpPage = "delivery-guide" | "delivery-about" | "guide" | "about" | "assistant-guide" | "assistant-about" | "overview" | "agile-cycle" | "glossary" | "demo" | "agents" | "api-reference" | "mcp" | "deployment";

export interface Section {
  key: SectionKey;
  title: string;
  /** One line for the help centre. */
  blurb: string;
  /** Shown in the switch at the top: a part people work in. The assistant and the platform only have help. */
  switchable: boolean;
  /** Its place in the agile life cycle of a project; both parts work on the same projects. */
  stage?: string;
  /** Its first page: a listing of its projects with a create button. */
  home?: "requirements-home" | "delivery-home" | "projects";
  help: { page: HelpPage; title: string; platformAdmin?: boolean }[];
}

/** In the order of the switch at the top, which is the order of the agile cycle: define the product, plan and deliver it, document what was built. */
export const SECTIONS: Section[] = [
  { key: "requirements", title: "Requirement Intelligence", switchable: true, home: "requirements-home", stage: "Define the product",
    blurb: "Business, product and functional requirements (BRD, PRD, FRS) from Jira, Confluence and files, approved before development, then turned into the backlog.",
    help: [{ page: "agile-cycle", title: "The complete cycle, step by step" }, { page: "guide", title: "How to use the steps (shared with the Documentation Pipeline)" }] },
  { key: "delivery", title: "Delivery Intelligence", switchable: true, home: "delivery-home", stage: "Plan and deliver",
    blurb: "Plans, estimates, work, quality, releases, meetings, reports and decisions of a project.",
    help: [{ page: "delivery-guide", title: "How to use Delivery Intelligence" }, { page: "delivery-about", title: "What it can do" }, { page: "agile-cycle", title: "The complete cycle, step by step" }] },
  { key: "docs", title: "Documentation Pipeline", switchable: true, home: "projects", stage: "Document what was built",
    blurb: "After development: SRS, HLD, LLD, API documentation and GAP analysis from Jira, Confluence and the code, approved and published.",
    help: [{ page: "guide", title: "How to use the Documentation Pipeline" }, { page: "about", title: "What it can do" }] },
  { key: "assistant", title: "Assistant", switchable: false,
    blurb: "Ask about your projects in plain words; answers come from the records your role may see.",
    help: [{ page: "assistant-guide", title: "How to use the Assistant" }, { page: "assistant-about", title: "What it can do" }] },
  { key: "platform", title: "Platform", switchable: false,
    blurb: "How the parts work together, the agents and models behind them, the API, and how the platform is installed and run.",
    help: [{ page: "overview", title: "Platform overview" }, { page: "agile-cycle", title: "Agile process intelligence: the complete cycle" }, { page: "glossary", title: "Glossary: the words of the platform" }, { page: "demo", title: "Demo walkthrough: requirement to production in 10 minutes" }, { page: "agents", title: "Agents: who does what" }, { page: "api-reference", title: "API reference" }, { page: "mcp", title: "MCP: use the agents elsewhere" }, { page: "deployment", title: "Deployment", platformAdmin: true }] },
];

export const section = (k: SectionKey) => SECTIONS.find((s) => s.key === k)!;
/** The part a help page belongs to: the part it was opened from when that part lists it (some pages, such as the agile cycle, are in several). */
export const sectionOfHelp = (page: string, prefer?: SectionKey): Section | undefined => {
  const has = (s: Section) => s.help.some((h) => h.page === page);
  const own = prefer ? SECTIONS.find((s) => s.key === prefer) : undefined;
  return own && has(own) ? own : SECTIONS.find((s) => s.key !== "requirements" && has(s)) ?? SECTIONS.find(has);
};
