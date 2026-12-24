import { useState, type ChangeEvent } from "react";
import { currentUser } from "../api";
import { useLoad } from "../components/useLoad";
import { usePaged } from "../components/Listing";
import { di, when, type ImportOverview, type ImportRun, type Row, type Source } from "./client";
import { download, fileToBase64, useAct } from "./common";
import { Connectors } from "./Connectors";
import { WriteBack } from "./WriteBack";

const OUTCOME: Record<string, [string, string]> = {
  new: ["New", "pill--ok"], changed: ["Changed", "pill--warn"], unchanged: ["Unchanged", ""], duplicate: ["Duplicate", "pill--bad"],
  error: ["Error", "pill--bad"], missing: ["Missing from file", "pill--warn"],
};
const POLICY: Record<string, string> = {
  keep: "Keep them as they are", mark_missing: "Mark them as missing from the file", archive: "Archive them (after approval; never deleted)",
};
const RUN_STATUS: Record<string, string> = {
  uploaded: "uploaded, not previewed", previewed: "previewed", proposed: "waiting for approval", applied: "applied", rejected: "rejected", failed: "failed", superseded: "replaced by a newer upload",
};

function b64(file: File): Promise<string> {
  return new Promise((ok, fail) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result).split(",", 2)[1] ?? "");
    r.onerror = () => fail(new Error("The file could not be read."));
    r.readAsDataURL(file);
  });
}

