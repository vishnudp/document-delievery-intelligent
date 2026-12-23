import { useEffect, useState, type ComponentType } from "react";
import { currentUser, request } from "../../api";
import { download, useAct } from "../common";

/*
 * Release intelligence additions of DevOps and release (backend/app/delivery/intel/devops_release.py), shown under the insight they belong to:
 *   - release_dossier: download the rule-based release notes (Markdown) of a chosen release and target environment;
 *   - feature_flags: where the flags come from (the LaunchDarkly connector, read only) and how they are judged.
 * Nothing here switches a flag, approves a release or deploys.
 */

type Props = { ws: string; can: Set<string>; onChanged: () => void };
type Option = { value: string; label: string };
type Dossier = { scope: { release_id?: string; environment?: string }; options: { release_id?: Option[]; environment?: Option[] } };

const base = (ws: string) => `/api/projects/${ws}/delivery`;
const fileName = (label: string) => `release-notes-${label.toLowerCase().replace(/[^a-z0-9_.-]+/g, "-").replace(/^-+|-+$/g, "") || "release"}.md`;

function ReleaseNotes({ ws }: Props) {
  const [releases, setReleases] = useState<Option[]>([]);
  const [envs, setEnvs] = useState<Option[]>([]);
  const [release, setRelease] = useState("");
  const [env, setEnv] = useState("");
  const { act, banner, busy } = useAct();

  useEffect(() => {
    let live = true;
    void act(() => request<Dossier>(`${base(ws)}/insights/release_dossier`)).then((r) => {
      if (!r || !live) return;
      setReleases(r.options.release_id ?? []);
      setEnvs(r.options.environment ?? []);
      setRelease(r.scope.release_id ?? r.options.release_id?.[0]?.value ?? "");
      setEnv(r.scope.environment ?? "");
    });
    return () => { live = false; };
  }, [ws]); // eslint-disable-line react-hooks/exhaustive-deps

  const label = releases.find((r) => r.value === release)?.label.replace(/ \(running\)$/, "") ?? "release";
  const get = () => act(() => download(`${base(ws)}/releases/${encodeURIComponent(release)}/notes.md${env ? `?environment=${encodeURIComponent(env)}` : ""}`,
    fileName(label), currentUser()), "Saved the release notes.");

  return (
    <section className="ins-records">
      <h3>Release notes</h3>
      <p className="muted small">Written by rules from the records, not by a model: new features (stories done), fixes (bugs done), improvements,
        known issues (open bugs), API changes when the Documentation Pipeline found any, feature flags, deployment and rollback (the last good
        version), and the number of contributors. Approving a release and deploying stay with people and the pipeline.</p>
      {banner}
      <div className="ins-controls">
        <label>Release
          <select value={release} disabled={busy || !releases.length} onChange={(e) => setRelease(e.target.value)}>
            {releases.length ? releases.map((r) => <option key={r.value} value={r.value}>{r.label}</option>) : <option value="">No release yet</option>}
          </select>
        </label>
        <label>Target environment
          <select value={env} disabled={busy} onChange={(e) => setEnv(e.target.value)}>
            {env && !envs.some((o) => o.value === env) && <option value={env}>{env}</option>}
            {envs.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </label>
        <button type="button" className="btn btn--ghost" disabled={busy || !release} onClick={() => void get()}>Download release notes</button>
      </div>
    </section>
  );
}

function FlagSources(_: Props) {
  return (
    <section className="ins-records">
      <h3>Where the flags come from</h3>
      <p className="muted small">The LaunchDarkly connector (Import → Connectors → LaunchDarkly) reads the flags of one LaunchDarkly project with the
        server's token (Reader role): their state in each environment, the share of users on the new variation, and when each last changed.
        The platform only reads: it never switches, creates or archives a flag.</p>
      <ul className="small">
        <li><strong>project_key</strong>: the LaunchDarkly project, e.g. <code>default</code>.</li>
        <li><strong>environments</strong> (optional): <code>environment here=LaunchDarkly key</code> pairs, e.g. <code>production=prod, staging=stg</code>.
          Without them, an environment keeps its key, or becomes the one environment here of the same kind (development → dev).</li>
        <li>Stories are found in a flag's key, name, description or tags, e.g. <code>ddmd-12-new-checkout</code> names DDMD-12.</li>
        <li>A flag gone from LaunchDarkly is kept, switched off and marked <code>removed-upstream</code>; nothing is deleted.</li>
        <li>Stale: temporary and on at 100% in production, or off everywhere, for longer than the setting <code>flags.stale_days</code> (30 days).</li>
      </ul>
    </section>
  );
}

export const EXTRAS: Record<string, ComponentType<Props>> = { release_dossier: ReleaseNotes, feature_flags: FlagSources };
