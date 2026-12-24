import { useEffect, useState } from "react";
import { api } from "../api";
import { MarkdownView } from "../components/MarkdownView";
import { StageShell, type StepProps } from "../components/StageShell";
import { useLoad } from "../components/useLoad";
import { downloadHtml } from "../markdown";
import type { PubFile } from "../types";
import { FullViewButton, PreviewLabel } from "../components/FullScreen";

const ACTION_TEXT = { add: "New", update: "Changed", unchanged: "Same" } as const;

export function Stage16Preview(props: StepProps) {
  const st = props.stage?.status;
  const { data: pub } = useLoad(() => api.publication(props.runId), [props.runId, props.stage?.attempt, st], !!st && st !== "running" && st !== "locked");
  const [open, setOpen] = useState<PubFile | null>(null);
  const skipped = st === "completed" && props.stage?.output?.skipped ? String(props.stage.output.reason ?? "") : "";
  return (
    <StageShell {...props} nextTitle="Gate E" hasOutput>
      {skipped && <p className="notice small">{skipped} To get the finished files with their folders, choose “Change this step” and run it.</p>}
      {pub && !skipped && (
        <>
          {!pub.repo ? (
            <p className="small">This project has no docs repository, so nothing is published. These are the finished files, ready to download.
              To publish later, set the repository in the <a href={`#ws-${props.workspaceId}/settings/documents`}>project settings</a> and choose “Change this step”.</p>
          ) : <p className="small">Changes for <strong>{pub.repo}</strong> against <strong>{pub.base_branch}</strong>
            {pub.mock ? " (mock repository)" : ""}. Nothing is written until Gate E is approved, and then only to a new branch.</p>}
          <div className="actions">
            <a className="secondary btn-link" href={api.bundleUrl(props.runId)}>Download the files (.zip)</a>
          </div>
          {pub.links.broken.length > 0 && (
            <div className="notice notice--error"><p><strong>Broken links</strong></p>
              <ul>{pub.links.broken.map((b, i) => <li key={i}>{b.file}: {b.link}</li>)}</ul></div>
          )}
          <div className="preview-grid">
            <div className="table-wrap"><table>
              <thead><tr><th>File</th><th>Change</th><th>Preview</th><th>Download</th></tr></thead>
              <tbody>{pub.files.map((f) => (
                <tr key={f.path} className={open?.path === f.path ? "row-open" : ""}>
                  <td><button type="button" className="link" onClick={() => setOpen(f)}>{f.path}</button></td>
                  <td><span className={`status act--${f.action}`}>{ACTION_TEXT[f.action]}</span></td>
                  <td><button type="button" className="preview-cta" aria-label={`Preview ${f.path}`} onClick={() => setOpen(f)}><PreviewLabel text="Preview" /></button></td>
                  <td><span className="file-links">
                    {f.kind === "document" && <HtmlDownload runId={props.runId} f={f} />}
                    <a href={api.publicationFileUrl(props.runId, f.path)} download={f.path.split("/").slice(-2).join("-")}
                      aria-label={`Download ${f.path}`}>{f.kind === "document" ? "Markdown" : "SVG"}</a></span></td>
                </tr>
              ))}</tbody>
            </table></div>
            {open && <FilePreview runId={props.runId} f={open} />}
          </div>
          <details className="small"><summary>Navigation snippet for the site ({pub.links.checked_files} pages checked, {pub.links.external.length} external links)</summary>
            <pre className="md-source">{pub.links.nav}</pre></details>
        </>
      )}
    </StageShell>
  );
}

const diagramBase = (runId: string, f: PubFile) =>
  api.publicationFileUrl(runId, [...f.path.split("/").slice(0, -1), "diagrams", ""].join("/"));

function HtmlDownload({ runId, f }: { runId: string; f: PubFile }) {
  const [error, setError] = useState<string | null>(null);
  async function save() {
    setError(null);
    try {
      await downloadHtml(f.path.split("/").slice(-2).join("-").replace(/\.md$/, ".html"), f.title,
        await api.publicationFile(runId, f.path), diagramBase(runId, f));
    } catch (e) { setError((e as Error).message); }
  }
  return <><button type="button" className="link" aria-label={`Download ${f.path} as HTML`} onClick={save}>HTML</button>
    {error && <span className="bad small">{error}</span>}</>;
}

function FilePreview({ runId, f }: { runId: string; f: PubFile }) {
  const [text, setText] = useState<string>("");
  const [tab, setTab] = useState<"page" | "diff">(f.action === "update" ? "diff" : "page");
  useEffect(() => {
    setTab(f.action === "update" ? "diff" : "page");
    api.publicationFile(runId, f.path).then(setText).catch(() => setText(""));
  }, [runId, f.path, f.action]);
  return (
    <article className="reader">
      <div className="reader__head"><h2>{f.path}</h2></div>
      {f.action === "update" && (
        <div className="seg" role="tablist">
          <button type="button" role="tab" aria-selected={tab === "diff"} className={tab === "diff" ? "is-on" : ""} onClick={() => setTab("diff")}>What changes</button>
          <button type="button" role="tab" aria-selected={tab === "page"} className={tab === "page" ? "is-on" : ""} onClick={() => setTab("page")}>New page</button>
        </div>
      )}
      {tab === "diff" ? (
        <pre className="diff">{f.diff.split("\n").map((l, i) => (
          <span key={i} className={l.startsWith("+") && !l.startsWith("+++") ? "add" : l.startsWith("-") && !l.startsWith("---") ? "del" : ""}>{l + "\n"}</span>
        ))}</pre>
      ) : f.kind === "diagram" ? <img src={api.publicationFileUrl(runId, f.path)} alt={f.title} /> :
        <><p className="reader__full"><FullViewButton label="Open in side panel" title={f.path}>{() => <MarkdownView markdown={text} diagramBase={diagramBase(runId, f)} />}</FullViewButton></p>
          <MarkdownView markdown={text} diagramBase={diagramBase(runId, f)} /></>}
    </article>
  );
}