/** Spreadsheets (XLSX, CSV) as a source: upload → map → preview → errors → propose → a person approves → applied with provenance. */
export function Import({ ws, can, on, jira, onDecisions, onSettings }: { ws: string; can: Set<string>; on: boolean; jira: boolean; onDecisions: () => void; onSettings: () => void }) {
  const ov = useLoad(() => di.imports(ws), [ws]);
  const runsPage = usePaged(ov.data?.runs ?? [], "di-import-runs");
  const [run, setRun] = useState<ImportRun | null>(null);
  const [editing, setEditing] = useState<Source | null>(null);
  const [sourceId, setSourceId] = useState("");
  const [name, setName] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const may = can.has("delivery_import");
  if (!on) return (
    <section className="panel">
      <h2>Spreadsheet import is off for this project</h2>
      <p className="muted">Switch on the module <strong>Spreadsheets</strong> (setting module.spreadsheets.enabled) to upload XLSX or CSV files.</p>
      {can.has("delivery_configure") && <button type="button" className="primary" onClick={onSettings}>Open the settings</button>}
    </section>
  );
  const sources = ov.data?.sources ?? [];
  async function act<T>(f: () => Promise<T>, done?: string): Promise<T | undefined> {
    setBusy(true); setProblem(null); setNote(null);
    try { const r = await f(); if (done) setNote(done); await ov.reload(); return r; } catch (e) { setProblem((e as Error).message); return undefined; } finally { setBusy(false); }
  }
  async function upload(sheet?: string) {
    if (!file) return;
    const out = await act(async () => di.upload(ws, { file_name: file.name, content_base64: await b64(file), source_id: sourceId || null, source_name: name, sheet: sheet ?? null }));
    if (out) {
      setRun(out.run);
      setSourceId(out.source.id);
      if (out.run.status === "uploaded") { setEditing(out.source); setNote("Uploaded. Map the columns, then preview."); }
      else setNote(`Previewed ${out.run.file_name}. Nothing is in the hub yet: check the rows, then propose applying them.`);
    }
  }
  const open = async (id: string) => { const r = await act(() => di.importRun(ws, id)); if (r) { setRun(r.run); setEditing(null); } };
  const current = run ? sources.find((s) => s.id === run.source_id) : undefined;
  return (
    <div>
      {problem && <div className="notice notice--error" role="alert">{problem}</div>}
      {note && <div className="notice notice--ok" role="status">{note}</div>}
      <section className="panel">
        <h2>Upload a spreadsheet</h2>
        <p className="muted small">XLSX or CSV, up to 10 MB and 5,000 rows. Macros, formulas and links in the file are never run; the stored values are read.
          The first row holds the column names. Nothing changes in the hub until a person with the right approves the upload in Decisions.</p>
        {may ? <div className="di-inline">
          <select aria-label="Source" value={sourceId} onChange={(e) => setSourceId(e.target.value)}>
            <option value="">A new source</option>{sources.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
          {!sourceId && <input aria-label="Name of the source" className="di-srcname" placeholder="Source name (default: file name)" value={name} onChange={(e) => setName(e.target.value)} />}
          <input aria-label="File" type="file" accept=".xlsx,.xlsm,.csv,.txt" onChange={(e: ChangeEvent<HTMLInputElement>) => setFile(e.target.files?.[0] ?? null)} />
          <button type="button" className="primary" disabled={!file || busy} onClick={() => void upload()}>{busy ? "Reading…" : "Upload and preview"}</button>
        </div> : <p className="muted">A delivery manager or project manager can upload spreadsheets.</p>}
      </section>
      {editing && <MappingEditor ws={ws} source={editing} columns={run?.source_id === editing.id ? run.columns : Object.values(editing.mapping)} ov={ov.data}
        onCancel={() => setEditing(null)}
        onSaved={async (s) => {
          setEditing(null);
          await ov.reload();
          if (run && run.source_id === s.id && ["uploaded", "previewed"].includes(run.status)) {
            const r = await act(() => di.previewRun(ws, run.id), "Mapping saved and the upload previewed again.");
            if (r) setRun(r.run);
          } else setNote("Mapping saved. The next upload of this source uses it.");
        }} />}
      {run && <RunView ws={ws} run={run} source={current} may={may} busy={busy}
        onSheet={(sheet) => void upload(sheet)} onMap={() => current && setEditing(current)}
        onPreview={async () => { const r = await act(() => di.previewRun(ws, run.id), "Previewed again."); if (r) setRun(r.run); }}
        onPropose={async () => {
          const d = await act(() => di.proposeRun(ws, run.id));
          if (d) { const r = await di.importRun(ws, run.id); setRun(r.run); setNote(d.status === "executed" ? `Applied automatically (policy auto): decision #${d.number}.` : `Proposed as decision #${d.number}. It is applied when somebody approves it in Decisions.`); }
        }} onDecisions={onDecisions} />}
      <Extras ws={ws} may={may} jira={jira} sources={sources} onRun={(r) => { setRun(r); setEditing(null); void ov.reload(); }} onDecisions={onDecisions} />
      <h2 className="settings__h">Sources</h2>
      <p className="muted small">A source is a spreadsheet that is uploaded again and again. Its mapping is kept, so the next upload is matched to the same work items by its ID column.</p>
      {sources.length === 0 ? <p className="muted">None yet. Upload a file to make one.</p> : <div className="table-wrap"><table>
        <thead><tr><th>Name</th><th>Mapped fields</th><th>ID column</th><th>Rows no longer in the file</th><th>Changed</th>{may && <th />}</tr></thead>
        <tbody>{sources.map((s) => <tr key={s.id}><td>{s.name}{!s.active && <span className="pill">inactive</span>}</td>
          <td className="small">{Object.keys(s.mapping).length ? Object.entries(s.mapping).map(([f, c]) => `${f} ← ${c}`).join(", ")
            : s.kind && s.kind !== "spreadsheet" ? <span className="muted">connector, no mapping needed</span> : <span className="warn-text">not mapped</span>}</td>
          <td>{s.key_column || (s.kind && s.kind !== "spreadsheet" ? <span className="muted">–</span> : <span className="warn-text">none</span>)}</td><td className="small">{POLICY[s.missing_policy] ?? s.missing_policy}</td>
          <td className="small">{s.updated_by} · {when(s.updated_at)}</td>
          {may && <td className="nowrap"><button type="button" className="di-editbtn" onClick={() => setEditing(s)}>Edit</button>{" "}
            <button type="button" className="link bad" onClick={() => { if (window.confirm(`Delete the source ${s.name}? Its uploads go; the work items it brought stay, with their provenance.`))
              void act(() => di.deleteSource(ws, s.id), `${s.name} deleted. Its work items stay.`).then(() => { if (run?.source_id === s.id) setRun(null); }); }}>Delete</button></td>}
        </tr>)}</tbody>
      </table></div>}
      <h2 className="settings__h">Uploads</h2>
      {(ov.data?.runs ?? []).length === 0 ? <p className="muted">No upload yet. Upload a spreadsheet above: the columns are mapped, you see a preview, and nothing changes until the import is approved.</p> : <div className="table-wrap"><table>
        <thead><tr><th>When</th><th>File</th><th>Source</th><th>Status</th><th>Rows</th><th>Result</th><th /></tr></thead>
        <tbody>{runsPage.rows.map((r) => <tr key={r.id} className={run?.id === r.id ? "row-open" : ""}>
          <td className="nowrap small">{when(r.created_at)}<div className="muted">{r.created_by}</div></td><td>{r.file_name}<div className="muted small">{r.sheet}</div></td><td>{r.source}</td>
          <td><span className={`pill ${r.status === "applied" ? "pill--ok" : r.status === "proposed" ? "pill--warn" : r.status === "failed" ? "pill--bad" : ""}`}>{RUN_STATUS[r.status] ?? r.status}</span></td>
          <td className="small">{Object.entries(r.counts).filter(([k, n]) => n && k !== "warnings").map(([k, n]) => `${OUTCOME[k]?.[0] ?? k} ${n}`).join(", ") || "–"}</td>
          <td className="small">{r.status === "applied" ? `${r.result.created ?? 0} created, ${r.result.updated ?? 0} updated${r.result.missing ? `, ${r.result.missing} missing handled` : ""}${r.result.conflicts?.length ? `, ${r.result.conflicts.length} conflict(s)` : ""}` : "–"}</td>
          <td><button type="button" className="link" onClick={() => void open(r.id)}>View</button></td>
        </tr>)}</tbody>
      </table>{runsPage.pager}</div>}
    </div>
  );
}

function RunView({ ws, run, source, may, busy, onSheet, onMap, onPreview, onPropose, onDecisions }: {
  ws: string; run: ImportRun; source?: Source; may: boolean; busy: boolean; onSheet: (s: string) => void; onMap: () => void;
  onPreview: () => Promise<void>; onPropose: () => Promise<void>; onDecisions: () => void;
}) {
  const [show, setShow] = useState("");
  const rows = (run.rows ?? []).filter((r) => !show || r.outcome === show || (show === "warnings" && r.warnings.length > 0));
  const rowsPage = usePaged(rows, "di-import-rows", 50);
  const c = run.counts;
  async function download() {
    const res = await fetch(di.errorsUrl(ws, run.id), { headers: { "X-User": currentUser() } });
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${run.file_name.replace(/\.[^.]+$/, "")} - errors.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  }
  const editable = ["uploaded", "previewed"].includes(run.status);
  return (
    <section className="panel di-run">
      <div className="di-row"><h2>{run.file_name} <span className="muted small">sheet {run.sheet} · {run.source}</span></h2>
        <span className={`pill ${run.status === "applied" ? "pill--ok" : run.status === "proposed" ? "pill--warn" : ""}`}>{RUN_STATUS[run.status] ?? run.status}</span></div>
      {run.sheets.length > 1 && editable && may && <p className="small">This workbook has {run.sheets.length} sheets. Read another:{" "}
        {run.sheets.filter((s) => s !== run.sheet).map((s) => <button key={s} type="button" className="link" onClick={() => onSheet(s)}>{s}</button>)}</p>}
      {run.notes.map((n) => <p key={n} className="notice small">{n}</p>)}
      {run.status !== "uploaded" && <div className="di-inline">
        <button type="button" className={`link ${!show ? "strong" : ""}`} onClick={() => setShow("")}>All {(run.rows ?? []).length}</button>
        {Object.entries(OUTCOME).filter(([k]) => c[k]).map(([k, [t, cls]]) => <button key={k} type="button" className={`pill ${cls} ${show === k ? "pill--sel" : ""}`} onClick={() => setShow(show === k ? "" : k)}>{t} {c[k]}</button>)}
        {c.warnings ? <button type="button" className={`pill ${show === "warnings" ? "pill--sel" : ""}`} onClick={() => setShow(show === "warnings" ? "" : "warnings")}>With warnings {c.warnings}</button> : null}
      </div>}
      {run.status === "applied" && <div className="notice notice--ok small">Applied {when(run.applied_at)}: {run.result.created ?? 0} created, {run.result.updated ?? 0} updated, {run.result.missing ?? 0} missing handled.
        {run.result.conflicts?.map((x) => <div key={`c${x.row}${x.key}`}>Row {x.row || "–"} {x.key}: {x.message}</div>)}
        {run.result.failed?.map((x) => <div key={`f${x.row}${x.key}`} className="warn-text">Row {x.row} {x.key}: {x.message}</div>)}</div>}
      <div className="di-inline">
        {may && editable && <button type="button" onClick={onMap} disabled={!source}>Change the mapping</button>}
        {may && editable && <button type="button" onClick={() => void onPreview()} disabled={busy}>Preview again</button>}
        {(c.error || c.duplicate || c.warnings) ? <button type="button" onClick={() => void download()}>Download errors and warnings (CSV)</button> : null}
        {may && run.status === "previewed" && <button type="button" className="primary" disabled={busy || !(c.new || c.changed || c.missing)} onClick={() => void onPropose()}>
          Propose applying {c.new ?? 0} new and {c.changed ?? 0} changed</button>}
        {run.status === "proposed" && <button type="button" className="link" onClick={onDecisions}>Open the decision</button>}
      </div>
      {run.status !== "uploaded" && <div className="table-wrap"><table className="di-items small">
        <thead><tr><th>Row</th><th>ID</th><th>Outcome</th><th>Title</th><th>What changes or is wrong</th></tr></thead>
        <tbody>{rowsPage.rows.map((r) => <tr key={`${r.row}-${r.key}`}>
          <td>{r.row || "–"}</td><td className="nowrap">{r.key}</td><td><span className={`pill ${OUTCOME[r.outcome]?.[1] ?? ""}`}>{OUTCOME[r.outcome]?.[0] ?? r.outcome}</span></td>
          <td>{String(r.normalised.title ?? r.original[String(run.mapping_used?.mapping && (run.mapping_used.mapping as Record<string, string>).title)] ?? "")}</td>
          <td>{Object.entries(r.changes).map(([f, [a, b]]) => <div key={f}>{f}: <s className="muted">{String(a ?? "–")}</s> → <strong>{String(b ?? "–")}</strong></div>)}
            {r.errors.map((e, i) => <div key={`e${i}`} className="warn-text">{e.field}: {e.message}</div>)}
            {r.warnings.map((e, i) => <div key={`w${i}`} className="muted">{e.field}: {e.message}</div>)}
            {r.outcome === "new" && !r.errors.length && <span className="muted">{["kind", "status", "tshirt_size", "story_points", "estimate_hours"].filter((k) => r.normalised[k] !== undefined).map((k) => `${k.replace("_", " ")} ${String(r.normalised[k])}`).join(" · ")}</span>}
            {r.outcome === "missing" && <span className="muted">{String(r.normalised.title ?? "")}: imported before, not in this file</span>}
          </td></tr>)}</tbody>
      </table>{rowsPage.pager}</div>}
    </section>
  );
}

function MappingEditor({ ws, source, columns, ov, onSaved, onCancel }: {
  ws: string; source: Source; columns: string[]; ov: ImportOverview | null; onSaved: (s: Source) => Promise<void>; onCancel: () => void;
}) {
  const [m, setM] = useState<Record<string, string>>(source.mapping);
  const [f, setF] = useState({ name: source.name, key_column: source.key_column, missing_policy: source.missing_policy, active: source.active, kind: source.defaults.kind ?? "", status: source.defaults.status ?? "" });
  const [problem, setProblem] = useState<string | null>(null);
  const cols = Array.from(new Set([...columns, ...Object.values(source.mapping)])).filter(Boolean);
  async function save() {
    setProblem(null);
    const mapping = Object.fromEntries(Object.entries(m).filter(([, c]) => c));
    try {
      const s = await di.saveSource(ws, source.id, { name: f.name, mapping, key_column: f.key_column || mapping.key || "", missing_policy: f.missing_policy, active: f.active,
        defaults: Object.fromEntries(Object.entries({ kind: f.kind, status: f.status }).filter(([, v]) => v)) });
      await onSaved(s);
    } catch (e) { setProblem((e as Error).message); }
  }
  return (
    <section className="panel di-edit">
      <div className="di-row"><h3>Mapping of {source.name}</h3><button type="button" className="link" onClick={onCancel}>Close</button></div>
      <p className="muted small">Choose the column of the file for each field. Title is needed. Unmapped fields are not read and not changed. An empty cell leaves the field as it is.</p>
      <div className="di-fields">
        <label className="field"><span>Name</span><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        {(ov?.fields ?? []).map((fl) => <label key={fl.key} className="field"><span>{fl.title}{fl.key === "title" && " *"}</span>
          <select value={m[fl.key] ?? ""} onChange={(e) => setM({ ...m, [fl.key]: e.target.value })}><option value="">Not in the file</option>{cols.map((c) => <option key={c} value={c}>{c}</option>)}</select></label>)}
        <label className="field"><span>ID column (matches rows to items)</span><select value={f.key_column} onChange={(e) => setF({ ...f, key_column: e.target.value })}>
          <option value="">{m.key ? `Same as ID (${m.key})` : "None: every upload adds new items"}</option>{cols.map((c) => <option key={c} value={c}>{c}</option>)}</select></label>
        <label className="field"><span>Kind when the cell is empty</span><input value={f.kind} placeholder="story" onChange={(e) => setF({ ...f, kind: e.target.value })} /></label>
        <label className="field"><span>Status when the cell is empty</span><input value={f.status} placeholder="todo" onChange={(e) => setF({ ...f, status: e.target.value })} /></label>
        <label className="field"><span>Items no longer in the file</span><select value={f.missing_policy} onChange={(e) => setF({ ...f, missing_policy: e.target.value })}>
          {(ov?.missing_policies ?? Object.keys(POLICY)).map((k) => <option key={k} value={k}>{POLICY[k] ?? k}</option>)}</select></label>
        <label className="field"><span>Active</span><input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} /></label>
      </div>
      {problem && <div className="notice notice--error" role="alert">{problem}</div>}
      <div className="di-inline"><button type="button" className="primary" onClick={() => void save()}>Save the mapping</button><button type="button" className="link" onClick={onCancel}>Cancel</button></div>
    </section>
  );
}

