import { useState, type ChangeEvent, type ComponentType } from "react";
import { request, send } from "../../api";
import { fileToText, useAct } from "../common";

/** Record forms of Build intelligence (backend/app/delivery/intel/devops_builds.py), shown under the insight. Key: the insight key. */

type Props = { ws: string; can: Set<string>; onChanged: () => void };
type UploadRow = { row: number; status: "new" | "changed" | "unchanged" | "error"; problem: string; name?: string; version?: string;
  digest?: string; service?: string; commit_sha?: string; build?: string; build_url?: string };
type UploadResult = { rows: UploadRow[]; counts: Record<string, number>; applied: boolean };

const upload = (ws: string, artifacts: unknown[], apply: boolean) =>
  request<UploadResult>(`/api/projects/${ws}/delivery/builds/artifacts/upload`, send("POST", { artifacts, apply }));

/** A JSON file of artifacts: an array, {artifacts}, or {tags} as a registry export gives them. */
function artifactsOf(text: string): unknown[] {
  let data: unknown;
  try { data = JSON.parse(text); } catch { throw new Error("The file is not JSON."); }
  if (Array.isArray(data)) return data;
  if (data && typeof data === "object") {
    const d = data as { artifacts?: unknown[]; tags?: unknown[]; repository?: string; registry?: string };
    if (Array.isArray(d.artifacts)) return d.artifacts;
    if (Array.isArray(d.tags) && d.repository) {
      const name = d.registry ? `${d.registry}/${d.repository}` : d.repository;
      return d.tags.map((t) => ({ name, ...(t as object) }));
    }
  }
  throw new Error("The file holds no list of artifacts.");
}

const pill = (s: UploadRow["status"]) => s === "error" ? "pill--bad" : s === "unchanged" ? "" : "pill--ok";
const short = (s?: string, n = 12) => (s ?? "").replace(/^sha256:/, "").slice(0, n);

function BuildExtras({ ws, can, onChanged }: Props) {
  const [file, setFile] = useState<{ name: string; artifacts: unknown[] } | null>(null);
  const [preview, setPreview] = useState<UploadResult | null>(null);
  const { act, banner, busy, setProblem } = useAct();
  const pick = async (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    let artifacts: unknown[];
    try { artifacts = artifactsOf(await fileToText(f)); } catch (err) { setProblem((err as Error).message); return; }
    if (!artifacts.length) { setProblem("The file holds no artifacts."); return; }
    if (artifacts.length > 2000) { setProblem("At most 2,000 artifacts in one file."); return; }
    setFile({ name: f.name, artifacts });
    setPreview((await act(() => upload(ws, artifacts, false))) ?? null);
  };
  const record = async () => {
    if (!file) return;
    const r = await act(() => upload(ws, file.artifacts, true),
      (x) => `Recorded: ${x.counts.new ?? 0} new, ${x.counts.changed ?? 0} changed, ${x.counts.unchanged ?? 0} unchanged${x.counts.error ? `, ${x.counts.error} with errors` : ""}.`);
    if (r) { setFile(null); setPreview(null); onChanged(); }
  };
  const nothing = !preview || preview.rows.every((r) => r.status === "error" || r.status === "unchanged");
  return (
    <section className="ins-records">
      <h3>Where the data comes from</h3>
      <ul className="small">
        <li><strong>Builds</strong>: the CI/CD connectors (GitHub Actions, Jenkins, GitLab) or a build upload — see CI/CD intelligence, which also has
          the success rate, durations, flaky builds and DORA figures.</li>
        <li><strong>Commits, pull requests and stories</strong>: the code connectors (Import → Connectors → GitHub, GitLab or Bitbucket code). A build's
          commit leads to its pull requests and the story keys they name.</li>
        <li><strong>Artifacts</strong>: the connector Container registry (Docker Hub, GHCR, Harbor, ECR-compatible or self-hosted; read only), the
          artifacts CI runs report, <code>POST …/delivery/builds/artifacts</code>, or a JSON upload below. Images labelled
          {" "}<code>org.opencontainers.image.revision</code> are linked to the build of that commit.</li>
        <li><strong>Deployments</strong>: recorded with their artifact (name:tag or name@digest), build, version or commit, they show where each artifact runs.</li>
      </ul>
      <h3>Upload artifacts</h3>
      <p className="muted small">A JSON array of artifacts: name (or image, e.g. registry/app:1.4.2), version or tag, digest, kind (image, package, binary),
        service, commit_sha (or revision, or the OCI labels), build (its id or address), built_at, size_bytes. You see what would happen first.</p>
      {banner}
      {can.has("delivery_work") ? <>
        <label className="btn btn--ghost">Upload a JSON file<input type="file" accept=".json,application/json" hidden disabled={busy} onChange={(e) => void pick(e)} /></label>
        {preview && file && <>
          <p className="small"><strong>{file.name}</strong>: {preview.counts.new ?? 0} new, {preview.counts.changed ?? 0} changed, {preview.counts.unchanged ?? 0} unchanged,
            {" "}{preview.counts.error ?? 0} with errors; {preview.rows.filter((r) => r.status !== "error" && !r.build).length} with no known build.</p>
          <div className="table-wrap"><table className="table">
            <thead><tr><th>Row</th><th>Artifact</th><th>Version</th><th>Digest</th><th>Service</th><th>Commit</th><th>Build</th><th>State</th></tr></thead>
            <tbody>{preview.rows.slice(0, 50).map((r) => <tr key={r.row}><td>{r.row}</td><td>{r.problem || r.name}</td><td>{r.version ?? ""}</td>
              <td>{short(r.digest)}</td><td>{r.service ?? ""}</td><td>{short(r.commit_sha)}</td>
              <td>{r.build ? (r.build_url ? <a href={r.build_url} target="_blank" rel="noreferrer">{r.build}</a> : r.build) : <span className="muted">none</span>}</td>
              <td><span className={`pill ${pill(r.status)}`}>{r.status}</span></td></tr>)}</tbody>
          </table></div>
          {preview.rows.length > 50 && <p className="muted small">… and {preview.rows.length - 50} more.</p>}
          <button type="button" className="btn" disabled={busy || nothing} onClick={() => void record()}>Record the artifacts</button>{" "}
          <button type="button" className="btn btn--ghost" disabled={busy} onClick={() => { setFile(null); setPreview(null); }}>Cancel</button>
        </>}
      </> : <p className="muted small">Recording artifacts needs the permission to work on delivery.</p>}
    </section>
  );
}

export const EXTRAS: Record<string, ComponentType<Props>> = { build_intelligence: BuildExtras };
