import { useEffect, useState } from "react";
import { ApiError, api } from "../api";
import { STATUS_TEXT } from "../status";
import type { ConfluenceState } from "../types";
import { ConfirmDialog } from "./ConfirmDialog";
import { useLoad } from "./useLoad";

type Doc = ConfluenceState["features"][number]["documents"][number];
interface Item { at: string; feature: string; title: string; version: ConfluenceState["features"][number]["documents"][number]["versions"][number] }
interface Result { at: string; ok: boolean; text: string; url?: string; /** Somebody changed the page in Confluence. */ changed?: boolean; item: Item }

/** Write chosen versions of documents to Confluence: every feature, or only `featureId` on its own page. Nothing is written without the button. */
export function ConfluencePages({ projectId, featureId, version, state, onState }: {
  projectId: string; featureId?: string; /** Changes when documents were added or deleted. */ version?: string;
  /** Given by the settings, which show the same state. */ state?: ConfluenceState; onState?: (s: ConfluenceState) => void;
}) {
  const own = useLoad(async () => (state ? null : api.confluence(projectId, featureId)), [projectId, featureId, version]);
  const s = state ?? own.data;
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [choice, setChoice] = useState<Record<string, string>>({});
  const [filter, setFilter] = useState("");
  const [asking, setAsking] = useState<Item[] | null>(null);
  const [doing, setDoing] = useState<string | null>(null);
  const [results, setResults] = useState<Result[]>([]);
  useEffect(() => { setPicked(new Set()); }, [version]);
  if (own.error) return <div className="notice notice--error" role="alert">{own.error}</div>;
  if (!s || (featureId && !s.features.length)) return null;

  const at = (fid: string, d: Doc) => `${fid}/${d.key}`;
  /** The version to write: the chosen one; without a choice the newest approved one, then the newest. */
  const take = (fid: string, d: Doc) => d.versions.find((v) => v.id === choice[at(fid, d)]) ?? d.versions.find((v) => v.status === "approved" || v.status === "published") ?? d.versions[0];
  const rows = s.features.flatMap((f) => f.documents.map((d) => ({ f, d, at: at(f.id, d), v: take(f.id, d) }))).filter((r) => r.f.name.toLowerCase().includes(filter.trim().toLowerCase()));
  const items: Item[] = rows.filter((r) => picked.has(r.at)).map((r) => ({ at: r.at, feature: r.f.name, title: r.d.title, version: r.v }));
  const all = rows.length > 0 && items.length === rows.length;
  const off = !s.may_change || doing !== null;
  const name = (i: Item) => `${i.feature}: ${i.title}, version ${i.version.version}`;

  async function write(list: Item[], replace = false) {
    setAsking(null);
    setResults((r) => r.filter((x) => !list.some((i) => i.at === x.at)));
    for (const [n, item] of list.entries()) {
      setDoing(`Writing ${n + 1} of ${list.length}: ${name(item)}`);
      let result: Result;
      try {
        const r = await api.writeConfluencePage(projectId, item.version.id, replace);
        result = { at: item.at, ok: true, url: r.url, item, text: `${name(item)} is in Confluence.${r.missing ? ` ${r.missing} diagram${r.missing === 1 ? "" : "s"} could not be drawn and ${r.missing === 1 ? "is" : "are"} only named there.` : ""}` };
        setPicked((p) => { const next = new Set(p); next.delete(item.at); return next; });
      } catch (e) {
        result = { at: item.at, ok: false, item, changed: e instanceof ApiError && e.status === 412, text: `${name(item)}: ${(e as Error).message}` };
      }
      setResults((r) => [...r, result]);
    }
    setDoing(null);
    const next = await api.confluence(projectId, featureId).catch(() => null);
    if (next && onState) onState(next); else await own.reload();
  }
  const drafts = (asking ?? []).filter((i) => i.version.status !== "approved" && i.version.status !== "published");
  const changed = results.filter((r) => r.changed);

  const body = !s.on ? (
    <p className="small">Writing to Confluence is not allowed for this project.{" "}
      {s.may_change ? <a href={`#ws-${projectId}/settings/confluence`}>Allow it in the settings</a> : "Somebody whose role may write to Confluence can allow it in the settings."}</p>
  ) : (
    <>
      <p className="small muted">Choose the version of each document, tick it and press Write. A document has one page, below the page "{featureId ? `${s.features[0].name} – Documentation` : "Feature – Documentation"}" in the space {s.space?.name}. Another
        version replaces its text, and Confluence keeps the history. Writing a document again in this app changes nothing in Confluence.</p>
      {!s.may_change && <p className="small muted">Your role in this project does not allow writing to Confluence.</p>}
      {!featureId && s.features.length > 5 && <input className="confluence__filter" type="search" aria-label="Filter by feature" placeholder="Filter by feature" value={filter} onChange={(e) => setFilter(e.target.value)} />}
      {rows.length === 0 ? <p className="muted">No documents yet.</p> : (
        <div className="table-wrap"><table>
          <thead><tr><th className="col-check"><input type="checkbox" aria-label="Tick every document" checked={all} disabled={off} onChange={() => setPicked(all ? new Set() : new Set(rows.map((r) => r.at)))} /></th>
            {!featureId && <th>Feature</th>}<th>Document</th><th>Version to write</th><th>In Confluence now</th></tr></thead>
          <tbody>{rows.map(({ f, d, at: k, v }) => (
            <tr key={k}>
              <td className="col-check"><input type="checkbox" aria-label={`Write ${d.title} of ${f.name}`} checked={picked.has(k)} disabled={off}
                onChange={() => setPicked((p) => { const n = new Set(p); if (!n.delete(k)) n.add(k); return n; })} /></td>
              {!featureId && <td>{f.name}</td>}
              <td>{d.title}</td>
              <td><select aria-label={`Version of ${d.title} of ${f.name}`} value={v.id} disabled={off} onChange={(e) => { const id = e.target.value; setChoice((c) => ({ ...c, [k]: id })); setPicked((p) => new Set(p).add(k)); }}>
                {d.versions.map((x) => <option key={x.id} value={x.id}>Version {x.version} ({STATUS_TEXT[x.status].toLowerCase()})</option>)}</select></td>
              <td className="small">{d.page ? <><a href={d.page.url} target="_blank" rel="noreferrer">Version {d.page.version}</a>, {new Date(d.page.written_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}, {d.page.written_by}</> : "Not written"}</td>
            </tr>))}</tbody>
        </table></div>
      )}
      <div className="actions">
        <button type="button" className="primary" disabled={off || !items.length} onClick={() => setAsking(items)}>{items.length > 1 ? `Write ${items.length} documents to Confluence` : "Write to Confluence"}</button>
        <span className="small muted" role="status">{doing ?? ""}</span>
      </div>
      {results.some((r) => r.ok) && <div className="notice small" role="status"><ul>{results.filter((r) => r.ok).map((r) => <li key={r.at}>{r.text} {r.url && <a href={r.url} target="_blank" rel="noreferrer">Open the page</a>}</li>)}</ul></div>}
      {results.some((r) => !r.ok) && <div className="notice notice--error small" role="alert"><ul>{results.filter((r) => !r.ok).map((r) => <li key={r.at}>{r.text}</li>)}</ul>
        {changed.length > 0 && !doing && <button type="button" className="link" onClick={() => void write(changed.map((r) => r.item), true)}>Replace the changes made in Confluence</button>}</div>}
      {asking && (
        <ConfirmDialog title={asking.length === 1 ? "Write this document to Confluence?" : `Write ${asking.length} documents to Confluence?`} confirm="Write to Confluence" safe onConfirm={async () => { void write(asking); }} onClose={() => setAsking(null)}>
          <p>{s.live ? `Everybody who can read the space ${s.space?.name} will see ${asking.length === 1 ? "it" : "them"}.` : "Confluence is not connected, so this is only a trial with made-up pages."}</p>
          <ul className="small">{asking.slice(0, 12).map((i) => <li key={i.at}>{name(i)} ({STATUS_TEXT[i.version.status].toLowerCase()})</li>)}{asking.length > 12 && <li>and {asking.length - 12} more</li>}</ul>
          {drafts.length > 0 && <p className="warn-text">{drafts.length === asking.length ? (drafts.length === 1 ? "This version is" : "These versions are") : `${drafts.length} of them ${drafts.length === 1 ? "is" : "are"}`} not approved yet. The page says so at the top.</p>}
        </ConfirmDialog>
      )}
    </>
  );
  if (!featureId) return <section aria-label="Documents in Confluence">{body}</section>;
  const written = s.features[0].documents.filter((d) => d.page).length;
  return (
    <details className="site-versions card">
      <summary><strong>Confluence</strong> <span className="small muted">{!s.on ? "not allowed for this project" : written ? `${written} of ${s.features[0].documents.length} documents written` : "nothing written yet"}</span></summary>
      {body}
    </details>
  );
}