/** Jira as a source, templates, effort from a sheet, and the conflicts of earlier uploads. */
function Extras({ ws, may, jira, sources, onRun, onDecisions }: { ws: string; may: boolean; jira: boolean; sources: Source[]; onRun: (r: ImportRun) => void; onDecisions: () => void }) {
  const [j, setJ] = useState({ id: "", name: "Jira board", jql: "project = ABC AND sprint in openSprints() ORDER BY key", missing_policy: "keep" });
  const [eff, setEff] = useState<{ file_name: string; rows: Row[]; counts: Record<string, number>; apply: Row[] } | null>(null);
  const conflicts = useLoad(() => di.importConflicts(ws), [ws]);
  const conflictsPage = usePaged(conflicts.data?.conflicts ?? [], "di-import-conflicts");
  const { act, banner, busy } = useAct(conflicts.reload);
  const jiraSources = sources.filter((s) => s.kind === "jira");
  return (
    <section>
      {banner}
      <h2 className="settings__h">Templates</h2>
      <p className="small"><button type="button" className="link" onClick={() => void download(di.templateUrl(ws, "items"), "items template.csv", currentUser())}>Work items template (CSV)</button>{" · "}
        <button type="button" className="link" onClick={() => void download(di.templateUrl(ws, "effort"), "effort template.csv", currentUser())}>Effort template (CSV)</button>
        <span className="muted"> Open in Excel, fill in, save as .xlsx or .csv and upload.</span></p>
      {jira && <>
        <h2 className="settings__h">Jira</h2>
        <p className="muted small">Reads issues with a JQL query through the project's Jira connection (read only). The rows are checked and previewed like a spreadsheet and applied only after approval.</p>
        {jiraSources.length > 0 && <ul className="plain-list">{jiraSources.map((s) => <li key={s.id}><strong>{s.name}</strong> <code className="small">{s.defaults.jql}</code>{" "}
          {may && <><button type="button" disabled={busy} onClick={() => void act(() => di.pullJira(ws, s.id), "Pulled and previewed. Check the rows, then propose.").then((r) => r && onRun(r.run))}>Pull now</button>{" "}
            <button type="button" className="di-editbtn" onClick={() => setJ({ id: s.id, name: s.name, jql: s.defaults.jql ?? "", missing_policy: s.missing_policy })}>Edit</button></>}</li>)}</ul>}
        {may && <form className="di-inline" onSubmit={(e) => { e.preventDefault(); const body = { name: j.name, jql: j.jql, missing_policy: j.missing_policy };
          void act(() => (j.id ? di.changeJiraSource(ws, j.id, body) : di.addJiraSource(ws, body)), "Jira source saved. Press Pull now.").then(() => setJ({ ...j, id: "" })); }}>
          <input aria-label="Name" value={j.name} required onChange={(e) => setJ({ ...j, name: e.target.value })} />
          <input aria-label="JQL" className="di-grow" value={j.jql} required onChange={(e) => setJ({ ...j, jql: e.target.value })} />
          <select aria-label="Issues no longer found" value={j.missing_policy} onChange={(e) => setJ({ ...j, missing_policy: e.target.value })}>{["keep", "mark_missing", "archive"].map((k) => <option key={k}>{k}</option>)}</select>
          <button type="submit">{j.id ? "Save" : "Add Jira source"}</button>{j.id && <button type="button" className="link" onClick={() => setJ({ ...j, id: "" })}>Cancel</button>}
        </form>}
      </>}
      <Connectors ws={ws} may={may} onRun={onRun} />
      <WriteBack ws={ws} may={may} onDecisions={onDecisions} />
      {may && <>
        <h2 className="settings__h">Effort from a spreadsheet</h2>
        <p className="muted small">Columns: Item key, Person, Date, Hours, Category, Note. Rows already recorded are shown as duplicates and left out.</p>
        <div className="di-inline"><input type="file" aria-label="Effort file" accept=".xlsx,.xlsm,.csv" onChange={async (e) => { const f = e.target.files?.[0]; if (f) await act(async () => setEff(await di.effortPreview(ws, f.name, await fileToBase64(f)))); }} /></div>
        {eff && <div className="panel small">
          <p>{eff.file_name}: <span className="pill pill--ok">new {eff.counts.new}</span> <span className="pill">duplicate {eff.counts.duplicate}</span> <span className="pill pill--bad">error {eff.counts.error}</span></p>
          <table><thead><tr><th>Row</th><th>Item</th><th>Person</th><th>Day</th><th>Hours</th><th>Outcome</th></tr></thead>
            <tbody>{eff.rows.slice(0, 200).map((r) => <tr key={r.row}><td>{r.row}</td><td>{r.key}</td><td>{r.person}</td><td>{r.on_date ?? "–"}</td><td>{r.hours ?? "–"}</td>
              <td>{r.outcome}{r.errors.length > 0 && <span className="warn-text"> {r.errors.join("; ")}</span>}</td></tr>)}</tbody></table>
          <button type="button" className="primary" disabled={!eff.apply.length || busy} onClick={() => void act(() => di.effortPropose(ws, eff.file_name, eff.apply), "Proposed. It waits in Decisions.").then((d) => { if (d) { setEff(null); onDecisions(); } })}>
            Propose recording {eff.apply.length} row(s)</button>
        </div>}
      </>}
      {(conflicts.data?.conflicts ?? []).length > 0 && <>
        <h2 className="settings__h">Conflicts</h2>
        <p className="muted small">Rows that were not applied because the item was changed in the hub after the preview. Check the item, then upload or pull again.</p>
        <table className="small"><thead><tr><th>When</th><th>Source</th><th>ID</th><th>Why</th></tr></thead>
          <tbody>{conflictsPage.rows.map((c, n) => <tr key={n}><td>{when(c.at)}</td><td>{c.source} · {c.file}</td><td>{c.key}</td><td>{c.message}</td></tr>)}</tbody></table>{conflictsPage.pager}
      </>}
    </section>
  );
}
