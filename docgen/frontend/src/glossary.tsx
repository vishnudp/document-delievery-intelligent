import type { ReactNode } from "react";
import "./homeExtras.css";

/**
 * The words of the platform, in one place: the hover help (<Term>) and the Glossary help page both come from here, so they never differ.
 * A new word is one entry. `part`: where it is used most.
 */
export const GLOSSARY: Record<string, { term: string; part: string; text: string }> = {
  project: { term: "Project", part: "All parts", text: "One product or engagement. It holds its runs, plan, work, people, documents and decisions; all three parts work on the same projects." },
  run: { term: "Run", part: "Requirement Intelligence, Documentation Pipeline", text: "One pass through the steps that turns sources (Jira, Confluence, files, code) into approved documents. A project can have many runs." },
  stage: { term: "Stage", part: "Requirement Intelligence, Documentation Pipeline", text: "A group of steps of a run with one purpose, such as Gather the sources or Approve the requirements. Click a stage in the step list to open or close it." },
  step: { term: "Step", part: "Requirement Intelligence, Documentation Pipeline", text: "One piece of work in a run: done by a local model, by a fixed rule, or by a person. A step is waiting, running, waiting for a person, done, failed or out of date." },
  gate: { term: "Approval gate", part: "Requirement Intelligence, Documentation Pipeline", text: "A step that waits for a person with the right role to approve before the run goes on. Nothing is published without passing its gate." },
  stale: { term: "Stale (out of date)", part: "Requirement Intelligence, Documentation Pipeline", text: "A step whose input changed after it was done. It is run again before the run is finished; nothing is lost." },
  period: { term: "Period", part: "Delivery Intelligence", text: "A quarter, sprint, release, milestone or phase of a project. Sprints sit in a quarter. Home shows progress, effort and risk per period." },
  running: { term: "Running", part: "Delivery Intelligence", text: "The period that has begun and not ended today. Home and the Plan page open it first." },
  estimate: { term: "Estimate", part: "Delivery Intelligence", text: "The hours planned for a work item. Effort above it is shown in red, and the reason is recorded on the Plan page (Estimation, Deviation report)." },
  blocker: { term: "Blocker", part: "Delivery Intelligence", text: "A work item or dependency that stops other work. Home counts blockers and at-risk items per project, quarter and sprint." },
  decision: { term: "Decision", part: "Delivery Intelligence", text: "A change the platform proposes or someone asks for, such as a scope change, an import or a release approval. It waits until a person with the right role approves or rejects it; the person who proposed it cannot approve it." },
  recommendation: { term: "Recommendation", part: "Delivery Intelligence", text: "A decision the platform suggests from the records, by fixed rules. It changes nothing until a person approves it." },
  proposal: { term: "Documentation update proposal", part: "Documentation Pipeline", text: "When a change (a pull request, a ticket) touches documented behaviour, the platform proposes which documents to update. A person who may publish approves it; then an update run starts." },
  waiting: { term: "Waiting for me", part: "Home", text: "Everything across the three parts that waits for an approval you may give: run steps at a gate, Delivery decisions and documentation update proposals, the oldest first." },
  role: { term: "Role", part: "All parts", text: "What a person may do in a project, such as approve requirements, approve releases or publish. Approvals only go to people whose role allows them." },
  local: { term: "Local model", part: "All parts", text: "The language model runs on this organisation's own machine (Ollama). No text is sent to an online model." },
  publish: { term: "Publish", part: "Documentation Pipeline", text: "Make approved documents readable on the docs site, and on the public site when the project allows it. Publishing needs its own permission." },
};

/** A word with hover help: a dotted underline, the meaning as a tooltip, and a link to the glossary for the whole list. */
export function Term({ k, children }: { k: keyof typeof GLOSSARY | string; children?: ReactNode }) {
  const g = GLOSSARY[k];
  if (!g) return <>{children}</>;
  return <abbr className="term" title={`${g.term}: ${g.text}`} tabIndex={0}>{children ?? g.term}</abbr>;
}

/** The glossary as markdown, sorted by term, for the help page. */
export const glossaryText = () => [
  "# Glossary",
  "",
  "The words used across Requirement Intelligence, Delivery Intelligence and the Documentation Pipeline. Words with a dotted underline in the app show the same meaning when you point at them.",
  "",
  "| Word | Where | What it means |",
  "|---|---|---|",
  ...Object.values(GLOSSARY).sort((a, b) => a.term.localeCompare(b.term)).map((g) => `| **${g.term}** | ${g.part} | ${g.text} |`),
  "",
].join("\n");
