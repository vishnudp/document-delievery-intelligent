import { useState, type ChangeEvent, type ComponentType } from "react";
import { request, send } from "../../api";
import { fileToText, useAct } from "../common";

/** Record forms of the code insights (backend/app/delivery/intel/code.py), shown under the insight they feed. Key: the insight key. */

type Props = { ws: string; can: Set<string>; onChanged: () => void };
type UploadRow = { row: number; status: "new" | "changed" | "unchanged" | "error"; problem: string; kind: string; ref: string; title: string;
  author?: string; item_keys: string[]; story: boolean };
type UploadResult = { rows: UploadRow[]; counts: Record<string, number>; applied: boolean };

const upload = (ws: string, changes: unknown[], apply: boolean) =>
  request<UploadResult>(`/api/projects/${ws}/delivery/code/changes/upload`, send("POST", { changes, apply }));

/** A JSON file of pull requests and commits: an array, or {changes}, or {pulls, commits} as the connector brings them. */
function changesOf(text: string): unknown[] {
  let data: unknown;
  try { data = JSON.parse(text); } catch { throw new Error("The file is not JSON."); }
  if (Array.isArray(data)) return data;
  if (data && typeof data === "object") {
    const d = data as { changes?: unknown[]; pulls?: unknown[]; commits?: unknown[] };
    if (Array.isArray(d.changes)) return d.changes;
    const both = [...(d.pulls ?? []), ...(d.commits ?? []).map((c) => ({ ...(c as object), kind: "commit" }))];
    if (both.length) return both;
  }
  throw new Error("The file holds no list of pull requests or commits.");
}

const pill = (s: UploadRow["status"]) => s === "error" ? "pill--bad" : s === "unchanged" ? "" : "pill--ok";

function CodeUpload({ ws, can, onChanged }: Props) {
  const [file, setFile] = useState<{ name: string; changes: unknown[] } | null>(null);
  const [preview, setPreview] = useState<UploadResult | null>(null);
  const { act, banner, busy, setProblem } = useAct();
  const pick = async (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    let changes: unknown[];
    try { changes = changesOf(await fileToText(f)); } catch (err) { setProblem((err as Error).message); return; }
    if (changes.length > 2000) { setProblem("At most 2,000 changes in one file."); return; }
    setFile({ name: f.name, changes });
    setPreview((await act(() => upload(ws, changes, false))) ?? null);
  };
  const record = async () => {
    if (!file) return;
    const r = await act(() => upload(ws, file.changes, true),
      (x) => `Recorded: ${x.counts.new} new, ${x.counts.changed} changed, ${x.counts.unchanged} unchanged${x.counts.error ? `, ${x.counts.error} with errors` : ""}.`);
    if (r) { setFile(null); setPreview(null); onChanged(); }
  };
  const nothing = !preview || preview.rows.every((r) => r.status === "error" || r.status === "unchanged");
  return (
    <section className="ins-records">
      <h3>Code changes</h3>
      <p className="muted small">Pull requests and commits come from the connector: Import → Connectors → GitHub code. Code from another Git host
        can be uploaded as a JSON file (GitHub or GitLab export, or a list of changes with ref, title, author, branch, status…). Story keys are
        found in the title, branch and commit message.</p>
      {banner}
      {can.has("delivery_work") ? <>
        <label className="btn btn--ghost">Upload a JSON file<input type="file" accept=".json,application/json" hidden disabled={busy} onChange={(e) => void pick(e)} /></label>
        {preview && file && <>
          <p className="small"><strong>{file.name}</strong>: {preview.counts.new} new, {preview.counts.changed} changed, {preview.counts.unchanged} unchanged,
            {" "}{preview.counts.error} with errors; {preview.rows.filter((r) => r.status !== "error" && !r.story).length} name no story.</p>
          <div className="table-wrap"><table className="table">
            <thead><tr><th>Row</th><th>Kind</th><th>Ref</th><th>Title</th><th>Author</th><th>Stories</th><th>State</th></tr></thead>
            <tbody>{preview.rows.slice(0, 50).map((r) => <tr key={r.row}><td>{r.row}</td><td>{r.kind.replace("_", " ")}</td><td>{r.ref}</td>
              <td>{r.problem || r.title}</td><td>{r.author ?? ""}</td><td>{r.item_keys.join(", ") || <span className="muted">none</span>}</td>
              <td><span className={`pill ${pill(r.status)}`}>{r.status}</span></td></tr>)}</tbody>
          </table></div>
          {preview.rows.length > 50 && <p className="muted small">… and {preview.rows.length - 50} more.</p>}
          <button type="button" className="btn" disabled={busy || nothing} onClick={() => void record()}>Record the changes</button>{" "}
          <button type="button" className="btn btn--ghost" disabled={busy} onClick={() => { setFile(null); setPreview(null); }}>Cancel</button>
        </>}
      </> : <p className="muted small">Recording code changes needs the permission to work on delivery.</p>}
    </section>
  );
}

export const EXTRAS: Record<string, ComponentType<Props>> = { code_intelligence: CodeUpload };
