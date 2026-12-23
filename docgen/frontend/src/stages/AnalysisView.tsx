import { MermaidImage } from "../components/MarkdownView";
import type { AnalysisRow } from "../types";

function plural(n: number, w: string) { return `${n} ${w}${n === 1 ? "" : "s"}`; }

function download(name: string, data: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

/** Step 11 results, also shown at Gate C. */
export function AnalysisView({ rows, compact, onGoto }: { rows: AnalysisRow[]; compact?: boolean; onGoto?: (n: number) => void }) {
  const unlinked = rows.filter((a) => !a.repos.length);
  return (
    <>
      {unlinked.length > 0 && (
        <div className="notice notice--warn" role="status">
          <p><strong>No code was read for {unlinked.map((a) => a.feature.label).join(" and ")}.</strong> No repository is linked to {unlinked.length === 1 ? "this feature" : "these features"},
            even if one is in the project. Open step 6, choose “Change this step”, run discovery again so the repository is linked, check the branch, and run the steps after it again.</p>
          {onGoto && <button type="button" className="secondary" onClick={() => onGoto(6)}>Open step 6</button>}
        </div>
      )}
      {rows.map((a) => {
        const rec = a.reconciliation;
        const ci = a.change_impact;
        return (
          <details key={a.feature.id} className="feature-block" open={!compact}>
            <summary>
              <span className="card__title">{a.feature.label}</span>
              <span className="muted small"> {plural(a.stats.files ?? 0, "file")}, {plural(a.endpoints.length, "endpoint")}, OpenAPI {Object.keys(a.openapi?.paths ?? {}).length ? (a.openapi_valid ? "valid" : "has errors") : "not generated"}</span>
            </summary>
            {a.warnings.length > 0 && <ul className="warnings">{a.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>}

            <h3>Code read at the pinned commits</h3>
            <div className="table-wrap"><table>
              <thead><tr><th>Repository</th><th>Commit</th><th>Files read</th><th>Relevant</th><th>Endpoints</th></tr></thead>
              <tbody>{a.repos.map((r) => (
                <tr key={r.repo}><td>{r.repo} <span className="muted small">{r.kind}</span></td><td><code>{r.sha.slice(0, 10)}</code></td>
                  {r.error ? <td colSpan={3} className="bad">{r.error}</td> : <>
                    <td>{r.files_scanned} of {r.files_in_tree}</td><td>{r.files_used}</td><td>{r.endpoints}</td></>}</tr>
              ))}</tbody>
            </table></div>
            {!compact && a.files.length > 0 && (
              <details className="small"><summary>Files used ({a.files.length})</summary>
                <ul className="plain-list">{a.files.map((f) => <li key={f.code}><code>{f.code}</code> {f.repo.split("/")[1]} {f.path} <span className="muted">({f.why})</span></li>)}</ul>
              </details>
            )}

            <h3>Endpoints found in code</h3>
            {a.endpoints.length === 0 ? <p className="muted small">None.</p> : (
              <div className="table-wrap"><table>
                <thead><tr><th>Endpoint</th><th>Responses</th><th>Where</th><th>In {rec.against ?? "Postman"}</th></tr></thead>
                <tbody>{a.endpoints.map((e) => {
                  const m = rec.matched.find((x) => x.method === e.method && x.path === e.path);
                  return (
                    <tr key={`${e.method} ${e.path}`}><td><code>{e.method} {e.path}</code></td><td>{e.statuses.join(", ")}</td>
                      <td className="small">{e.repo.split("/")[1]} {e.file}:{e.line}</td>
                      <td>{m ? <span className="ok">{m.postman}</span> : <span className="muted">No</span>}</td></tr>
                  );
                })}</tbody>
              </table></div>
            )}
            <p className="small">{rec.summary}.
              {rec.only_in_postman.length > 0 && <> In {rec.against ?? "Postman"} but not in the pinned code: {rec.only_in_postman.map((x) => `${x.method} ${x.path}`).join(", ")}.</>}</p>
            {Object.keys(a.openapi?.paths ?? {}).length > 0 && (
              <p className="small">{a.endpoints.length === 0 && "No endpoint was found in code, so the API document is written from the Swagger file. "}
                {a.openapi_valid ? "The OpenAPI specification is valid." : `OpenAPI errors: ${a.openapi_errors.slice(0, 3).join("; ")}`}{" "}
                <button type="button" className="link" onClick={() => download(`${a.feature.label.replace(/\W+/g, "-")}-openapi.json`, a.openapi)}>Download OpenAPI JSON</button>
              </p>
            )}

            {a.data_models.length > 0 && (<>
              <h3>Data models</h3>
              <ul className="plain-list">{a.data_models.map((m) => <li key={m.name}><strong>{m.name}</strong> <span className="muted small">{m.store ?? "no store"}: {m.fields.join(", ") || "fields not listed"} ({m.file}:{m.line})</span></li>)}</ul>
            </>)}

            {!compact && a.diagrams.length > 0 && (<>
              <h3>Diagrams (drawn as images in step 14)</h3>
              {a.diagrams.map((d) => (
                <details key={d.key} className="small"><summary>{d.title}</summary>
                  <MermaidImage code={d.mermaid} title={d.title} />
                  {d.basis && <ul>{d.basis.map((b, i) => <li key={i}>{b}</li>)}</ul>}
                </details>
              ))}
            </>)}

            {ci && ci.since && (<>
              <h3>Change since the existing documentation ({ci.since})</h3>
              <ul className="small">
                {(ci.api_added ?? []).length > 0 && <li>API in code but not in the current docs: {ci.api_added!.join(", ")}</li>}
                {(ci.api_removed ?? []).length > 0 && <li>In the current docs but no longer in code: {ci.api_removed!.join(", ")}</li>}
                {(ci.commits_by_file ?? []).map((c) => <li key={c.path}>{c.commits} commit(s) to {c.path}</li>)}
                {(ci.recommended ?? []).length === 0 && <li>No code or API change found since then.</li>}
              </ul>
            </>)}
          </details>
        );
      })}
    </>
  );
}
