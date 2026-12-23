import type { ComponentType } from "react";

/*
 * Shown under the insight engineering_productivity (backend/app/delivery/intel/eng_productivity.py): the principle it keeps, and the
 * records each figure is counted from. It records nothing itself. Key: the insight key.
 */

type Props = { ws: string; can: Set<string>; onChanged: () => void };

const FEEDS: [string, string][] = [
  ["Development cycle time", "branches, commits and pull requests naming a story (Code intelligence) and stories done"],
  ["PR cycle time and review delays", "pull requests: opened, first review and merge times; the agreed wait is the setting code.review_sla_hours"],
  ["Rework", "review rounds asking for changes, and the files each merged pull request changed (when the Git host gives them)"],
  ["Development vs QA effort", "hours logged, by the role of each person on the team list (totals only)"],
  ["Build failure rate", "builds from the CI/CD connectors or uploads, counted as CI/CD intelligence counts them"],
  ["Defect introduction", "bugs created, stories done, and production incidents linked to bugs"],
  ["Technical debt trend", "debt items opened and closed, and SonarQube figures over time"],
];

function Principle(_: Props) {
  return (
    <section className="ins-records">
      <h3>Process, not people</h3>
      <p className="small"><strong>These figures describe the engineering process. They are not a measure of any one person, and are not broken
        down by person.</strong> They are shown by week, repository, service and team (a team only when it has at least 3 people), never as a
        ranking of developers by commits or lines of code. Use them to find where work waits or comes back, and change the process there.</p>
      <p className="muted small">What feeds each figure:</p>
      <ul className="small">{FEEDS.map(([k, v]) => <li key={k}><strong>{k}</strong>: {v}.</li>)}</ul>
    </section>
  );
}

export const EXTRAS: Record<string, ComponentType<Props>> = { engineering_productivity: Principle };
