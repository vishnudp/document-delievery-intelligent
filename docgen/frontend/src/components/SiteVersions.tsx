import { useEffect, useState } from "react";
import { api } from "../api";
import { STATUS_TEXT } from "../status";
import type { PublicSite, ShownVersion, SiteRule, SiteVersionsFeature, SiteVersions as Versions } from "../types";
import { useLoad } from "./useLoad";

const HIDDEN = "hidden";
const RULE: Record<string, string> = { chosen: "Only chosen versions", latest: "Newest version", approved: "Newest approved version", hidden: "Not in the docs site" };
const text = (v: ShownVersion) => `version ${v.version} (${STATUS_TEXT[v.status].toLowerCase()})`;

/** Which version of each document the docs site shows: for the project, for a feature, and for one document.
 * With `featureId` only this feature, on its own page. */
export function SiteVersions({ projectId, featureId, version, onChanged }: {
  projectId: string; featureId?: string; /** Changes when documents were added or deleted. */ version?: string; onChanged?: () => void;
}) {
  const { data, error } = useLoad(() => api.siteVersions(projectId, featureId), [projectId, featureId, version]);
  const [state, setState] = useState<Versions | null>(null);
  const [site, setSite] = useState<PublicSite | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (data) setState(data); }, [data]);
  if (error) return <div className="notice notice--error" role="alert">{error}</div>;
  if (!state || (featureId && !state.features.length)) return null;

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setProblem(null);
    setSaved(false);
    try { await fn(); setSaved(true); onChanged?.(); } catch (e) { setProblem((e as Error).message); } finally { setBusy(false); }
  }
  const put = (f: SiteVersionsFeature, mode: string | null, documents: Record<string, string>) => act(async () => {
    const r = await api.saveFeatureVersions(projectId, f.id, mode, documents);
    setState((s) => s && { ...s, features: s.features.map((x) => r.features.find((y) => y.id === x.id) ?? x) });
    if (featureId) setSite(await api.publicSite(projectId).catch(() => null));
  });
  const off = busy || !state.may_change;
  const feature = (f: SiteVersionsFeature) => <FeatureVersions key={f.id} f={f} project={state.mode} off={off} onPut={(m, d) => put(f, m, d)} />;
  const note = (
    <>
      {!state.may_change && <p className="small muted">Your role in this project does not allow changing this.</p>}
      {problem && <p className="field__error" role="alert">{problem}</p>}
      <p className="small muted" role="status">{saved ? "Saved. The docs site shows it now." : ""}</p>
    </>
  );
  if (featureId) return (
    <details className="site-versions card">
      <summary><strong>Versions in the docs site</strong> <span className="small muted">{summary(state.features[0], state.mode)}</span></summary>
      {feature(state.features[0])}
      {note}
      {site?.on && site.changed && <p className="notice notice--warn small">The public site still shows what was released before.{" "}
        <button type="button" className="link" disabled={busy} onClick={() => act(async () => setSite(await api.savePublicSite(projectId, true, site.documents)))}>Update the public site</button></p>}
    </details>
  );
  return (
    <section className="site-versions" aria-label="Versions in the docs site">
      <h2 className="settings__h">Which version the docs site shows</h2>
      <label className="inline-field">Every feature
        <select value={state.mode} disabled={off} onChange={(e) => { const m = e.target.value as SiteRule; void act(async () => setState(await api.saveProjectVersions(projectId, m))); }}>
          <option value="chosen">{RULE.chosen}</option>
          <option value="latest">{RULE.latest}, with drafts for the team</option>
          <option value="approved">{RULE.approved}</option>
        </select></label>
      <p className="small muted">{state.mode === "chosen" ? "The docs site changes only when you choose another version below. Writing or approving a newer version changes nothing, and a new document appears when you choose its version. Readers never see a draft: if you choose one, they keep the version they have until it is approved."
        : "A newer version appears by itself. A feature can have its own rule, and each document a fixed version. Readers never see a draft: they get the newest approved version instead."} The public site shows the same as readers see, but only the document types you release below.</p>
      {state.mode === "chosen" && state.may_change && (["approved", "newest"] as const).map((k) => {
        const ids = state.features.flatMap((f) => f.documents).filter((d) => d.choice !== HIDDEN).flatMap((d) => {
          const v = k === "newest" ? d.versions[0] : d.versions.find((x) => x.status === "approved" || x.status === "published");
          return v && v.id !== d.choice ? [v.id] : [];
        });
        return ids.length > 0 && <p key={k} className="small"><button type="button" className="link" disabled={busy} onClick={() => act(async () => { await api.showVersions(projectId, ids); setState(await api.siteVersions(projectId)); })}>
          Show the {k === "newest" ? "newest version" : "newest approved version"} of {ids.length} document{ids.length === 1 ? "" : "s"} now</button></p>;
      })}
      {note}
      {state.features.length === 0 ? <p className="muted">No documents yet.</p> : state.features.map((f) => (
        <details key={f.id} className="site-versions__feature"><summary>{f.name} <span className="small muted">{summary(f, state.mode)}</span></summary>{feature(f)}</details>
      ))}
    </section>
  );
}

function summary(f: SiteVersionsFeature, project: string): string {
  if ((f.mode ?? project) === "chosen") {
    const on = f.documents.filter((d) => d.team).length, newer = f.documents.filter((d) => d.team && d.choice !== HIDDEN && d.versions[0].id !== d.team.id).length;
    return `${on} of ${f.documents.length} documents shown${newer ? `, ${newer} with a newer version` : ""}`;
  }
  const own = f.documents.filter((d) => d.choice).length;
  return [f.mode ? RULE[f.mode] : `As the project: ${RULE[project].toLowerCase()}`, own ? `${own} document${own === 1 ? "" : "s"} set separately` : ""].filter(Boolean).join(", ");
}

function FeatureVersions({ f, project, off, onPut }: { f: SiteVersionsFeature; project: string; off: boolean; onPut: (mode: string | null, documents: Record<string, string>) => void }) {
  const chosen = Object.fromEntries(f.documents.filter((d) => d.choice).map((d) => [d.key, d.choice!]));
  return (
    <div className="site-versions__body">
      <label className="inline-field">This feature
        <select value={f.mode ?? ""} disabled={off} onChange={(e) => onPut(e.target.value || null, chosen)}>
          <option value="">As the project ({RULE[project].toLowerCase()})</option>
          {Object.entries(RULE).map(([k, t]) => <option key={k} value={k}>{t}</option>)}
        </select></label>
      <div className="table-wrap"><table>
        <thead><tr><th>Document</th><th>Show</th><th>The team sees</th><th>Readers see</th></tr></thead>
        <tbody>{f.documents.map((d) => (
          <tr key={d.key}>
            <td>{d.title}</td>
            <td><select aria-label={`Version of ${d.title} for ${f.name}`} value={d.choice ?? ""} disabled={off} onChange={(e) => {
              const { [d.key]: _, ...rest } = chosen;
              onPut(f.mode, e.target.value ? { ...rest, [d.key]: e.target.value } : rest);
            }}>
              <option value="">{(f.mode ?? project) === "chosen" ? "Nothing chosen" : "As the feature"}</option>
              {d.versions.map((v) => <option key={v.id} value={v.id}>{text(v).replace("version", "Version")}</option>)}
              <option value={HIDDEN}>{RULE.hidden}</option>
            </select></td>
            <td className="small">{d.team ? text(d.team) : "nothing"}</td>
            <td className="small">{d.readers ? text(d.readers) : "nothing"}</td>
          </tr>))}
        </tbody>
      </table></div>
    </div>
  );
}
