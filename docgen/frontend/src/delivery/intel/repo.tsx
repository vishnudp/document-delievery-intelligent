import type { ComponentType } from "react";

/** Explanations shown under the repository insights (backend/app/delivery/intel/eng_repo.py). Key: the insight key. */

type Props = { ws: string; can: Set<string>; onChanged: () => void };

function RepositorySources(_: Props) {
  return (
    <section className="ins-records">
      <h3>Where the code evidence comes from</h3>
      <p className="muted small">Import → Connectors, all read only:</p>
      <ul className="muted small">
        <li><b>GitHub code</b>: pull requests (reviews, checks, changed files), commits and branches of a repository (<i>branches</i> = no leaves branches out).</li>
        <li><b>GitLab code</b>: merge requests (approvals, changed files, pipeline status), commits and branches of a project.</li>
        <li><b>Bitbucket code</b>: pull requests (approvals, changed files, build status), commits and branches of a repository.</li>
        <li><b>SonarQube pull requests</b>: the quality gate of each pull request, matched by number and branch.</li>
      </ul>
      <p className="muted small">A story is linked when its key (DDMD-12) is in a branch name, a pull request title or a commit message. Nothing
        here changes Jira or the code hosts: status suggestions go to Decisions, and merging stays a developer's decision.</p>
    </section>
  );
}

export const EXTRAS: Record<string, ComponentType<Props>> = { repository_intelligence: RepositorySources, code_quality_gate: RepositorySources };
