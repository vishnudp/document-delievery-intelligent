import { useState } from "react";
import { useLoad } from "../components/useLoad";
import { di, when } from "./client";
import { useAct } from "./common";

const show = (v: unknown) => (v === null || v === undefined || v === "" ? "–" : String(v));

/** Two-way sync: changes made in the hub to items from Jira or Azure DevOps, proposed for writing back. Nothing is written before approval. */
export function WriteBack({ ws, may, onDecisions }: { ws: string; may: boolean; onDecisions: () => void }) {
  const ch = useLoad(() => di.syncChanges(ws), [ws]);
  const { act, banner, busy } = useAct(ch.reload);
  const [pick, setPick] = useState<string[] | null>(null);
  const rows = ch.data?.items ?? [];
  const chosen = pick ?? rows.filter((r) => r.last_write?.state !== "queued").map((r) => r.item_id);
  const failed = rows.filter((r) => r.last_write?.state === "failed");
  return (
    <section>
      {banner}
      <h2 className="settings__h">Write back to Jira and Azure DevOps</h2>
      <p className="muted small">Items that came from Jira or Azure DevOps and were changed here since the last pull. Proposed changes are written to the source only after a person
        approves them in Decisions; an item changed again after the proposal is left out.
        {!ch.data?.enabled && <> <strong>Off for this project</strong>: switch on <code>sync.write_back</code> in Settings to propose writing back. Until then the hub only reads.</>}</p>
      {rows.length === 0 ? <p className="muted small">Nothing changed since the last pull.</p> : <div className="table-wrap"><table className="small">
        <thead><tr>{may && <th />}<th>Item</th><th>In the source</th><th>Changes</th><th>Last write</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.item_id}>
          {may && <td><input type="checkbox" aria-label={`Write back ${r.key}`} checked={chosen.includes(r.item_id)} onChange={() => setPick(chosen.includes(r.item_id) ? chosen.filter((x) => x !== r.item_id) : [...chosen, r.item_id])} /></td>}
          <td><strong>{r.key}</strong> {r.title.slice(0, 60)}</td><td>{r.system === "jira" ? "Jira" : "Azure DevOps"} {r.source_key}</td>
          <td>{Object.entries(r.changes).map(([f, v]) => <div key={f}>{f.replace(/_/g, " ")}: <span className="muted">{show(v.from)}</span> → <strong>{show(v.to)}</strong></div>)}</td>
          <td>{r.last_write ? <><span className={`pill ${r.last_write.state === "failed" ? "pill--bad" : r.last_write.state === "written" ? "pill--ok" : ""}`}>{r.last_write.state}</span>
            {r.last_write.error && <div className="muted">{r.last_write.error}</div>}{r.last_write.written_at && <div className="muted">{when(r.last_write.written_at)}</div>}</> : "–"}</td></tr>)}</tbody>
      </table></div>}
      {may && rows.length > 0 && <div className="di-inline">
        <button type="button" disabled={busy || !ch.data?.enabled || !chosen.length} onClick={() => void act(() => di.proposeWriteBack(ws, chosen), "Proposed. It waits in Decisions; the changes are written once it is approved.").then((d) => { if (d) { setPick(null); onDecisions(); } })}>
          Propose writing back {chosen.length} item(s)</button>
        {failed.length > 0 && <button type="button" disabled={busy} onClick={() => void act(() => di.retryWriteBack(ws), (r) => `${r.written.length} written, ${r.failed.length} failed.`)}>Try the {failed.length} failed again</button>}
      </div>}
    </section>
  );
}
